#!/usr/bin/env python3
"""Local SOCKS5 relay for vphone-hv tunnel intercept (one per phone).

vphone-hv's `--intercept socks5://127.0.0.1:PORT` points here. Accepts a
no-auth SOCKS5 CONNECT from vphone-hv, then dials out through the WebShare
SOCKS5 proxy (rotating residential) using a verified edge IP, with failover
across edges. Every destination and every upstream reply is logged to
tmp/vphone/logs/socksrelay.log (append) so the farm can see exactly what the
guest connects to.

Usage: socksrelay.py [--port 1081] [--edges file] [--user rfzkecgg-us-rotate]
                     [--password-env WEBSHARE_PASSWORD]
"""
import argparse
import asyncio
import os
import socket
import struct
import time

LOG_PATH = None

def parse_sni(data):
    """Return SNI hostname from a TLS ClientHello record, or None."""
    try:
        if len(data) < 5 or data[0] != 0x16:
            return None
        # record header 5 bytes; handshake: type(1) len(3) version(2) random(32)
        pos = 5 + 4 + 2 + 32
        if len(data) < pos + 1: return None
        sid_len = data[pos]; pos += 1 + sid_len
        cs_len = struct.unpack('>H', data[pos:pos+2])[0]; pos += 2 + cs_len
        cm_len = data[pos]; pos += 1 + cm_len
        end = pos + 2 + struct.unpack('>H', data[pos:pos+2])[0]
        pos += 2
        while pos + 4 <= min(end, len(data)):
            etype, elen = struct.unpack('>HH', data[pos:pos+4]); pos += 4
            if etype == 0 and pos + elen <= len(data):
                # server_name_list
                ln = struct.unpack('>H', data[pos:pos+2])[0]
                if ln >= 3 and data[pos+2] == 0:
                    nl = struct.unpack('>H', data[pos+3:pos+5])[0]
                    return data[pos+5:pos+5+nl].decode('ascii', 'replace')
            pos += elen
    except Exception:
        return None
    return None


def log(line):
    t = time.strftime('%H:%M:%S')
    msg = f'{t} {line}'
    print(msg, flush=True)
    if LOG_PATH:
        try:
            with open(LOG_PATH, 'a') as f:
                f.write(msg + '\n')
        except Exception:
            pass


# Verified-reliable WebShare SOCKS edge IPs (p.webshare.io -> geoproxy.socks5.webshare.io).
DEFAULT_EDGES = [
    '216.74.114.2', '107.175.230.246', '142.234.84.82', '173.245.95.98',
    '23.27.252.19', '67.207.163.23', '143.244.50.194', '167.160.45.2',
]
UPSTREAM_PORT = 1080
EDGE_TIMEOUT = 12.0


async def read_exact(reader, n):
    return await asyncio.wait_for(reader.readexactly(n), EDGE_TIMEOUT)


async def upstream_connect(host, port, user, password, edges, state):
    """Try each edge until one completes the SOCKS5 CONNECT. Returns (reader, writer, ip)."""
    last_err = None
    # Rotate start point so concurrent flows spread over edges.
    start = state['n'] % len(edges)
    state['n'] += 1
    for i in range(len(edges)):
        edge = edges[(start + i) % len(edges)]
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(edge, UPSTREAM_PORT), EDGE_TIMEOUT)
            # greeting: version 5, nmethods 2 -> 0x00 (no auth), 0x02 (user/pass)
            writer.write(b'\x05\x02\x00\x02')
            await writer.drain()
            resp = await read_exact(reader, 2)
            if resp[0] != 5:
                raise OSError(f'bad socks version {resp[0]}')
            if resp[1] == 0x02:
                u = user.encode(); p = password.encode()
                writer.write(b'\x01' + bytes([len(u)]) + u + bytes([len(p)]) + p)
                await writer.drain()
                ar = await read_exact(reader, 2)
                if ar[1] != 0:
                    raise OSError('auth rejected')
            elif resp[1] != 0x00:
                raise OSError(f'no acceptable auth method {resp[1]}')
            # CONNECT with domain name
            hb = host.encode('idna') if host else b''
            if len(hb) > 255:
                hb = host.encode()[:255]
            writer.write(b'\x05\x01\x00\x03' + bytes([len(hb)]) + hb + struct.pack('>H', port))
            await writer.drain()
            head = await read_exact(reader, 4)
            if head[1] != 0:
                raise OSError(f'reply 0x{head[1]:02x}')
            if head[3] == 0x01:
                await read_exact(reader, 4 + 2)
            elif head[3] == 0x03:
                ln = (await read_exact(reader, 1))[0]
                await read_exact(reader, ln + 2)
            elif head[3] == 0x04:
                await read_exact(reader, 16 + 2)
            return reader, writer, edge
        except Exception as e:  # noqa
            last_err = f'{edge}: {e}'
            try:
                writer.close()
            except Exception:
                pass
            continue
    raise OSError(last_err or 'no edges (' + (last_err or '') + ')')


async def pipe(reader, writer, counter=None):
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            if counter is not None:
                counter[0] += len(data)
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle(client_reader, client_writer, args, state):
    peer = client_writer.get_extra_info('peername')
    try:
        head = await asyncio.wait_for(client_reader.readexactly(2), 10)
        if head[0] != 5:
            client_writer.close(); return
        nm = head[1]
        methods = await client_reader.readexactly(nm)
        # no auth
        client_writer.write(b'\x05\x00')
        await client_writer.drain()
        req = await asyncio.wait_for(client_reader.readexactly(4), 30)
        if req[0] != 5 or req[1] != 1:
            client_writer.write(b'\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00')
            await client_writer.drain(); client_writer.close(); return
        atyp = req[3]
        if atyp == 1:
            host = socket.inet_ntoa(await client_reader.readexactly(4))
        elif atyp == 3:
            ln = (await client_reader.readexactly(1))[0]
            host = (await client_reader.readexactly(ln)).decode('utf-8', 'replace')
        elif atyp == 4:
            host = socket.inet_ntop(socket.AF_INET6, await client_reader.readexactly(16))
        else:
            client_writer.close(); return
        port = struct.unpack('>H', await client_reader.readexactly(2))[0]
    except Exception:
        try: client_writer.close()
        except Exception: pass
        return

    t0 = time.time()
    try:
        if getattr(args, 'upstream_socks', ''):
            uh, up = args.upstream_socks.rsplit(':', 1)
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(uh, int(up)), 15.0)
            up_w.write(b'\x05\x01\x00'); await up_w.drain()
            if (await asyncio.wait_for(up_r.readexactly(2), 15))[1] != 0: raise OSError('socks5 upstream greeting')
            hb = host.encode('idna') if host else b''
            up_w.write(b'\x05\x01\x00\x03' + bytes([min(255,len(hb))]) + hb[:255] + struct.pack('>H', port)); await up_w.drain()
            hd = await asyncio.wait_for(up_r.readexactly(4), 15)
            if hd[1] != 0: raise OSError('socks5 upstream reply %d' % hd[1])
            if hd[3] == 1: await asyncio.wait_for(up_r.readexactly(6), 15)
            elif hd[3] == 3:
                ln = (await asyncio.wait_for(up_r.readexactly(1), 15))[0]; await asyncio.wait_for(up_r.readexactly(ln+2), 15)
            elif hd[3] == 4: await asyncio.wait_for(up_r.readexactly(18), 15)
            edge = 'MITM'
        elif getattr(args, 'direct', False):
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(host, port), 15.0)
            edge = 'DIRECT'
        else:
            up_r, up_w, edge = await upstream_connect(host, port, state['user'], state['password'], state['edges'], state)
    except Exception as e:
        state['fail_streak'] = state.get('fail_streak', 0) + 1
        state['last_err'] = str(e)
        # An upstream sticky endpoint can go dark (all edges reply 0x04). After a
        # few consecutive dead requests, move to the next sticky endpoint in the
        # file so the phone keeps a live residential egress.
        if state.get('sticky_lines') and state['fail_streak'] >= 3:
            lines = state['sticky_lines']
            old = state['sticky_index']
            for step in range(1, len(lines)):
                nxt = (old + step) % len(lines)
                cred, hostport = lines[nxt].rsplit('@', 1)
                u, pw = cred.split(':', 1)
                state['sticky_index'] = nxt
                state['user'], state['password'] = u, pw
                state['fail_streak'] = 0
                # Maintainers' marker: check the candidate with a quick SOCKS connect (best effort)
                log(f'ROTATE sticky endpoint {old} -> {nxt} ({u}) after {state.get("last_err", "")}')
                break
        log(f'FAIL  {host}:{port}  {e}')
        try:
            client_writer.write(b'\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00')
            await client_writer.drain(); client_writer.close()
        except Exception: pass
        return
    state['fail_streak'] = 0
    log(f'OK    {host}:{port} via {edge} ({time.time()-t0:.2f}s)')
    try:
        client_writer.write(b'\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00')
        await client_writer.drain()
    except Exception:
        up_w.close(); return
    sni = None
    first = b''
    try:
        first = await asyncio.wait_for(client_reader.read(2048), 3.0)
        if first:
            sni = parse_sni(first)
            up_w.write(first); await up_w.drain()
    except Exception:
        pass
    if sni:
        log(f'SNI   {sni} (to {host}:{port})')
    upc = [len(first) if first else 0]; downc = [0]
    await asyncio.gather(pipe(client_reader, up_w, upc), pipe(up_r, client_writer, downc))
    log(f'CLOSE {host}:{port} sni={sni or "-"} up={upc[0]} down={downc[0]} dur={time.time()-t0:.1f}s')


async def main():
    global LOG_PATH
    ap = argparse.ArgumentParser()
    ap.add_argument('--port', type=int, default=1081)
    ap.add_argument('--user', default='rfzkecgg-us-rotate')
    ap.add_argument('--password-env', default='WEBSHARE_PASSWORD')
    ap.add_argument('--edges', default='')
    ap.add_argument('--log', default='')
    ap.add_argument('--sticky-file', default='')
    ap.add_argument('--sticky-index', type=int, default=0)
    ap.add_argument('--sticky-username', default='')
    ap.add_argument('--direct', action='store_true')
    ap.add_argument('--upstream-socks', default='')
    args = ap.parse_args()
    pwd = os.environ.get(args.password_env)
    if not pwd:
        raise SystemExit(f'missing env {args.password_env}')
    args.password = pwd
    if args.sticky_username:
        args.user = args.sticky_username
        log(f'sticky endpoint (explicit): {args.user}')
    sticky_lines = []
    if args.sticky_file and os.path.exists(args.sticky_file):
        lines = [l.strip() for l in open(args.sticky_file) if l.strip()]
        sticky_lines = lines
        pick = lines[args.sticky_index % len(lines)]
        # format user:pass@host:port
        cred, hostport = pick.rsplit('@', 1)
        u, p = cred.split(':', 1)
        args.user, args.password = u, p
        log(f'sticky endpoint: {u} @ {hostport} (index {args.sticky_index})')
    edges = DEFAULT_EDGES
    if args.edges and os.path.exists(args.edges):
        edges = [x.strip() for x in open(args.edges) if x.strip() and not x.startswith('#')] or edges
    LOG_PATH = args.log or None
    state = {'n': 0, 'edges': edges, 'user': args.user, 'password': args.password,
             'sticky_lines': sticky_lines, 'sticky_index': args.sticky_index % len(sticky_lines) if sticky_lines else 0,
             'fail_streak': 0}
    server = await asyncio.start_server(lambda r, w: handle(r, w, args, state), '127.0.0.1', args.port)
    log(f'listening 127.0.0.1:{args.port} via {len(edges)} webshare edges as {args.user}')
    async with server:
        await server.serve_forever()


if __name__ == '__main__':
    asyncio.run(main())

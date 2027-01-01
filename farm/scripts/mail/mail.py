#!/usr/bin/env python3
"""Mail helper for the phone farm — talks to the ecogpt-vphone-mail Worker.

Usage:
  mail.py health
  mail.py new-address [prefix]              new random address <prefix>_<rand>@<MAIL_DOMAIN>, printed
  mail.py send-test <to> [--code 123456]    POST a fake mail through /v1/inbound (end-to-end test)
  mail.py inbox [<addr>] [--limit N] [--full]     list messages for addr (or .env MAIL_ADDR)
  mail.py messages <addr> [--limit N] [--full]
  mail.py latest <addr> [--full]
  mail.py code <addr>                       newest 4-8 digit code, or exit 1
  mail.py wait-code <addr> [--timeout 120] [--poll 3]   wait for a code, print JSON

Config: scripts/mail/.env (MAIL_WORKER_URL, MAIL_READ_TOKEN, MAIL_DOMAIN, optional MAIL_ADDR);
environment variables override .env. Exit codes: 0 ok, 1 no code / not found / timeout, 2 usage or auth.
"""
import argparse, json, os, random, string, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_URL = "https://ecogpt-vphone-mail.ecogpt-apps.workers.dev"


def load_env():
    env = {}
    dot = os.path.join(HERE, ".env")
    if os.path.exists(dot):
        for line in open(dot):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("MAIL_WORKER_URL", "MAIL_READ_TOKEN", "MAIL_DOMAIN", "MAIL_ADDR"):
        if os.environ.get(k):
            env[k] = os.environ[k]
    return env


def req(env, method, path, query=None, body=None, auth=True):
    url = env.get("MAIL_WORKER_URL", DEFAULT_URL).rstrip("/") + path
    if query:
        url += "?" + urllib.parse.urlencode({k: v for k, v in query.items() if v is not None})
    data = json.dumps(body).encode() if body is not None else None
    # Cloudflare Browser Integrity Check blocks "Python-urllib" on workers.dev (HTTP 1010), so send our own name.
    headers = {"accept": "application/json", "user-agent": "vphone-farm-mail/1.0"}
    if data is not None:
        headers["content-type"] = "application/json"
    if auth:
        headers["authorization"] = "Bearer " + env.get("MAIL_READ_TOKEN", "")
    r = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {"error": str(e)}
    except Exception as e:
        return 0, {"error": str(e)}


def new_address(env, prefix="tiktok"):
    letters = string.ascii_lowercase + string.digits
    tag = "".join(random.choice(letters) for _ in range(8))
    return f"{prefix}_{tag}@{env.get('MAIL_DOMAIN', 'farm.eco.so')}"


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["health", "new-address", "send-test", "inbox", "messages", "latest", "code", "wait-code"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--poll", type=float, default=3)
    ap.add_argument("--code", default="123456")
    a = ap.parse_args(argv)
    env = load_env()

    if a.cmd == "health":
        print(json.dumps(req(env, "GET", "/health", auth=False), ensure_ascii=False))
        return 0
    if a.cmd == "new-address":
        print(new_address(env, a.arg or "tiktok"))
        return 0
    if a.cmd == "send-test":
        to = a.arg or env.get("MAIL_ADDR")
        if not to:
            print("give an address", file=sys.stderr)
            return 2
        body = {
            "to": to,
            "from": "noreply@tiktok.com",
            "subject": f"{a.code} is your TikTok verification code",
            "text": f"Hi, {a.code} is your TikTok code. It expires in 5 minutes.",
        }
        st, r = req(env, "POST", "/v1/inbound", body=body)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if st == 201 else 2

    addr = a.arg or env.get("MAIL_ADDR")
    if not addr:
        print("give an address or set MAIL_ADDR", file=sys.stderr)
        return 2
    if a.cmd in ("inbox", "messages"):
        st, r = req(env, "GET", "/v1/messages", {"to": addr, "limit": a.limit, "full": 1 if a.full else None})
        print(json.dumps(r, ensure_ascii=False, indent=1 if a.cmd == "inbox" else None))
        return 0 if st == 200 else 1
    if a.cmd == "latest":
        st, r = req(env, "GET", "/v1/latest", {"to": addr, "full": 1 if a.full else None})
        print(json.dumps(r, ensure_ascii=False))
        return 0 if st == 200 else 1
    if a.cmd == "code":
        st, r = req(env, "GET", "/v1/code", {"to": addr})
        print(json.dumps(r, ensure_ascii=False))
        return 0 if st == 200 and r.get("code") else 1
    if a.cmd == "wait-code":
        end = time.time() + a.timeout
        last = None
        while True:
            st, r = req(env, "GET", "/v1/code", {"to": addr})
            if st == 200 and r.get("code"):
                print(json.dumps(r, ensure_ascii=False))
                return 0
            if st not in (404, 200):
                last = r
                if st in (401, 403, 0):
                    print(json.dumps(r, ensure_ascii=False))
                    return 2
            if time.time() >= end:
                print(json.dumps({"ok": False, "code": None, "to": addr, "error": "timeout", "last": last}, ensure_ascii=False))
                return 1
            time.sleep(a.poll)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

// ecogpt-vphone-mail — inbound mailbox for the virtual iPhone farm.
//
// Routing (once Email Routing catch-all sends to this Worker):
//   email()  Cloudflare Email Routing delivers each message here; we store it in KV.
// HTTP API (Authorization: Bearer <READ_TOKEN>):
//   GET  /health                       no auth: {ok:true}
//   POST /v1/inbound                   {to, from, subject, text, html?} -> stores (tests, forwarders)
//   GET  /v1/messages?to=<addr>&limit=10   newest first (raw MIME dropped unless &full=1)
//   GET  /v1/code?to=<addr>            newest 4-8 digit code found, or 404
//   GET  /v1/latest?to=<addr>          newest message only, or 404
// Any address @<zone> works — the catch-all accepts every local part, nothing to create.

const MAX_BODY = 100000; // chars kept per body / raw field
const KEEP = 50;         // messages kept per address

function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });
}

function normAddr(a) {
  return String(a || "").trim().toLowerCase();
}

function clip(s, n) {
  s = String(s == null ? "" : s);
  return s.length > n ? s.slice(0, n) : s;
}

function extractCode(text) {
  const pats = [
    /\b(\d{6})\s+is your\s+(?:TikTok\s+)?(?:verification\s+)?code/i,
    /\b(?:verification code|your code|code is|passcode|security code|one[- ]time code|pin)\D{0,24}(\d{4,8})\b/i,
    /\b(\d{6})\b/,
    /\b(\d{4,8})\b/,
  ];
  for (const p of pats) {
    const m = text.match(p);
    if (m) return m[1];
  }
  return null;
}

function stripHtml(h) {
  return String(h || "")
    .replace(/<style[\s\S]*?<\/style>/gi, " ")
    .replace(/<script[\s\S]*?<\/script>/gi, " ")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#(\d+);/g, (_, n) => String.fromCharCode(+n))
    .replace(/\s+/g, " ")
    .trim();
}

function decodeBody(s, enc) {
  if (enc === "base64") {
    try {
      const bin = atob(s.replace(/\s+/g, ""));
      const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
      return new TextDecoder().decode(bytes);
    } catch {
      return s;
    }
  }
  if (enc === "quoted-printable") {
    const t = s.replace(/=\r?\n/g, "");
    const bytes = [];
    for (let i = 0; i < t.length; i++) {
      if (t[i] === "=" && /^[0-9A-Fa-f]{2}$/.test(t.slice(i + 1, i + 3))) {
        bytes.push(parseInt(t.slice(i + 1, i + 3), 16));
        i += 2;
      } else {
        bytes.push(t.charCodeAt(i) & 0xff);
      }
    }
    try {
      return new TextDecoder().decode(Uint8Array.from(bytes));
    } catch {
      return s;
    }
  }
  return s;
}

function decodeWords(s) {
  return String(s || "").replace(/=\?([^?]+)\?([bBqQ])\?([^?]*)\?=/g, (_, cs, e, t) => {
    try {
      if (e.toLowerCase() === "b") {
        const bin = atob(t);
        return new TextDecoder(cs).decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
      }
    } catch {}
    return t;
  });
}

// Best-effort parse of a raw RFC822 message: what a simple multipart text/plain + text/html mail gives.
export function parseRaw(raw) {
  const out = { subject: "", from: "", text: "", html: "" };
  if (!raw) return out;
  const crlf = raw.indexOf("\r\n\r\n");
  const lf = raw.indexOf("\n\n");
  const at = crlf >= 0 ? crlf : lf;
  if (at < 0) {
    out.text = raw;
    return out;
  }
  const sepLen = at === crlf ? 4 : 2;
  const head = raw.slice(0, at);
  const body = raw.slice(at + sepLen);
  const h = (n) => {
    const m = head.match(new RegExp("^" + n + ":\\s*([\\s\\S]*?)(?=\\r?\\n[^ \\t]|$)", "mi"));
    return m ? m[1].replace(/\r?\n[ \t]+/g, " ").trim() : "";
  };
  out.subject = decodeWords(h("Subject"));
  out.from = h("From");
  const ct = h("Content-Type");
  const b = ct.match(/boundary="?([^";\s]+)"?/i);
  if (/^multipart\//i.test(ct) && b) {
    for (const part of body.split("--" + b[1])) {
      const pi = Math.min(...[part.indexOf("\r\n\r\n"), part.indexOf("\n\n")].filter((x) => x >= 0));
      if (!isFinite(pi) || pi < 0) continue;
      const psep = part.indexOf("\r\n\r\n") === pi ? 4 : 2;
      const ph = part.slice(0, pi);
      const pb = part.slice(pi + psep).replace(/\r?\n$/, "");
      const pct = (ph.match(/^Content-Type:\s*([^;\r\n]+)/mi) || [])[1] || "text/plain";
      const penc = ((ph.match(/^Content-Transfer-Encoding:\s*(\S+)/mi) || [])[1] || "").toLowerCase();
      const dec = decodeBody(pb, penc);
      if (/^text\/plain/i.test(pct) && !out.text) out.text = dec;
      else if (/^text\/html/i.test(pct) && !out.html) out.html = dec;
    }
  } else {
    const enc = (h("Content-Transfer-Encoding") || "").toLowerCase();
    const dec = decodeBody(body, enc);
    if (/^text\/html/i.test(ct)) out.html = dec;
    else out.text = dec;
  }
  return out;
}

export function codeOf(rec) {
  if (rec.code) return rec.code;
  return extractCode([rec.subject, rec.text, stripHtml(rec.html)].filter(Boolean).join("\n"));
}

async function store(env, msg) {
  const to = normAddr(msg.to);
  const now = Date.now();
  const id = now.toString(36) + "-" + Math.random().toString(36).slice(2, 8);
  const text = clip(msg.text || "", MAX_BODY);
  const html = clip(msg.html || "", MAX_BODY);
  const subject = clip(msg.subject || "", 500);
  const rec = {
    id,
    to,
    from: clip(msg.from || "", 500),
    subject,
    text,
    html,
    raw: clip(msg.raw || "", MAX_BODY),
    code: extractCode([subject, text, stripHtml(html)].filter(Boolean).join("\n")),
    receivedAt: new Date(now).toISOString(),
  };
  // One padded index key per address (KV lists are eventually consistent, so a per-message listing can miss one).
  const skey = "s:" + to;
  let idx = [];
  try {
    idx = (await env.MAIL.get(skey, "json")) || [];
  } catch {}
  if (!Array.isArray(idx)) idx = [];
  const key = "m:" + to + ":" + String(now).padStart(14, "0") + ":" + id;
  // Bounded: the index tells readers what to fetch, old bodies are swept by age/prefix.
  await env.MAIL.put(key, JSON.stringify(rec));
  idx.push({ k: key, t: now, c: rec.code || null, s: subject.slice(0, 120) });
  if (idx.length > KEEP) idx = idx.slice(-KEEP);
  await env.MAIL.put(skey, JSON.stringify(idx));
  const list = await env.MAIL.list({ prefix: "m:" + to + ":" });
  const names = list.keys.map((k) => k.name).sort();
  for (const name of names.slice(0, Math.max(0, names.length - KEEP))) {
    await env.MAIL.delete(name);
  }
  return rec;
}

async function readRaw(message) {
  try {
    if (message.raw) return await new Response(message.raw).text();
  } catch {}
  return "";
}

export default {
  async email(message, env) {
    const raw = await readRaw(message);
    const p = parseRaw(raw);
    await store(env, {
      to: message.to,
      from: message.from || p.from || "",
      subject: p.subject || message.headers.get("subject") || "",
      text: p.text,
      html: p.html,
      raw,
    });
  },

  async fetch(request, env) {
    const url = new URL(request.url);
    const p = url.pathname.replace(/\/+$/, "") || "/";
    if (p === "/" || p === "/health") return json({ ok: true, service: "ecogpt-vphone-mail" });

    const auth = request.headers.get("authorization") || "";
    const tok = auth.replace(/^Bearer\s+/i, "").trim();
    if (!env.READ_TOKEN || tok !== env.READ_TOKEN) return json({ error: "unauthorized" }, 401);

    if (request.method === "POST" && p === "/v1/inbound") {
      let b;
      try {
        b = await request.json();
      } catch {
        return json({ error: "bad_json" }, 400);
      }
      const to = normAddr(b.to);
      if (!to || !to.includes("@")) return json({ error: "bad_to" }, 400);
      const rec = await store(env, {
        to,
        from: b.from || "",
        subject: b.subject || "",
        text: b.text || "",
        html: b.html || "",
        raw: b.raw || "",
      });
      return json({ ok: true, id: rec.id, to: rec.to, code: rec.code, receivedAt: rec.receivedAt }, 201);
    }

    if (request.method === "GET" && (p === "/v1/messages" || p === "/v1/code" || p === "/v1/latest")) {
      const to = normAddr(url.searchParams.get("to") || "");
      if (!to || !to.includes("@")) return json({ error: "bad_to" }, 400);
      const limit = Math.min(Math.max(parseInt(url.searchParams.get("limit") || "10", 10) || 10, 1), 50);
      let idx = [];
      try {
        idx = (await env.MAIL.get("s:" + to, "json")) || [];
      } catch {}
      if (!Array.isArray(idx)) idx = [];
      if (!idx.length) {
        const list = await env.MAIL.list({ prefix: "m:" + to + ":" });
        for (const k of list.keys.map((x) => x.name).sort().slice(-limit)) idx.push({ k });
      }
      const pick = idx.slice(-limit).reverse().map((e) => e.k).filter(Boolean);
      const items = [];
      for (const name of pick) {
        try {
          const v = await env.MAIL.get(name, "json");
          if (v) items.push(v);
        } catch {}
      }
      if (p === "/v1/latest") {
        if (!items.length) return json({ ok: false, error: "empty", to }, 404);
        if (url.searchParams.get("full") !== "1") delete items[0].raw;
        return json({ ok: true, to, message: items[0] });
      }
      if (p === "/v1/code") {
        const hit = items.find((v) => codeOf(v));
        if (!hit) return json({ ok: false, code: null, to, seen: items.length }, 404);
        return json({
          ok: true,
          to,
          code: codeOf(hit),
          subject: hit.subject,
          from: hit.from,
          receivedAt: hit.receivedAt,
          id: hit.id,
        });
      }
      if (url.searchParams.get("full") !== "1") for (const v of items) delete v.raw;
      return json({ ok: true, to, count: items.length, messages: items });
    }

    return json({ error: "not_found" }, 404);
  },
};

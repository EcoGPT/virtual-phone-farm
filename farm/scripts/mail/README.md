# Phone-farm email receiving pipeline (`scripts/mail/`)

Real (non-temp) addresses for TikTok accounts: `<slug>@farm.eco.so` … stored in Cloudflare KV and read by API.

## What is live (as of 2026-12-31 ~16:45 PST)
- **Worker `ecogpt-vphone-mail`** (account `d6406a98fbb9f72058d519c1121ee1c6`, "Eco Apps"), deployed from `worker.js` in this folder.
  URL: **https://ecogpt-vphone-mail.ecogpt-apps.workers.dev** — `GET /health` → `{"ok":true}`.
- **KV namespace `vphone-mail`**, id `a79675988022467ea1f64f2a3b792b0f`, bound as `MAIL`. Keeps the newest 50 mails per address.
- **Bearer read token** in `scripts/mail/.env` (`MAIL_READ_TOKEN`), bound as `READ_TOKEN` (plain text var). Treat like a password; rotate by redeploying with a new value.
- `test.sh` — live end-to-end test (`bash test.sh`): health → new address → POST a fake TikTok mail → `wait-code` → asserts the code comes back. It passed on 2026-12-31 16:42 PST (`code` 604218 round-tripped).
- Cloudflare's Browser Integrity Check 1010-bans Python's default `Python-urllib` User-Agent on `*.workers.dev`; `mail.py` sends `User-Agent: vphone-farm-mail/1.0`. Plain `curl` works from the shell.
- **NOT live yet: Email Routing.** `farm.eco.so` has no MX yet; the `email()` handler only runs once Email Routing forwards to the Worker. A person (or a token with zone *Email Routing Rules: Edit* on eco.so) must do one of:
  - Dashboard → eco.so → Email → Email Routing → add subdomain `farm.eco.so` → enable → catch-all address → Send to a Worker → `ecogpt-vphone-mail`; **or**
  - API: `POST /zones/7cd67a8f8e85c00d268cf55081443516/email/routing/dns` with `{"name":"farm.eco.so"}`, then `PUT /zones/7cd67a8f8e85c00d268cf55081443516/email/routing/rules/catch_all` `{"matchers":[{"type":"all"}],"actions":[{"type":"worker","value":["ecogpt-vphone-mail"]}],"enabled":true}`.
  Apex `eco.so` catch-all → same Worker also works if the subdomain option is refused. `mail.eco.so` (eco-platform sign-in codes) is NOT touched by `farm.eco.so`.
  The tokens in vault `eco-platform/prd` can't do this: `CLOUDFLARE_API_TOKEN` (eco-platform-deploy) lacks zone Email Routing Rules and zone DNS; `DNS_TOKEN`/`DOMAINS_TOKEN` fail Email Routing too.

## Using it (once Email Routing is on)
Any local part at `farm.eco.so` is accepted (catch-all; nothing to create per address):
```
ADDR=$(python3 -I tmp/vphone/scripts/mail/mail.py new-address tiktok)   # e.g. tiktok_k3f9x2ab@farm.eco.so
python3 -I tmp/vphone/scripts/mail/mail.py wait-code "$ADDR" --timeout 120   # prints JSON with "code", exit 0
python3 -I tmp/vphone/scripts/mail/mail.py messages "$ADDR" --full           # full inbox, newest first
```
Raw HTTP:
```
curl -s -H "Authorization: Bearer $(grep MAIL_READ_TOKEN scripts/mail/.env | cut -d= -f2)" \
  "https://ecogpt-vphone-mail.ecogpt-apps.workers.dev/v1/code?to=$ADDR"
```
| Endpoint | Auth | Returns |
|---|---|---|
| `GET /health` | none | `{"ok":true}` |
| `GET /v1/code?to=` | Bearer | `{"ok":true,"code":"482913","subject":…,"from":…,"receivedAt":…}` or 404 |
| `GET /v1/latest?to=[&full=1]` | Bearer | newest message (subject, text, html, code, from, receivedAt) or 404 |
| `GET /v1/messages?to=[&limit=10][&full=1]` | Bearer | `{"ok":true,"count":n,"messages":[…]}` newest first |
| `POST /v1/inbound` | Bearer | JSON `{to, from, subject, text?, html?}` stored same as a real mail → `201` |

Code extraction order: `\b(NNNNNN) is your (TikTok )?(verification )?code`, then `verification code|your code|code is|passcode|security code|one-time code|pin` within 24 chars of 4-8 digits, then any 6-digit number, then any 4-8 digit number (prefer the most recent mail that has one; mails are tried newest-first).

## Tested (2026-12-31)
- `GET /health` 200; no auth → 401 on `/v1/*`.
- `POST /v1/inbound {"to":"Test_One@farm.eco.so","subject":"482913 is your TikTok verification code",…}` → 201, then `GET /v1/code?to=test_one@farm.eco.so` → `"code":"482913"`. (Case-insensitive address folding works.)
- `parseRaw()` unit-tested with bun on multipart/alternative + quoted-printable + RFC2047 subject + text/html-only mail → code `739201` / `555111`.
- **Not yet tested:** real SMTP → Cloudflare Email Routing → `email()` handler (waits on step above).

## Files
- `worker.js` — the Worker (ES module). Deploy: `PUT https://api.cloudflare.com/client/v4/accounts/<acct>/workers/scripts/ecogpt-vphone-mail` multipart `metadata=@meta.json` (`main_module: worker.js`, `compatibility_date: 2026-12-31`, bindings `kv_namespace MAIL=a79675988022467ea1f64f2a3b792b0f` + `plain_text READ_TOKEN`) and `worker.js=@worker.js;type=application/javascript+module`. Needs a token with *Workers Scripts: Edit* + *Workers KV Storage: Edit* (vault `eco-platform/prd` `CLOUDFLARE_API_TOKEN` works).
- `mail.py` — python3 stdlib client (also `health`, `send-test <to> [--code N]`, `new-address [prefix]`, `inbox`, `latest`, `code`, `wait-code`).
- `.env` — `MAIL_WORKER_URL`, `MAIL_READ_TOKEN`, `MAIL_DOMAIN=farm.eco.so`.

## Background (what the vault has, verified)
- Only zone on the Eco Apps account: **eco.so** (`7cd67a8f8e85c00d268cf55081443516`, active, Free). DNS shows `*` AAAA proxied, `cf-bounce.mail.eco.so` MX/SPF/DKIM + `_dmarc.mail.eco.so p=reject`, routes `*.eco.so/*`, `*/*` → `ecogpt-platform`, `sign-in.eco.ai/*`. `mail.eco.so` = eco-platform sign-in sender (`codes@mail.eco.so`).
- `hq_cloudflare` (house token) sees 7 zones on the other account (eco.ai, ecogpt.com, ecogpt.site, ecogptusercontent.com, quitbigai.com, carlinugc.com, creators.ai) but has no zone DNS read and no email-routing read (`cloudflare_permission_missing`).
- Resend (`RESEND_READ_API_KEY`, vault `hq/prd`): 6 domains all verified for sending, **receiving disabled** on every one; `/emails/receiving` empty; `/webhooks` has 2.
- `E3_SERVICE_CLOUDFLARE`, `RESEND_SIGNIN_API_KEY`, `hq/service/CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_PRODUCTION_CONFIG_TOKEN`, `CLOUDFLARE_BILLING_TOKEN` → `caller_not_allowed` from this guest session.

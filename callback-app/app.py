#!/usr/bin/env python3
"""
Callback / verification-code website.

Pure Python standard library: no pip installs needed.
- Website:      http://127.0.0.1:8000/
- Database:     SQLite (callback.db, created automatically)
- API:          POST /api/request, POST /api/verify,
                GET  /api/requests, GET /api/health

By default it runs in SIMULATION mode: requests are saved to the database
and shown in the live log, but no real call/SMS is sent.

To send real calls/SMS, create a Twilio account, buy/verify a sender
number, and set these environment variables before starting:

    TWILIO_ACCOUNT_SID=...
    TWILIO_AUTH_TOKEN=...
    TWILIO_FROM_NUMBER=+1xxxxxxxxxx

The recipient then sees your Twilio number (a number they don't know).
You cannot spoof an arbitrary "unknown" number: carriers and Twilio only
allow sender numbers you own or have verified. Only contact numbers whose
owner has consented (the form enforces a consent checkbox + rate limit).
"""

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "callback.db"
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
MAX_REQUESTS_PER_HOUR = 3
CODE_TTL_MINUTES = 10


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT NOT NULL,
            channel TEXT NOT NULL CHECK (channel IN ('sms', 'call')),
            code_hash TEXT NOT NULL,
            status TEXT NOT NULL,
            provider_id TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            verified_at TEXT
        )
        """
    )
    return conn


def normalize_phone(raw: str) -> str | None:
    """Accept +8801..., 8801..., 01... (Bangladesh) or any +E.164 number."""
    value = re.sub(r"[\s\-()]", "", (raw or "").strip())
    if re.fullmatch(r"01[3-9]\d{8}", value):
        return "+880" + value[1:]
    if re.fullmatch(r"8801[3-9]\d{8}", value):
        return "+" + value
    if re.fullmatch(r"\+\d{8,15}", value):
        return value
    return None


def mask_phone(phone: str) -> str:
    return phone[:5] + "•••" + phone[-3:] if len(phone) > 8 else "•••"


def hash_code(phone: str, code: str) -> str:
    return hashlib.sha256(f"{phone}:{code}".encode()).hexdigest()


def twilio_configured() -> bool:
    return all(
        os.environ.get(k)
        for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")
    )


def send_via_twilio(phone: str, channel: str, code: str) -> str:
    """Send a real SMS or voice call through Twilio's REST API."""
    sid = os.environ["TWILIO_ACCOUNT_SID"]
    token = os.environ["TWILIO_AUTH_TOKEN"]
    sender = os.environ["TWILIO_FROM_NUMBER"]
    message = f"Your verification code is {code}. It expires in {CODE_TTL_MINUTES} minutes."

    if channel == "sms":
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        data = {"To": phone, "From": sender, "Body": message}
    else:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json"
        spoken = " ".join(code)  # read digits one by one
        twiml = (
            f"<Response><Say voice='alice'>Hello. Your verification code is "
            f"{spoken}. I repeat, {spoken}.</Say></Response>"
        )
        data = {"To": phone, "From": sender, "Twiml": twiml}

    request = urllib.request.Request(
        url,
        data=urllib.parse.urlencode(data).encode(),
        headers={
            "Authorization": "Basic "
            + base64.b64encode(f"{sid}:{token}".encode()).decode()
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read()).get("sid", "")


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#14532d">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon.svg" type="image/svg+xml">
<title>Call Me Back</title>
<style>
  *{box-sizing:border-box} body{margin:0;font-family:system-ui,-apple-system,Segoe UI,sans-serif;
  background:linear-gradient(160deg,#0f172a,#14532d);color:#f8fafc;min-height:100vh;
  display:flex;align-items:center;justify-content:center;padding:20px}
  main{width:min(560px,100%)} .card{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.18);
  border-radius:20px;padding:28px;backdrop-filter:blur(8px)}
  h1{margin:0 0 8px;font-size:32px} p{color:#cbd5e1;line-height:1.5}
  label{display:block;margin:16px 0 6px;font-weight:600}
  input[type=tel],input[type=text]{width:100%;padding:14px;border-radius:12px;border:1px solid #475569;
  background:#0f172a;color:#fff;font-size:18px}
  .row{display:flex;gap:10px;margin-top:14px} .row label{flex:1;margin:0;padding:14px;text-align:center;
  border:1px solid #475569;border-radius:12px;cursor:pointer;font-weight:600}
  .row input{accent-color:#22c55e} .consent{display:flex;gap:10px;align-items:flex-start;font-weight:400}
  button{width:100%;margin-top:18px;padding:15px;border:0;border-radius:12px;background:#22c55e;
  color:#052e16;font-size:17px;font-weight:800;cursor:pointer} button:disabled{opacity:.55}
  #result{margin-top:16px;min-height:24px} .ok{color:#86efac}.err{color:#fca5a5}
  h2{font-size:18px;margin:28px 0 10px} li{color:#cbd5e1;margin:6px 0}
  code{background:rgba(255,255,255,.12);padding:2px 6px;border-radius:6px}
</style></head><body><main><div class="card">
  <h1>📞 Call Me Back</h1>
  <p>Enter your number and choose a call or SMS. The backend generates a
  verification code, saves the request in the database, and sends it from
  the service number.</p>
  <form id="form">
    <label for="phone">Your phone number</label>
    <input id="phone" type="tel" placeholder="01XXXXXXXXX or +8801XXXXXXXXX" required>
    <div class="row">
      <label><input type="radio" name="channel" value="call" checked> Voice call</label>
      <label><input type="radio" name="channel" value="sms"> SMS</label>
    </div>
    <label class="consent"><input id="consent" type="checkbox" required>
      <span>This is my number, or the owner agreed to receive this call/message.</span></label>
    <button id="send">Send me the code</button>
  </form>
  <div id="result" role="status"></div>
  <form id="verifyForm" hidden>
    <label for="code">Enter the 6-digit code you received</label>
    <input id="code" type="text" inputmode="numeric" maxlength="6" placeholder="123456">
    <button>Verify code</button>
  </form>
  <h2>Live database log <small>(numbers masked)</small></h2>
  <ul id="log"></ul>
  <p><small>API: <code>POST /api/request</code> · <code>POST /api/verify</code> ·
  <code>GET /api/requests</code></small></p>
</div></main>
<script>
const $=id=>document.getElementById(id);
async function refresh(){
  const r=await fetch('/api/requests'); const data=await r.json();
  $('log').innerHTML=data.requests.map(x=>
    `<li>#${x.id} ${x.channel==='call'?'📞':'💬'} ${x.phone} — ${x.status}`+
    `${x.verified?' ✅ verified':''} <small>${x.created_at}</small></li>`).join('')
    || '<li>No requests yet.</li>';
}
$('form').addEventListener('submit',async e=>{
  e.preventDefault(); $('send').disabled=true; $('result').textContent='Sending…';
  const body={phone:$('phone').value,consent:$('consent').checked,
    channel:document.querySelector('input[name=channel]:checked').value};
  const r=await fetch('/api/request',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)});
  const data=await r.json(); $('send').disabled=false;
  $('result').className=r.ok?'ok':'err';
  $('result').textContent=r.ok?data.message:data.error;
  if(r.ok)$('verifyForm').hidden=false;
  refresh();
});
$('verifyForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const r=await fetch('/api/verify',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({phone:$('phone').value,code:$('code').value})});
  const data=await r.json();
  $('result').className=r.ok?'ok':'err';
  $('result').textContent=r.ok?data.message:data.error;
  refresh();
});
refresh();
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js');}
</script></body></html>"""

MANIFEST = json.dumps(
    {
        "name": "Call Me Back",
        "short_name": "CallBack",
        "description": "Request a verification call or SMS to your own number.",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#0f172a",
        "theme_color": "#14532d",
        "icons": [
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"}
        ],
    }
)

SERVICE_WORKER = """
self.addEventListener('install', event => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(clients.claim()));
self.addEventListener('fetch', event => {
  // Always go to the network for API calls; fall back to cache for the page.
  if (event.request.url.includes('/api/')) return;
  event.respondWith(fetch(event.request).catch(() => caches.match(event.request)));
});
"""

ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<rect width="512" height="512" rx="96" fill="#14532d"/>
<text x="256" y="330" font-size="260" text-anchor="middle">📞</text>
</svg>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep the console readable
        print(f"{self.command} {self.path}")

    def send_json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return {}

    def do_GET(self):
        if self.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path in ("/manifest.webmanifest", "/sw.js", "/icon.svg"):
            assets = {
                "/manifest.webmanifest": (MANIFEST, "application/manifest+json"),
                "/sw.js": (SERVICE_WORKER, "text/javascript"),
                "/icon.svg": (ICON, "image/svg+xml"),
            }
            text, content_type = assets[self.path]
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/health":
            self.send_json(
                200,
                {
                    "ok": True,
                    "mode": "twilio" if twilio_configured() else "simulation",
                    "database": "sqlite",
                },
            )
        elif self.path == "/api/requests":
            with db() as conn:
                rows = conn.execute(
                    "SELECT * FROM requests ORDER BY id DESC LIMIT 20"
                ).fetchall()
            self.send_json(
                200,
                {
                    "requests": [
                        {
                            "id": r["id"],
                            "phone": mask_phone(r["phone"]),
                            "channel": r["channel"],
                            "status": r["status"],
                            "verified": bool(r["verified_at"]),
                            "created_at": r["created_at"],
                        }
                        for r in rows
                    ]
                },
            )
        else:
            self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if self.path == "/api/request":
            data = self.read_json()
            phone = normalize_phone(data.get("phone", ""))
            channel = data.get("channel", "call")
            if not phone:
                return self.send_json(400, {"error": "Enter a valid phone number."})
            if channel not in ("sms", "call"):
                return self.send_json(400, {"error": "Channel must be sms or call."})
            if data.get("consent") is not True:
                return self.send_json(
                    400, {"error": "Consent is required before contacting a number."}
                )

            now = datetime.now(timezone.utc)
            with db() as conn:
                recent = conn.execute(
                    "SELECT COUNT(*) c FROM requests WHERE phone=? AND created_at>=?",
                    (phone, (now - timedelta(hours=1)).isoformat()),
                ).fetchone()["c"]
                if recent >= MAX_REQUESTS_PER_HOUR:
                    return self.send_json(
                        429,
                        {"error": "Too many requests for this number. Try again later."},
                    )

                code = f"{secrets.randbelow(1_000_000):06d}"
                status, provider_id = "simulated", None
                if twilio_configured():
                    try:
                        provider_id = send_via_twilio(phone, channel, code)
                        status = "sent"
                    except Exception as exc:  # provider/network failure
                        return self.send_json(
                            502, {"error": f"Could not send via Twilio: {exc}"}
                        )

                cursor = conn.execute(
                    """INSERT INTO requests
                       (phone, channel, code_hash, status, provider_id,
                        created_at, expires_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        phone,
                        channel,
                        hash_code(phone, code),
                        status,
                        provider_id,
                        now.isoformat(timespec="seconds"),
                        (now + timedelta(minutes=CODE_TTL_MINUTES)).isoformat(
                            timespec="seconds"
                        ),
                    ),
                )
                request_id = cursor.lastrowid

            payload = {
                "ok": True,
                "request_id": request_id,
                "phone": mask_phone(phone),
                "channel": channel,
                "status": status,
                "message": (
                    f"A {channel} with your code is on its way to {mask_phone(phone)}."
                    if status == "sent"
                    else "Saved to the database in simulation mode. "
                    "Add Twilio keys to send a real call/SMS."
                ),
            }
            if status == "simulated":
                # Demo only: lets you test verification before buying a number.
                payload["demo_code"] = code
                payload["message"] += f" Demo code: {code}"
            return self.send_json(201, payload)

        if self.path == "/api/verify":
            data = self.read_json()
            phone = normalize_phone(data.get("phone", ""))
            code = str(data.get("code", "")).strip()
            if not phone or not re.fullmatch(r"\d{6}", code):
                return self.send_json(400, {"error": "Enter the 6-digit code."})
            now = datetime.now(timezone.utc)
            with db() as conn:
                row = conn.execute(
                    """SELECT * FROM requests WHERE phone=? AND verified_at IS NULL
                       ORDER BY id DESC LIMIT 1""",
                    (phone,),
                ).fetchone()
                if not row or row["expires_at"] < now.isoformat():
                    return self.send_json(
                        400, {"error": "Code expired. Request a new one."}
                    )
                if not hmac.compare_digest(row["code_hash"], hash_code(phone, code)):
                    return self.send_json(400, {"error": "Wrong code."})
                conn.execute(
                    "UPDATE requests SET verified_at=? WHERE id=?",
                    (now.isoformat(timespec="seconds"), row["id"]),
                )
            return self.send_json(200, {"ok": True, "message": "✅ Number verified!"})

        return self.send_json(404, {"error": "Not found"})


if __name__ == "__main__":
    db().close()
    mode = "Twilio (real calls/SMS)" if twilio_configured() else "SIMULATION"
    print(f"Call Me Back running at http://{HOST}:{PORT}  [{mode}]")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()

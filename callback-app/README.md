# Call Me Back — app

An installable app (PWA) with a Python backend, SQLite database and API.
A user enters their own phone number, chooses a voice call or SMS, and
receives a 6-digit verification code from the service number. Requests are
saved in the database and shown in a live, masked log.

Pure Python standard library — nothing to install.

## Run it

```bash
python3 app.py
# open http://127.0.0.1:8000
```

On Android, run it in Termux the same way, open the page in Chrome, then use
Chrome's **Add to Home screen / Install app** to install it like a normal app.

## How it works

1. **Database** — SQLite (`callback.db`, created automatically) with a
   `requests` table: phone, channel, hashed code, status, timestamps.
2. **API** — `POST /api/request`, `POST /api/verify`, `GET /api/requests`,
   `GET /api/health`.
3. **App shell** — `/manifest.webmanifest`, `/sw.js` and `/icon.svg` make the
   page installable as a PWA.
4. **Call/SMS** — simulation mode by default (demo code shown on screen).
   Set the Twilio environment variables in `.env.example` to send real
   calls/SMS from your Twilio number.

## Safety built in

- Consent checkbox required before contacting any number
- Max 3 requests per number per hour
- Codes are stored hashed, expire after 10 minutes
- Phone numbers are masked in the public log
- You can only send from numbers you own/verified — no spoofing

## Files

- `app.py` — app page + backend API + database, one file
- `.env.example` — Twilio settings template (never commit real keys)
- `.gitignore` — keeps the database and secrets out of GitHub

# Athena — Brevo Email Integration Setup Guide

Athena supports **both** Brevo transactional email delivery methods through a single backend switch:

- `EMAIL_PROVIDER=smtp` — Brevo SMTP Relay (`smtp-relay.brevo.com:587`, STARTTLS)
- `EMAIL_PROVIDER=api` — Brevo Transactional Email API (`POST https://api.brevo.com/v3/smtp/email`)

You never need to change any Python, database, or React code to switch providers.

> **Security rule:** Never paste SMTP keys or API keys into chat, commit `code/backend/.env`, or expose credentials to React (`VITE_*`). Enter all credentials manually in your local `.env` or hosting dashboard (e.g. Render).

---

## 1. Create a Brevo Account

1. Go to https://www.brevo.com and sign up for a free account (includes 300 transactional emails/day).
2. Complete email verification and profile onboarding so transactional sending is activated.

## 2. Add a Sender

1. Log in to the Brevo dashboard.
2. Click your account name (top-right) → **Senders, Domains & Dedicated IPs**.
3. Open the **Senders** tab and click **Add a sender**.
4. Enter:
   - **From Name:** `Athena Verification`
   - **From Email:** an email address you own and can verify (e.g. `noreply@yourdomain.com` or your personal/project Gmail while testing).
5. Save the sender.

## 3. Verify the Sender Email

1. Open the inbox for the email address you added.
2. Find the verification email from Brevo and click the confirmation link (or enter the verification code).
3. Refresh the **Senders** tab in Brevo and confirm the sender shows as **Verified**.
4. Copy this exact email address into `BREVO_SENDER_EMAIL` in `code/backend/.env`.

## 4. Authenticate a Custom Domain (Recommended for Production)

If you own a custom domain, authenticating it prevents emails from landing in spam:

1. In Brevo, go to **Senders, Domains & Dedicated IPs → Domains → Add a domain**.
2. Enter your domain (e.g. `yourdomain.com`).
3. Brevo will display DNS records (typically a **Brevo code TXT**, **DKIM** record(s), and a **DMARC** TXT record).
4. Add those exact records at your DNS provider (Cloudflare, Namecheap, Route53, etc.).
5. Wait for DNS propagation, then click **Authenticate this email domain** in Brevo until all records show green checkmarks.

*(Skip this step temporarily if you are testing with a single verified sender address.)*

## 5. Generate an SMTP Key (for `EMAIL_PROVIDER=smtp`)

1. In Brevo, go to **SMTP & API** (under your account menu → **SMTP & API**, or left sidebar depending on UI layout).
2. Open the **SMTP** tab.
3. Click **Generate a new SMTP key**.
4. Name it `Athena Local SMTP` (or `Athena Production SMTP`).
5. **Copy the generated SMTP key immediately** — Brevo shows it only once.
6. Enter it as `BREVO_SMTP_KEY` in `code/backend/.env`.

## 6. Find Your SMTP Login (for `EMAIL_PROVIDER=smtp`)

1. On the same **SMTP & API → SMTP** tab, locate the **SMTP Settings** box.
2. Copy the **Login** value (it usually looks like `xxxxxx@smtp-brevo.com` or your Brevo account login email — **do not** confuse this with `BREVO_SENDER_EMAIL`).
3. Confirm:
   - **SMTP Server:** `smtp-relay.brevo.com` → `BREVO_SMTP_HOST`
   - **Port:** `587` → `BREVO_SMTP_PORT`
   - **Login:** → `BREVO_SMTP_LOGIN`

## 7. Generate an API Key (for `EMAIL_PROVIDER=api`)

1. In Brevo, go to **SMTP & API → API Keys**.
2. Click **Generate a new API key**.
3. Name it `Athena Transactional API`.
4. **Copy the key immediately** (it starts with `xkeysib-`) — Brevo shows it only once.
5. Enter it as `BREVO_API_KEY` in `code/backend/.env`.

## 8. Where Each Value Goes in `code/backend/.env`

| Variable               | Manual Value?                    | Brevo Dashboard Location                                         | Used When     |
| ---------------------- | -------------------------------- | ---------------------------------------------------------------- | ------------- |
| `EMAIL_PROVIDER`     | Choose `smtp` or `api`       | — (starts with `smtp`)                                        | Always        |
| `BREVO_SMTP_HOST`    | Default `smtp-relay.brevo.com` | **SMTP & API → SMTP → SMTP Server**                      | `smtp` only |
| `BREVO_SMTP_PORT`    | Default `587`                  | **SMTP & API → SMTP → Port**                             | `smtp` only |
| `BREVO_SMTP_LOGIN`   | **Yes**                    | **SMTP & API → SMTP → Login**                            | `smtp` only |
| `BREVO_SMTP_KEY`     | **Yes**                    | **SMTP & API → SMTP → SMTP Keys**                        | `smtp` only |
| `BREVO_API_KEY`      | **Yes**                    | **SMTP & API → API Keys**                                 | `api` only  |
| `BREVO_SENDER_EMAIL` | **Yes**                    | **Senders, Domains & Dedicated IPs → Senders** (verified) | Both          |
| `BREVO_SENDER_NAME`  | Default `Athena Verification`  | Display name shown to recipients                                 | Both          |
| `BREVO_REPLY_TO`     | Optional (**Yes** if used) | Mailbox where student replies go                                 | Both          |
| `EMAIL_TIMEOUT`      | Default `15`                   | Socket/HTTP timeout in seconds                                   | Both          |

> Note: When `EMAIL_PROVIDER=smtp`, `BREVO_API_KEY` is **not** required. When `EMAIL_PROVIDER=api`, `BREVO_SMTP_LOGIN` and `BREVO_SMTP_KEY` are **not** required.

## 9. Configure Brevo SMTP Relay

In `code/backend/.env`:

```env
EMAIL_PROVIDER=smtp
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend

BREVO_SMTP_HOST=smtp-relay.brevo.com
BREVO_SMTP_PORT=587
BREVO_SMTP_LOGIN=YOUR_SMTP_LOGIN
BREVO_SMTP_KEY=YOUR_SMTP_KEY

BREVO_SENDER_EMAIL=YOUR_VERIFIED_EMAIL
BREVO_SENDER_NAME=Athena Verification
BREVO_REPLY_TO=YOUR_REPLY_TO_EMAIL
EMAIL_TIMEOUT=15
```

## 10. Configure Brevo Transactional Email API

In `code/backend/.env`:

```env
EMAIL_PROVIDER=api

BREVO_API_KEY=YOUR_API_KEY

BREVO_SENDER_EMAIL=YOUR_VERIFIED_EMAIL
BREVO_SENDER_NAME=Athena Verification
BREVO_REPLY_TO=YOUR_REPLY_TO_EMAIL
EMAIL_TIMEOUT=15
```

*(API mode uses HTTPS port `443` and is recommended on cloud platforms such as Render if outbound SMTP port `587` is restricted or slow.)*

## 11. Switch Between SMTP and API

Change **one line** in `code/backend/.env` (or Render Environment Variables):

```env
# SMTP Relay
EMAIL_PROVIDER=smtp

# OR Transactional Email API
EMAIL_PROVIDER=api
```

You do **not** need to modify OTP logic, models, endpoints, or frontend code.

## 12. Restart Django After Changing the Provider

- **Local development:** Press `Ctrl+C` in the terminal running `manage.py runserver`, then start it again:
  ```bash
  cd /Users/arman/Documents/Athena/code/backend
  /Users/arman/Documents/Athena/.venv/bin/python manage.py runserver
  ```
- **Production (Render):** Update `EMAIL_PROVIDER` (and any changed credentials) in **Render → Environment**, then click **Save Changes** (or trigger **Manual Deploy / Restart**).

Django reads `.env` once at startup, so a restart is required for provider changes to take effect.

## 13. Install Dependencies, Apply Migrations & Run Automated Tests

```bash
cd /Users/arman/Documents/Athena/code/backend

# Install backend dependencies (requests is already included)
/Users/arman/Documents/Athena/.venv/bin/pip install -r requirements.txt

# Apply migration 0005 to PostgreSQL/Neon (if not already applied)
/Users/arman/Documents/Athena/.venv/bin/python manage.py migrate core

# Run full API + Brevo email service test suite (zero real emails sent)
/Users/arman/Documents/Athena/.venv/bin/python manage.py test api

# Run only Brevo email service tests
/Users/arman/Documents/Athena/.venv/bin/python manage.py test api.test_email_service
```

## 14. Test Real Email Delivery Manually

After adding your real Brevo credentials to `code/backend/.env`, run (replacing the recipient with your own inbox):

```bash
cd /Users/arman/Documents/Athena/code/backend
/Users/arman/Documents/Athena/.venv/bin/python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from api.services.email_service import send_transactional_email
result = send_transactional_email(
    recipient='your-test-inbox@example.com',
    subject='Athena — Brevo Delivery Test',
    text_content='Brevo email delivery is configured correctly for Athena.',
    html_content='<p><strong>Brevo email delivery</strong> is configured correctly for Athena.</p>',
)
print(result)
"
```

Expected output:

- SMTP mode: `{'success': True, 'provider': 'smtp', 'message_id': None}`
- API mode: `{'success': True, 'provider': 'api', 'message_id': '<...@smtp-relay.mailin.fr>'}`

To test the branded OTP email template specifically:

```bash
cd /Users/arman/Documents/Athena/code/backend
/Users/arman/Documents/Athena/.venv/bin/python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from api.otp_service import send_otp_email
print(send_otp_email('your-test-inbox@example.com', '123456', 'SIGNUP', 'Thapar Institute'))
"
```

*(For local testing without any Brevo credentials, set `EMAIL_PROVIDER=smtp` and `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` so OTP emails print in your Django terminal.)*

## 15. Troubleshooting Common Errors

| Symptom / Error                                                          | Likely Cause                                                                                       | Fix                                                                                          |
| ------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `EmailConfigurationError: Missing required SMTP configuration...`      | Missing `BREVO_SMTP_LOGIN`, `BREVO_SMTP_KEY`, or `BREVO_SENDER_EMAIL`                        | Fill all required SMTP variables in `.env` and restart Django.                             |
| `EmailConfigurationError: Missing required Brevo API configuration...` | Missing `BREVO_API_KEY` or `BREVO_SENDER_EMAIL`                                                | Fill both variables in `.env` and restart Django.                                          |
| `EmailConfigurationError: Invalid EMAIL_PROVIDER...`                   | Typo in `EMAIL_PROVIDER`                                                                         | Use exactly `smtp` or `api`.                                                             |
| SMTP `535 Authentication failed`                                       | Wrong `BREVO_SMTP_LOGIN` or `BREVO_SMTP_KEY` (e.g. using account password instead of SMTP key) | Copy exact SMTP Login and generate a new SMTP Key from **SMTP & API → SMTP**.         |
| API `HTTP 401`                                                         | Invalid, revoked, or malformed `BREVO_API_KEY`                                                   | Generate a fresh API key (`xkeysib-...`) in **SMTP & API → API Keys**.              |
| API `HTTP 400` / sender rejected                                       | `BREVO_SENDER_EMAIL` not verified in Brevo                                                       | Verify the sender in **Senders, Domains & Dedicated IPs → Senders**.                  |
| SMTP connection timeout on Render/cloud                                  | Outbound port `587` blocked or throttled by host                                                 | Switch to `EMAIL_PROVIDER=api` (uses HTTPS port `443`) and restart.                      |
| Email lands in spam                                                      | Unauthenticated sender domain / strict recipient filter                                            | Authenticate your custom domain (SPF/DKIM/DMARC) in Brevo.                                   |
| No email received but API returned 200                                   | Check `EMAIL_BACKEND` (may be `console`) or check spam/Brevo logs                              | Verify `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` and inspect Brevo logs. |

> **Why Athena does not auto-fallback from SMTP to API on timeout:** If a timeout happens after Brevo already accepted the message, retrying on the other provider would send duplicate OTP emails. Athena raises `EmailDeliveryError` instead, deletes the undelivered OTP record, and returns HTTP `503` so the user can retry cleanly.

## 16. Check Brevo Transactional Email Logs

1. Log in to Brevo.
2. Go to **Transactional → Logs** (and **Transactional → Statistics** for aggregate metrics).
3. Filter by recipient email, sender, or date range.
4. Inspect event statuses: **Requests**, **Delivered**, **Soft/Hard Bounce**, **Blocked**, or **Deferred**.
5. For API mode, match the `message_id` returned by `send_transactional_email()` to locate the exact email event.

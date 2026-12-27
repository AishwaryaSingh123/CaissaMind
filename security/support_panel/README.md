# Support portal

Run the customer ticket portal separately from the admin panel:

```powershell
python -m uvicorn security.support_panel.main:app --host 127.0.0.1 --port 9001
```

Open `http://127.0.0.1:9001/`. The admin dashboard remains on port 9000.

The support API stores ticket content and replies encrypted with the same
PBKDF2-HMAC-SHA256 (310,000 iterations) and AES-256-GCM flow as the admin
ticket form. Customers need their ticket ID and passphrase to read status,
content, and support replies. Admin status changes and replies require the
admin token and configured IP allowlist.

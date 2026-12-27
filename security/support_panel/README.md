# Support portal

Run the legacy support portal redirect separately from the admin panel:

```powershell
python -m uvicorn security.support_panel.main:app --host 127.0.0.1 --port 9001
```

Open `http://127.0.0.1:9001/`. It redirects to the in-app support page at
`http://localhost:3000/support.html`. The admin dashboard remains on port 9000.

Support ticket content and replies are encrypted at rest with a **server-managed
master key** (`SUPPORT_TICKET_MASTER_KEY` or local key file at
`SUPPORT_TICKET_KEY_PATH`, default `./data/support_ticket_master.key`) using
envelope AES-256-GCM. They are **not** end-to-end encrypted and do not use a
customer passphrase. Customers authenticate with their account JWT and can read
only their own tickets; admin status changes, decryption, and replies require
the admin JWT and configured IP allowlist.

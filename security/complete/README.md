# Solo Crypto Lab

A detached, standalone chess-themed cryptography demonstration. The original security admin service continues to run on port 9000 and does not mount this lab. The original admin dashboard has its own cryptographic performance report.

## Run it locally

To run the original security admin and dashboard, use port 9000 as before:

```powershell
.\.venv\Scripts\python.exe -m uvicorn security.admin_panel.main:app --host 127.0.0.1 --port 9000
```

For the detached Crypto Lab only, start it separately on port 8765:

```powershell
.\.venv\Scripts\python.exe -m security.complete.app
```

If the selected Python environment does not have the lab dependencies, install them once:

```powershell
.\.venv\Scripts\python.exe -m pip install -r security\complete\requirements.txt
```

Open these URLs on the same laptop:

- Existing admin dashboard: <http://127.0.0.1:9000/ui/dashboard.html>
- Detached lab player / sender: <http://127.0.0.1:8765/user.html>
- Detached lab ciphertext view: <http://127.0.0.1:8765/admin.html>

Use two separate browser profiles, or one normal and one private window. Both are separate entities while sharing the same locally running relay.

## Exact two-browser demonstration

1. Start the detached lab once in PowerShell. Keep that window open; the lab stores encrypted envelopes in `security\complete\data\crypto_lab.sqlite3`.
2. In Browser A, open `user.html`. In Browser B, open `admin.html`.
3. Use the same room code in both pages (default: `caissa-demo`) and enter the same demo passphrase in both. The passphrase is used only in each browser to derive an AES key; it is not sent to the relay.
4. In Browser A, send chess text, a move, or a board image.
5. In Browser B, the inbox refreshes automatically. It shows ciphertext and signed metadata. For an image, the admin view also renders the ciphertext bytes as a random-looking noise image.
6. In Browser A, refresh the inbox if needed, enter the passphrase, and choose **Decrypt as recipient**. The original chess text/move or image appears. The server never receives the decrypted data or passphrase.
7. Try a wrong passphrase in the recipient view; AES-GCM authentication must fail. Change the encrypted envelope or resend the same sequence/nonce; the relay rejects invalid signatures and duplicate/out-of-order packets.
8. Use the **Cryptography demonstrations** tabs in either page for local text/image encryption, the confusion/diffusion/avalanche measurements, browser performance chart, SHA-256 digest, and signature creation/verification. Change the signed PGN and use the tamper button to show verification failure.

The Crypto Lab is not mounted into, or a replacement for, the original 9000 admin service. Its own admin-style ciphertext view hides send controls and emphasizes the ciphertext-only inbox; the user view can send and decrypt. Both expose the demonstration tabs so Solo items can be presented in the GUI.

## Python console demonstration

Run the console version in another PowerShell window:

```powershell
.\.venv\Scripts\python.exe security\complete\demo.py
```

It prints plaintext/ciphertext, AES encryption/decryption timings, image round-trip and noise-preview paths, cipher metrics, digest and hash timing, ECDSA signature/public key and verification timings, and a performance table. It also writes `decrypted_image.png`, `ciphertext_noise.png`, and `signature.txt` under `security\complete\demo-output\`.

To use your own board image and output location:

```powershell
.\.venv\Scripts\python.exe security\complete\demo.py --image "C:\path\to\chessboard.png" --output-dir "$env:TEMP\caissa-crypto-demo"
```

## What the cryptography demonstrates

- **Confidentiality and integrity:** AES-256-GCM encrypts locally and authenticates ciphertext. The relay stores the ciphertext, random salt/IV, and public metadata only.
- **Move authentication and replay defense:** Each packet includes a room, sender key ID, increasing sequence, timestamp, and random nonce. ECDSA P-256 verifies the signed envelope; the relay pins each ephemeral sender ID to its first public key and rejects invalid signatures, stale timestamps, duplicate nonces, and reused/out-of-order sequence numbers.
- **Image visualization:** Ciphertext bytes are mapped to RGB pixels for a noise-like admin preview. This is only a visualization; it is not an encrypted image format. The recipient reconstructs the original image by decrypting the ciphertext.
- **Hashing:** SHA-256 is demonstrated with a PGN. Pre-image, second-pre-image, and collision resistance are explained as security properties, not proven by a single run.
- **Metrics:** Input-bit changes measure diffusion/avalanche; key-bit changes measure key sensitivity (confusion). The 50% bit-level value is a reference across samples. Character-level values are observed, not guaranteed to be 100%.
- **Performance:** The GUI measures browser Web Crypto; the script measures Python `cryptography`. Results depend on the laptop, browser, runtime, and payload size.

## Local-demo limitations

This is a localhost educational lab, not a production messaging system. The first public key seen for a random browser-session sender ID is trusted (trust-on-first-use), so it demonstrates signed packet integrity and key possession rather than verified real-world identity. Keys are ephemeral in the page; the demo passphrase is manually shared. Use HTTPS/WSS, authenticated user-to-key binding, secure key lifecycle/storage, and a persistent replay policy for a production feature.

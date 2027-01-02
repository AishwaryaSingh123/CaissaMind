# Wave 6 Design Note — Omnichannel Messaging, Guest Opponents, Voice & Live Companion Daemon

- **Branch:** `wave6/omnichannel-daemon-voice` (from `origin/main` `2bb2138`)
- **Goal:** Unified messaging bot webhook layer for **Telegram, WhatsApp, Discord, and Instagram**, **external/unregistered opponent** support via guest sessions, **LiveKit SFU / WebRTC voice** signaling, and a **fair-play live game companion daemon**.

## Platform Coverage & Signature Verification (Official APIs Only)

| Channel | Endpoint | Cryptographic Verification |
| --- | --- | --- |
| **Telegram** | `POST /comms/webhooks/telegram` | Constant-time `X-Telegram-Bot-Api-Secret-Token` |
| **WhatsApp Business** | `GET/POST /comms/webhooks/whatsapp` | `hub.verify_token` challenge + Meta `X-Hub-Signature-256` HMAC-SHA256 |
| **Instagram (Meta)** | `GET/POST /comms/webhooks/instagram` | `hub.verify_token` challenge + Meta `X-Hub-Signature-256` HMAC-SHA256 |
| **Discord** | `POST /comms/webhooks/discord` | **Ed25519** signature check (`X-Signature-Ed25519` + `X-Signature-Timestamp`) |

## External / Unregistered Opponents
- Opponents do **not** need a CaissaMinds account.
- Every normalized inbound message creates or updates a Redis-cached **guest/external opponent game session** (`ext_game:{platform}:{external_user_id}` or explicit `game_ref`), supporting commands:
  - `/daily` — daily puzzle prompt (no account required)
  - `/watch <lichess_or_chesscom_url>` — tracks an external public game & opponent handle
  - `/move <san>` — validates & logs a move in a casual correspondence session via `python-chess`
  - `/review <game_ref>` — queues post-game analysis job onto Wave 1's `job_queue` (works for non-app opponents too!)
  - `/status` — shows live tracked session state

## Fair-Play Live Companion Daemon (`backend/services/live_game_daemon.py`)
- Polls **official public game feeds** (CaissaMinds rooms via Redis, Lichess public game stream/API, Chess.com public API) on a configurable interval.
- **Strict Fair-Play Rule:** During active external rated games (`status == "active"`), the daemon **never** emits engine best-move hints or centipawn evaluations. It sends only move-sync notifications, clock alerts, and opponent status updates — and automatically queues full Stockfish/NN + AI coaching review **only after the game finishes** (`status == "finished"`).
- Runnable standalone as a background process via `python -m scripts.live_companion_daemon`.

## Voice (LiveKit SFU / WebRTC)
- `POST /comms/voice/token` issues a short-lived signed JWT room token (HS256 compatible with LiveKit AccessToken claims) scoped to the room ID, gated behind `VOICE_ENABLED=true`.
- `POST /comms/voice/signal` relays WebRTC `offer`/`answer`/`ice-candidate` payloads via Wave 1's Redis Pub/Sub (`room_events:{room_id}:voice`).

## Feature Flags (All Safe Defaults = Disabled)
- `TELEGRAM_BOT_ENABLED=false` (`TELEGRAM_WEBHOOK_SECRET`)
- `WHATSAPP_BOT_ENABLED=false` (`META_APP_SECRET`, `WHATSAPP_VERIFY_TOKEN`)
- `INSTAGRAM_BOT_ENABLED=false` (`META_APP_SECRET`, `INSTAGRAM_VERIFY_TOKEN`)
- `DISCORD_BOT_ENABLED=false` (`DISCORD_PUBLIC_KEY`)
- `VOICE_ENABLED=false` (`LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `LIVEKIT_URL`)
- `LIVE_DAEMON_ENABLED=false`

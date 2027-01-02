# Wave 4 Design Note — Client-Side Face/Eye Tracking & Adaptive Stream Manager

- **Branch:** `wave4/sensors-stream-manager` (from `origin/main` `2bb2138`)
- **Goal:** Ship browser-only `face_analysis/` (consent-gated, zero raw video leaves the device), `stream_manager/` (3-tier priority degradation), backend `GET /face-scores/correlation`, tests, and **`ci-wave4.yml`**.

## Key Modules

1. **`frontend/src/face_analysis/FaceAnalyser.ts`**
   - Explicit consent gate (**off by default**).
   - Pure client-side Eye Aspect Ratio (EAR) blink detector + stress (`0.0–1.0`) & focus (`0.0–1.0`) heuristic.
   - Clean `MediaStreamTrack.stop()` shutdown on disable/unload.
   - Batched JSON uploader to `POST /api/face-scores` (`blinkRate`, `stressScore`, `focusScore`, `timestamp`, optional `gameId`) — **zero raw frames or images ever transmitted**.
   - Lazy global/CDN bridge for optional `@mediapipe/tasks-vision` & `webgazer` so `npm ci` and bundle size stay lean. *(To bundle locally later, run `npm i @mediapipe/tasks-vision webgazer` with network access and update `package-lock.json`.)*

2. **`frontend/src/stream_manager/AdaptiveStreamManager.ts`**
   - **Priority 1:** Chess WebSocket (`never dropped`)
   - **Priority 2:** Face analysis FPS (`30 -> 15 -> 5 -> 0`)
   - **Priority 3:** WebRTC voice (`high -> low -> muted`)
   - Adjusts tier based on measured RTT (ms) and packet loss ratio with hysteresis.

3. **`backend/routers/face_scores.py` (`GET /face-scores/correlation`)**
   - Owner-only endpoint aggregating `FaceScoreRecord` stress buckets (`low < 0.35`, `moderate 0.35..0.65`, `high >= 0.65`) alongside the user's `OpeningBlunder` count and average eval drop.

4. **CI (`ci-wave4.yml`)**
   - Runs backend `test_face_scores.py` + `test_face_scores_correlation.py` and frontend `npm ci && npx tsc --noEmit && npm run build`.

/**
 * TECHNICAL: Production browser-side MediaPipe Face Landmarker live eye-gaze,
 * blink-rate, focus, and stress tracker.
 *
 * Uses @mediapipe/tasks-vision (478 landmarks including iris centers 468/473 +
 * eyeBlinkLeft/eyeBlinkRight blendshapes). Runs 100% locally in the browser:
 * zero raw video or image frames ever leave the client. Only aggregated numeric
 * metrics are posted to POST /api/face-scores.
 *
 * Includes a 5-point calibration flow, rolling blink hysteresis detector,
 * clean MediaStreamTrack.stop() shutdown, and AdaptiveStreamManager throttling.
 */

import { FaceAnalyser } from '../face_analysis/FaceAnalyser';
import type { GazePoint } from './EyeTrackingController';
import type { FaceScoreData } from '../types/sensor.types';

export interface LiveTrackerSnapshot {
  gazeHistory: GazePoint[];
  latestMetrics: FaceScoreData | null;
  peakSquare: string | null;
  peakDwellMs: number;
  fixationCount: number;
  faceDetected: boolean;
  calibrated: boolean;
  status: string;
}

export interface CalibrationPoint {
  rawX: number;
  rawY: number;
  screenX: number;
  screenY: number;
}

type SnapshotCallback = (snap: LiveTrackerSnapshot) => void;

const MAX_HISTORY_POINTS = 1500;
const BLINK_HIGH_THRESHOLD = 0.5;
const BLINK_LOW_THRESHOLD = 0.25;

// MediaPipe Face Landmarker model & WASM assets (official Google storage + CDN).
// Keep the WASM version equal to @mediapipe/tasks-vision in package-lock.json.
const WASM_CDN = 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@1.5.0/wasm';
const MODEL_URL =
  'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task';

export class LiveGazeTracker {
  private boardContainer: HTMLElement;
  private analyser: FaceAnalyser;
  private onUpdate: SnapshotCallback;

  private videoEl: HTMLVideoElement | null = null;
  private stream: MediaStream | null = null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private landmarker: any = null;
  private rafId: number | null = null;
  private uploadTimer: number | null = null;
  private running = false;
  private lastProcessMs = 0;
  private minFrameIntervalMs = 66; // ~15 fps default

  private gazeHistory: GazePoint[] = [];
  private onBoardFlags: boolean[] = [];
  private latestMetrics: FaceScoreData | null = null;
  private lastRawIris: { x: number; y: number } | null = null;
  private calibration: CalibrationPoint[] = [];
  private calibrated = false;
  private inBlink = false;
  private faceDetected = false;
  private status = 'Idle — grant camera consent to start';

  // Simple affine calibration bounds (updated by 5-point calibration)
  private calMinX = 0.35;
  private calMaxX = 0.65;
  private calMinY = 0.35;
  private calMaxY = 0.65;

  // Exponential smoothing state for stable gaze cursor
  private smoothX: number | null = null;
  private smoothY: number | null = null;

  constructor(boardContainer: HTMLElement, onUpdate: SnapshotCallback, gameId?: string) {
    this.boardContainer = boardContainer;
    this.onUpdate = onUpdate;
    this.analyser = new FaceAnalyser({ gameId, uploadIntervalMs: 8000 });
  }

  public setConsent(granted: boolean): void {
    this.analyser.setConsent({ faceAnalysisConsented: granted, eyeTrackingConsented: granted });
    if (!granted && this.running) {
      this.stop();
    } else if (granted && !this.running) {
      this.status = 'Consent granted — ready to start live tracking';
      this.emit();
    } else if (!granted && !this.running) {
      this.status = 'Idle — grant camera consent to start';
      this.emit();
    }
  }

  public isRunning(): boolean {
    return this.running;
  }

  public getGazeHistory(): GazePoint[] {
    return this.gazeHistory;
  }

  public setTargetFps(fps: number): void {
    this.analyser.setTargetFps(fps);
    if (fps <= 0) {
      this.minFrameIntervalMs = Number.POSITIVE_INFINITY;
    } else {
      this.minFrameIntervalMs = Math.max(33, Math.round(1000 / fps));
    }
  }

  public getCalibrationCount(): number {
    return this.calibration.length;
  }

  public resetCalibration(): void {
    this.calibration = [];
    this.calibrated = false;
    this.calMinX = 0.35;
    this.calMaxX = 0.65;
    this.calMinY = 0.35;
    this.calMaxY = 0.65;
    this.emit();
  }

  /**
   * Captures the user's current iris ratio while they look at a known screen point.
   * Once 5 points (center + 4 corners) are recorded, fits viewport mapping bounds.
   */
  public recordCalibrationSample(screenX: number, screenY: number): boolean {
    if (!this.lastRawIris) {
      return false;
    }
    this.calibration.push({
      rawX: this.lastRawIris.x,
      rawY: this.lastRawIris.y,
      screenX,
      screenY,
    });
    if (this.calibration.length >= 2) {
      const xs = this.calibration.map((c) => c.rawX);
      const ys = this.calibration.map((c) => c.rawY);
      const minX = Math.min(...xs);
      const maxX = Math.max(...xs);
      const minY = Math.min(...ys);
      const maxY = Math.max(...ys);
      if (maxX - minX > 0.02) {
        this.calMinX = minX;
        this.calMaxX = maxX;
      }
      if (maxY - minY > 0.02) {
        this.calMinY = minY;
        this.calMaxY = maxY;
      }
      if (this.calibration.length >= 5) {
        this.calibrated = true;
        this.status = 'Calibrated — live tracking active';
      }
    }
    this.emit();
    return true;
  }

  public clearData(): void {
    this.gazeHistory = [];
    this.onBoardFlags = [];
    this.latestMetrics = null;
    this.smoothX = null;
    this.smoothY = null;
    this.emit();
  }

  public async start(): Promise<boolean> {
    if (this.running) return true;
    const consent = this.analyser.getConsent();
    if (!consent.faceAnalysisConsented) {
      this.status = 'Please enable camera consent first';
      this.emit();
      return false;
    }
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      this.status = 'Camera API unavailable in this browser';
      this.emit();
      return false;
    }

    this.status = 'Requesting camera permission...';
    this.emit();

    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
    } catch (err) {
      this.status = err instanceof Error ? `Camera denied: ${err.message}` : 'Camera permission denied';
      this.emit();
      return false;
    }

    this.videoEl = document.createElement('video');
    this.videoEl.srcObject = this.stream;
    this.videoEl.playsInline = true;
    this.videoEl.muted = true;
    await this.videoEl.play();

    this.status = 'Loading MediaPipe Face Landmarker...';
    this.emit();

    try {
      const vision = await import('@mediapipe/tasks-vision');
      const fileset = await vision.FilesetResolver.forVisionTasks(WASM_CDN);
      try {
        this.landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
          baseOptions: { modelAssetPath: MODEL_URL, delegate: 'GPU' },
          outputFaceBlendshapes: true,
          runningMode: 'VIDEO',
          numFaces: 1,
        });
      } catch {
        // Automatic CPU fallback when WebGL GPU delegate isn't available
        this.landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
          baseOptions: { modelAssetPath: MODEL_URL, delegate: 'CPU' },
          outputFaceBlendshapes: true,
          runningMode: 'VIDEO',
          numFaces: 1,
        });
      }
    } catch (err) {
      this.stop();
      this.status =
        err instanceof Error
          ? `Failed to load MediaPipe model: ${err.message}`
          : 'Failed to load MediaPipe Face Landmarker';
      this.emit();
      return false;
    }

    this.running = true;
    this.lastProcessMs = 0;
    this.status = this.calibrated ? 'Calibrated — live tracking active' : 'Live — click Calibrate (5 pts) for accuracy';
    this.emit();

    // Flush aggregated metrics to backend every 8 seconds (zero video leaves client!)
    this.uploadTimer = window.setInterval(() => {
      void this.analyser.flushLatestSample();
    }, 8000);

    const loop = (nowMs: number): void => {
      if (!this.running) return;
      if (nowMs - this.lastProcessMs >= this.minFrameIntervalMs && this.videoEl && this.landmarker) {
        this.lastProcessMs = nowMs;
        this.processFrame(nowMs);
      }
      this.rafId = window.requestAnimationFrame(loop);
    };
    this.rafId = window.requestAnimationFrame(loop);
    return true;
  }

  public stop(): void {
    const wasRunning = this.running;
    this.running = false;
    if (this.rafId !== null) {
      window.cancelAnimationFrame(this.rafId);
      this.rafId = null;
    }
    if (this.uploadTimer !== null) {
      window.clearInterval(this.uploadTimer);
      this.uploadTimer = null;
    }
    if (wasRunning && this.latestMetrics) {
      void this.analyser.flushLatestSample();
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }
    if (this.videoEl) {
      this.videoEl.srcObject = null;
      this.videoEl = null;
    }
    if (this.landmarker && typeof this.landmarker.close === 'function') {
      this.landmarker.close();
      this.landmarker = null;
    }
    this.faceDetected = false;
    if (!this.status.startsWith('Camera') && !this.status.startsWith('Failed')) {
      this.status = this.gazeHistory.length > 0 ? 'Stopped — showing recorded session data' : 'Stopped';
    }
    this.emit();
  }

  private processFrame(nowMs: number): void {
    if (!this.videoEl || this.videoEl.readyState < 2) return;
    const result = this.landmarker.detectForVideo(this.videoEl, nowMs);
    const landmarks = result?.faceLandmarks?.[0];
    if (!landmarks || landmarks.length < 474) {
      this.faceDetected = false;
      this.emit();
      return;
    }

    this.faceDetected = true;

    // 1. Real blink detection from MediaPipe blendshapes (hysteresis prevents double-counting)
    const categories: Array<{ categoryName: string; score: number }> =
      result?.faceBlendshapes?.[0]?.categories || [];
    const leftBlink = categories.find((c) => c.categoryName === 'eyeBlinkLeft')?.score ?? 0;
    const rightBlink = categories.find((c) => c.categoryName === 'eyeBlinkRight')?.score ?? 0;
    const blinkScore = (leftBlink + rightBlink) / 2;
    let effectiveEar = 0.3;
    if (!this.inBlink && blinkScore > BLINK_HIGH_THRESHOLD) {
      this.inBlink = true;
      effectiveEar = 0.12; // records real blink event
    } else if (this.inBlink && blinkScore < BLINK_LOW_THRESHOLD) {
      this.inBlink = false;
    }

    // 2. Real iris-ratio gaze estimate (landmarks 468 = left iris, 473 = right iris)
    const leftRatioX =
      (landmarks[468].x - landmarks[33].x) / Math.max(1e-4, landmarks[133].x - landmarks[33].x);
    const rightRatioX =
      (landmarks[473].x - landmarks[362].x) / Math.max(1e-4, landmarks[263].x - landmarks[362].x);
    const leftRatioY =
      (landmarks[468].y - landmarks[159].y) / Math.max(1e-4, landmarks[145].y - landmarks[159].y);
    const rightRatioY =
      (landmarks[473].y - landmarks[386].y) / Math.max(1e-4, landmarks[374].y - landmarks[386].y);

    // Mirror X because front-facing webcams are horizontally flipped
    const rawX = 1 - Math.max(0, Math.min(1, (leftRatioX + rightRatioX) / 2));
    const rawY = Math.max(0, Math.min(1, (leftRatioY + rightRatioY) / 2));
    this.lastRawIris = { x: rawX, y: rawY };

    const normX = Math.max(0, Math.min(1, (rawX - this.calMinX) / Math.max(0.05, this.calMaxX - this.calMinX)));
    const normY = Math.max(0, Math.min(1, (rawY - this.calMinY) / Math.max(0.05, this.calMaxY - this.calMinY)));

    const rect = this.boardContainer.getBoundingClientRect();
    const targetX = rect.left + normX * rect.width;
    const targetY = rect.top + normY * rect.height;

    // Smooth cursor slightly (EMA alpha = 0.35)
    if (this.smoothX === null || this.smoothY === null) {
      this.smoothX = targetX;
      this.smoothY = targetY;
    } else {
      this.smoothX = 0.65 * this.smoothX + 0.35 * targetX;
      this.smoothY = 0.65 * this.smoothY + 0.35 * targetY;
    }

    const pt: GazePoint = { x: this.smoothX, y: this.smoothY, timestamp: Date.now() };
    this.gazeHistory.push(pt);
    if (this.gazeHistory.length > MAX_HISTORY_POINTS) {
      this.gazeHistory.shift();
    }

    const onBoard =
      pt.x >= rect.left && pt.x <= rect.right && pt.y >= rect.top && pt.y <= rect.bottom;
    this.onBoardFlags.push(onBoard);
    if (this.onBoardFlags.length > 200) {
      this.onBoardFlags.shift();
    }
    const onBoardRatio =
      this.onBoardFlags.reduce((acc, flag) => acc + (flag ? 1 : 0), 0) / Math.max(1, this.onBoardFlags.length);

    // 3. Update rolling privacy-safe metrics
    this.latestMetrics = this.analyser.recordLocalObservation(effectiveEar, onBoardRatio, pt.timestamp);
    this.emit();
  }

  public getSnapshot(): LiveTrackerSnapshot {
    const { peakSquare, peakDwellMs } = this.computePeakSquare();
    return {
      gazeHistory: this.gazeHistory,
      latestMetrics: this.latestMetrics,
      peakSquare,
      peakDwellMs,
      fixationCount: this.gazeHistory.length,
      faceDetected: this.faceDetected,
      calibrated: this.calibrated,
      status: this.status,
    };
  }

  private computePeakSquare(): { peakSquare: string | null; peakDwellMs: number } {
    if (this.gazeHistory.length === 0) {
      return { peakSquare: null, peakDwellMs: 0 };
    }
    const rect = this.boardContainer.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return { peakSquare: null, peakDwellMs: 0 };
    }
    const cellW = rect.width / 8;
    const cellH = rect.height / 8;
    const counts = Array.from({ length: 8 }, () => Array<number>(8).fill(0));
    let bestCount = 0;
    let bestR = -1;
    let bestC = -1;
    for (const pt of this.gazeHistory) {
      const rx = pt.x - rect.left;
      const ry = pt.y - rect.top;
      if (rx >= 0 && rx < rect.width && ry >= 0 && ry < rect.height) {
        const c = Math.floor(rx / cellW);
        const r = Math.floor(ry / cellH);
        counts[r][c] += 1;
        if (counts[r][c] > bestCount) {
          bestCount = counts[r][c];
          bestR = r;
          bestC = c;
        }
      }
    }
    if (bestR < 0 || bestC < 0) {
      return { peakSquare: null, peakDwellMs: 0 };
    }
    const files = 'abcdefgh';
    const sq = `${files[bestC]}${8 - bestR}`;
    return { peakSquare: sq, peakDwellMs: Math.round(bestCount * Math.max(33, this.minFrameIntervalMs)) };
  }

  private emit(): void {
    this.onUpdate(this.getSnapshot());
  }
}

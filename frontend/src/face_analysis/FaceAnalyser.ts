/**
 * TECHNICAL: 100% browser-side privacy-safe face & blink metric analyser.
 * Computes Eye Aspect Ratio (EAR) blink rate, stress proxy, and focus proxy
 * locally in the browser. Zero raw video or image frames ever leave the client.
 * Consent is OFF by default and MediaStream tracks are always stopped on disable.
 *
 * Wave: 4 | Client-side sensors
 */

import { safeFetch } from '../api/client';
import type { FaceScoreData, SensorConsent } from '../types/sensor.types';

export interface EyeLandmarkPoint {
  x: number;
  y: number;
}

export interface FaceAnalyserConfig {
  gameId?: string;
  uploadIntervalMs?: number;
  targetFps?: number;
}

function dist(a: EyeLandmarkPoint, b: EyeLandmarkPoint): number {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

/**
 * Computes Eye Aspect Ratio (EAR) from 6 ordered eye landmarks:
 * [outer, upper1, upper2, inner, lower2, lower1].
 */
export function computeEyeAspectRatio(points: EyeLandmarkPoint[]): number {
  if (points.length < 6) return 0.3;
  const vertical = dist(points[1], points[5]) + dist(points[2], points[4]);
  const horizontal = dist(points[0], points[3]);
  if (horizontal <= 1e-6) return 0.3;
  return vertical / (2 * horizontal);
}

/** Clamps a numeric reading into [0, 1]. */
function clamp01(value: number): number {
  return Math.max(0, Math.min(1, value));
}

export class FaceAnalyser {
  private consent: SensorConsent = {
    faceAnalysisConsented: false,
    eyeTrackingConsented: false,
    timestamp: new Date(0).toISOString(),
  };
  private stream: MediaStream | null = null;
  private active = false;
  private blinkTimestamps: number[] = [];
  private latestSample: FaceScoreData | null = null;
  private uploadTimer: number | null = null;
  private targetFps = 15;
  private config: FaceAnalyserConfig;

  constructor(config: FaceAnalyserConfig = {}) {
    this.config = config;
    if (typeof config.targetFps === 'number') {
      this.targetFps = config.targetFps;
    }
  }

  public setConsent(consent: Partial<Pick<SensorConsent, 'faceAnalysisConsented' | 'eyeTrackingConsented'>>): void {
    this.consent = {
      faceAnalysisConsented: Boolean(consent.faceAnalysisConsented),
      eyeTrackingConsented: Boolean(consent.eyeTrackingConsented),
      timestamp: new Date().toISOString(),
    };
    if (!this.consent.faceAnalysisConsented && this.active) {
      this.stop();
    }
  }

  public getConsent(): SensorConsent {
    return { ...this.consent };
  }

  public setTargetFps(fps: number): void {
    this.targetFps = Math.max(0, Math.min(30, Math.round(fps)));
    if (this.targetFps === 0 && this.active) {
      this.stop();
    }
  }

  public getTargetFps(): number {
    return this.targetFps;
  }

  /** Requests webcam stream only after explicit consent is granted. */
  public async start(): Promise<boolean> {
    if (!this.consent.faceAnalysisConsented || this.targetFps === 0) {
      return false;
    }
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      return false;
    }
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 320 }, height: { ideal: 240 } },
        audio: false,
      });
      this.active = true;
      this.blinkTimestamps = [];
      const interval = Math.max(5000, this.config.uploadIntervalMs ?? 8000);
      this.uploadTimer = window.setInterval(() => {
        void this.flushLatestSample();
      }, interval);
      return true;
    } catch {
      this.stop();
      return false;
    }
  }

  /** Stops all camera tracks and background timers cleanly. */
  public stop(): void {
    this.active = false;
    if (this.uploadTimer !== null) {
      window.clearInterval(this.uploadTimer);
      this.uploadTimer = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        track.stop();
      }
      this.stream = null;
    }
  }

  /**
   * Feeds a local EAR measurement & gaze-on-board ratio [0, 1] into the rolling
   * privacy-safe metric estimator (runs 100% locally in browser memory).
   */
  public recordLocalObservation(ear: number, onBoardRatio: number, nowMs: number = Date.now()): FaceScoreData {
    if (ear < 0.21) {
      this.blinkTimestamps.push(nowMs);
    }
    const cutoff = nowMs - 60_000;
    this.blinkTimestamps = this.blinkTimestamps.filter((t) => t >= cutoff);
    const blinkRate = Math.min(200, this.blinkTimestamps.length);

    // Heuristic: baseline calm blink rate ~14-18/min; elevated blinks + off-board gaze raise stress.
    const blinkStress = clamp01((blinkRate - 16) / 24);
    const focusScore = clamp01(onBoardRatio);
    const stressScore = clamp01(0.65 * blinkStress + 0.35 * (1 - focusScore));

    this.latestSample = {
      blinkRate,
      stressScore: Number(stressScore.toFixed(4)),
      focusScore: Number(focusScore.toFixed(4)),
      timestamp: nowMs,
    };
    return this.latestSample;
  }

  /** Uploads ONLY aggregated numeric metrics (never video/images). */
  public async flushLatestSample(): Promise<boolean> {
    if (!this.latestSample || !this.consent.faceAnalysisConsented) {
      return false;
    }
    const payload = {
      gameId: this.config.gameId,
      blinkRate: this.latestSample.blinkRate,
      stressScore: this.latestSample.stressScore,
      focusScore: this.latestSample.focusScore,
      timestamp: this.latestSample.timestamp,
    };
    const res = await safeFetch<{ status: string }>('/api/face-scores', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    return !('error' in res && res.error);
  }
}

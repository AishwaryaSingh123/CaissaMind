/**
 * TECHNICAL: 3-tier adaptive stream degradation controller.
 * Priority 1: Chess WebSocket (NEVER dropped)
 * Priority 2: Face analysis frame rate (30 -> 15 -> 5 -> 0 fps)
 * Priority 3: WebRTC voice quality ('high' -> 'low' -> 'muted')
 *
 * Wave: 4 | Network-aware QoS stream manager
 */

export type VoiceQuality = 'high' | 'low' | 'muted';

export interface NetworkMetrics {
  rttMs: number;
  packetLossRatio: number; // 0.0 - 1.0
}

export interface StreamAllocation {
  chessWebSocketActive: true;
  faceAnalysisFps: 30 | 15 | 5 | 0;
  voiceQuality: VoiceQuality;
  tier: 'optimal' | 'balanced' | 'conserved' | 'critical';
}

export type StreamAllocationListener = (allocation: StreamAllocation) => void;

export class AdaptiveStreamManager {
  private current: StreamAllocation = {
    chessWebSocketActive: true,
    faceAnalysisFps: 30,
    voiceQuality: 'high',
    tier: 'optimal',
  };
  private listeners: StreamAllocationListener[] = [];
  private stableGoodSamples = 0;

  public getAllocation(): StreamAllocation {
    return { ...this.current };
  }

  public onChange(listener: StreamAllocationListener): () => void {
    this.listeners.push(listener);
    return () => {
      this.listeners = this.listeners.filter((fn) => fn !== listener);
    };
  }

  /** Evaluates network health and updates stream budgets with gentle recovery hysteresis. */
  public updateMetrics(metrics: NetworkMetrics): StreamAllocation {
    const { rttMs, packetLossRatio } = metrics;
    let desired: StreamAllocation;

    if (rttMs >= 450 || packetLossRatio >= 0.08) {
      desired = { chessWebSocketActive: true, faceAnalysisFps: 0, voiceQuality: 'muted', tier: 'critical' };
      this.stableGoodSamples = 0;
    } else if (rttMs >= 250 || packetLossRatio >= 0.04) {
      desired = { chessWebSocketActive: true, faceAnalysisFps: 5, voiceQuality: 'low', tier: 'conserved' };
      this.stableGoodSamples = 0;
    } else if (rttMs >= 120 || packetLossRatio >= 0.015) {
      desired = { chessWebSocketActive: true, faceAnalysisFps: 15, voiceQuality: 'high', tier: 'balanced' };
      this.stableGoodSamples = 0;
    } else {
      desired = { chessWebSocketActive: true, faceAnalysisFps: 30, voiceQuality: 'high', tier: 'optimal' };
    }

    const tierRank: Record<StreamAllocation['tier'], number> = {
      optimal: 0,
      balanced: 1,
      conserved: 2,
      critical: 3,
    };

    // Degrade immediately for responsiveness; require 3 consecutive good samples to upgrade back.
    if (tierRank[desired.tier] > tierRank[this.current.tier]) {
      this.apply(desired);
    } else if (tierRank[desired.tier] < tierRank[this.current.tier]) {
      this.stableGoodSamples += 1;
      if (this.stableGoodSamples >= 3) {
        this.stableGoodSamples = 0;
        this.apply(desired);
      }
    }
    return this.getAllocation();
  }

  private apply(next: StreamAllocation): void {
    if (next.tier === this.current.tier) return;
    this.current = next;
    for (const listener of this.listeners) {
      listener({ ...next });
    }
  }
}

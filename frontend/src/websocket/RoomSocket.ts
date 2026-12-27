import { getBaseUrl, getToken } from '../api/client';
import { ReconnectManager } from './ReconnectManager';

export interface RoomGameEvent {
  type: 'state' | 'move' | 'clock' | 'error';
  roomId?: string;
  code?: string;
  hostColor?: 'white' | 'black';
  hostId?: string;
  guestId?: string | null;
  whiteId?: string | null;
  blackId?: string | null;
  playersConnected?: boolean;
  drawOfferBy?: string | null;
  drawOfferByName?: string | null;
  status?: 'waiting' | 'active' | 'finished';
  fen?: string;
  moves?: string[];
  turn?: 'w' | 'b';
  color?: 'white' | 'black' | 'spectator' | null;
  whiteName?: string;
  blackName?: string;
  whiteTimeMs?: number;
  blackTimeMs?: number;
  result?: string | null;
  message?: string;
}

export class RoomSocket {
  private socket: WebSocket | null = null;
  private roomId: string;
  private readonly reconnectManager = new ReconnectManager();
  private readonly onMessageCallback: (state: RoomGameEvent) => void;
  private readonly onStatusChangeCallback: (status: 'connected' | 'disconnected' | 'connecting') => void;
  private intentionalClose = false;

  constructor(
    roomId: string,
    onMessage: (state: RoomGameEvent) => void,
    onStatusChange: (status: 'connected' | 'disconnected' | 'connecting') => void,
  ) {
    this.roomId = roomId;
    this.onMessageCallback = onMessage;
    this.onStatusChangeCallback = onStatusChange;
  }

  public connect(roomId = this.roomId): void {
    this.roomId = roomId;
    this.intentionalClose = false;
    void this.openSocket();
  }

  private async openSocket(): Promise<void> {
    this.onStatusChangeCallback('connecting');
    const token = getToken();
    if (!token) {
      this.onStatusChangeCallback('disconnected');
      return;
    }

    const api = new URL(getBaseUrl());
    const protocol = api.protocol === 'https:' ? 'wss:' : 'ws:';
    const url = `${protocol}//${api.host}/api/rooms/ws/${encodeURIComponent(this.roomId)}?token=${encodeURIComponent(token)}`;
    try {
      const socket = new WebSocket(url);
      this.socket = socket;
      socket.onopen = () => {
        this.reconnectManager.reset();
        this.onStatusChangeCallback('connected');
      };
      socket.onmessage = event => {
        try {
          this.onMessageCallback(JSON.parse(event.data) as RoomGameEvent);
        } catch {
          // Ignore malformed server packets.
        }
      };
      socket.onclose = () => {
        this.socket = null;
        this.onStatusChangeCallback('disconnected');
        if (!this.intentionalClose) this.reconnectManager.scheduleReconnect(() => this.connect(this.roomId));
      };
      socket.onerror = () => socket.close();
    } catch {
      this.onStatusChangeCallback('disconnected');
      if (!this.intentionalClose) this.reconnectManager.scheduleReconnect(() => this.connect(this.roomId));
    }
  }

  public sendMove(from: string, to: string, promotion = ''): boolean {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return false;
    this.socket.send(JSON.stringify({ type: 'move', from, to, promotion }));
    return true;
  }

  public sendAction(action: 'draw_offer' | 'draw_accept' | 'draw_decline' | 'resign'): boolean {
    if (!this.socket || this.socket.readyState !== WebSocket.OPEN) return false;
    this.socket.send(JSON.stringify({ type: action }));
    return true;
  }

  public disconnect(): void {
    this.intentionalClose = true;
    this.reconnectManager.cancelScheduled();
    if (this.socket) {
      this.socket.onclose = null;
      this.socket.close();
      this.socket = null;
    }
    this.onStatusChangeCallback('disconnected');
  }

  public switchRoom(roomId: string): void {
    if (roomId === this.roomId) return;
    this.disconnect();
    this.roomId = roomId;
    this.connect(roomId);
  }
}

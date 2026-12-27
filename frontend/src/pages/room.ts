import { createRoom, getRoomByCode, joinRoom } from '../api/rooms.api';
import { getToken, safeFetch } from '../api/client';
import { ChessBoard } from '../board/ChessBoard';
import type { Room } from '../types/room.types';
import { RoomSocket, type RoomGameEvent } from '../websocket/RoomSocket';

interface CurrentUser { id: number | string; username: string; }

export class RoomController {
  private currentRoom: Room | null = null;
  private currentUser: CurrentUser | null = null;
  private roomRole: 'white' | 'black' | 'spectator' | null = null;
  private activeRoomId: string | null = null;
  private board: ChessBoard | null = null;
  private roomSocket: RoomSocket | null = null;
  private pollInterval: number | null = null;
  private pollInFlight = false;
  private authoritativeFen = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

  constructor() {
    this.bindTabs();
    this.bindCreateRoom();
    this.bindJoinRoom();
    this.bindMatchActions();
    window.addEventListener('beforeunload', () => this.roomSocket?.disconnect());
  }

  private bindTabs(): void {
    const createTab = document.getElementById('create-room-tab-btn');
    const joinTab = document.getElementById('join-room-tab-btn');
    const createPanel = document.getElementById('create-room-panel');
    const joinPanel = document.getElementById('join-room-panel');
    if (!createTab || !joinTab || !createPanel || !joinPanel) return;

    createTab.addEventListener('click', () => {
      createPanel.classList.remove('hidden');
      joinPanel.classList.add('hidden');
      createTab.className = 'px-6 py-3 text-sm font-semibold border-b-2 border-accent-gold text-accent-gold mr-4';
      joinTab.className = 'px-6 py-3 text-sm font-semibold border-b-2 border-transparent text-text-secondary hover:text-text-primary transition-all';
    });
    joinTab.addEventListener('click', () => {
      createPanel.classList.add('hidden');
      joinPanel.classList.remove('hidden');
      joinTab.className = 'px-6 py-3 text-sm font-semibold border-b-2 border-accent-gold text-accent-gold';
      createTab.className = 'px-6 py-3 text-sm font-semibold border-b-2 border-transparent text-text-secondary hover:text-text-primary mr-4 transition-all';
    });
  }

  private async loadCurrentUser(): Promise<CurrentUser> {
    if (!getToken()) {
      throw new Error('Sign in with your own account first. The host and challenger must use different accounts.');
    }
    const response = await safeFetch<CurrentUser>('/auth/me');
    if ('error' in response && response.error) throw new Error(response.message || 'Sign in to play in a room.');
    this.currentUser = response as CurrentUser;
    return this.currentUser;
  }

  private bindCreateRoom(): void {
    const createButton = document.getElementById('create-room-btn') as HTMLButtonElement | null;
    const timeControl = document.getElementById('room-time-control') as HTMLSelectElement | null;
    const variant = document.getElementById('room-variant') as HTMLSelectElement | null;
    const colorPreference = document.getElementById('room-color-preference') as HTMLSelectElement | null;
    const colorPreview = document.getElementById('room-color-preview');
    const codeLabel = document.getElementById('generated-room-code');
    const copyButton = document.getElementById('copy-room-code-btn') as HTMLButtonElement | null;
    const launchButton = document.getElementById('launch-match-btn') as HTMLButtonElement | null;

    colorPreference?.addEventListener('change', () => {
      const hostColor = colorPreference.value === 'black' ? 'black' : 'white';
      const challengerColor = hostColor === 'white' ? 'black' : 'white';
      if (colorPreview) {
        colorPreview.textContent = `Host will play ${hostColor}. The challenger will play ${challengerColor}. Joining accepts this color assignment.`;
      }
      if (!this.currentRoom) {
        const badge = document.getElementById('lobby-status-badge');
        const hostSeat = document.getElementById('lobby-host-seat');
        const challengerSeat = document.querySelector('#lobby-guest-slot .text-xs');
        if (badge) badge.textContent = `Host chose ${hostColor}`;
        if (hostSeat) hostSeat.textContent = `${hostColor[0].toUpperCase() + hostColor.slice(1)} Player - Host`;
        if (challengerSeat) challengerSeat.textContent = `Waiting for challenger - ${challengerColor[0].toUpperCase() + challengerColor.slice(1)} seat`;
      }
    });

    createButton?.addEventListener('click', async () => {
      createButton.disabled = true;
      createButton.textContent = 'Creating room…';
      try {
        const user = await this.loadCurrentUser();
        const room = await createRoom({
          timeControl: timeControl?.value || '5+0',
          variant: variant?.value || 'standard',
          colorPreference: colorPreference?.value === 'black' ? 'black' : 'white',
          isPrivate: false,
        });
        this.currentRoom = room;
        this.roomRole = room.hostColor || 'white';
        if (this.activeRoomId && this.activeRoomId !== room.roomId) this.roomSocket?.disconnect();
        this.activeRoomId = room.roomId;
        if (codeLabel) {
          codeLabel.textContent = room.code;
          codeLabel.classList.remove('text-text-muted');
          codeLabel.classList.add('text-accent-gold', 'font-bold');
        }
        copyButton?.classList.remove('hidden');
        launchButton?.classList.remove('hidden');
        this.updateLobby(room, String(room.hostId) === String(user.id));
        this.setRoomStatus('Room created. Share the code and wait for the challenger.');
        this.startPolling(room.code);
        void this.openMatchBoard();
      } catch (error) {
        this.showError(error);
      } finally {
        createButton.disabled = false;
        createButton.textContent = 'Create Room';
      }
    });

    if (copyButton && codeLabel) {
      copyButton.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(codeLabel.textContent?.trim() || '');
          copyButton.textContent = 'Copied!';
          window.setTimeout(() => { copyButton.textContent = 'Copy'; }, 1500);
        } catch {
          this.setRoomStatus(`Copy this room code: ${codeLabel.textContent || ''}`);
        }
      });
    }
    launchButton?.addEventListener('click', () => { void this.openMatchBoard(); });
  }

  private bindJoinRoom(): void {
    const joinButton = document.getElementById('join-room-btn') as HTMLButtonElement | null;
    const codeInput = document.getElementById('join-room-code-input') as HTMLInputElement | null;
    joinButton?.addEventListener('click', async () => {
      const code = codeInput?.value.trim().toUpperCase() || '';
      if (!code) {
        this.setRoomStatus('Enter the room code first.');
        return;
      }
      joinButton.disabled = true;
      joinButton.textContent = 'Joining…';
      try {
        const user = await this.loadCurrentUser();
        const role = document.querySelector<HTMLInputElement>('input[name="join-role"]:checked');
        const asSpectator = role?.value === 'spectator';
        const room = await joinRoom({ code, asSpectator });
        this.currentRoom = room;
        this.roomRole = asSpectator ? 'spectator'
          : String(room.whiteId) === String(user.id) ? 'white'
          : String(room.blackId) === String(user.id) ? 'black'
          : null;
        if (this.activeRoomId && this.activeRoomId !== room.roomId) this.roomSocket?.disconnect();
        this.activeRoomId = room.roomId;
        this.updateLobby(room, String(room.hostId) === String(user.id));
        this.setRoomStatus(asSpectator
          ? 'Joined as a spectator.'
          : `Joined as the challenger. You are ${this.roomRole || 'assigned a seat'}.`);
        await this.openMatchBoard();
      } catch (error) {
        this.showError(error);
      } finally {
        joinButton.disabled = false;
        joinButton.textContent = 'Join Room';
      }
    });
  }

  private bindMatchActions(): void {
    document.getElementById('room-draw-btn')?.addEventListener('click', () => this.sendRoomAction('draw_offer'));
    document.getElementById('room-accept-draw-btn')?.addEventListener('click', () => this.sendRoomAction('draw_accept'));
    document.getElementById('room-decline-draw-btn')?.addEventListener('click', () => this.sendRoomAction('draw_decline'));
    document.getElementById('room-resign-btn')?.addEventListener('click', () => {
      if (window.confirm('Resign this game? The other player will win.')) this.sendRoomAction('resign');
    });
  }

  private sendRoomAction(action: 'draw_offer' | 'draw_accept' | 'draw_decline' | 'resign'): void {
    if (!this.roomSocket?.sendAction(action)) {
      this.setRoomStatus('The live room is not connected yet. Reconnect before sending this action.');
      return;
    }
    if (action === 'draw_offer') this.setRoomStatus('Draw offer sent to the other player.');
    if (action === 'draw_accept') this.setRoomStatus('Draw accepted.');
    if (action === 'draw_decline') this.setRoomStatus('Draw offer declined.');
    if (action === 'resign') this.setRoomStatus('Resignation sent.');
  }

  private startPolling(code: string): void {
    if (this.pollInterval !== null) window.clearInterval(this.pollInterval);
    this.pollInterval = window.setInterval(async () => {
      if (this.pollInFlight) return;
      this.pollInFlight = true;
      try {
        const room = await getRoomByCode(code);
        const playersConnected = room.playersConnected ?? (
          this.currentRoom?.roomId === room.roomId ? this.currentRoom.playersConnected : false
        );
        this.currentRoom = { ...room, playersConnected };
        const isHost = String(room.hostId) === String(this.currentUser?.id);
        this.updateLobby(room, isHost);
        if (room.guestId) {
          const launch = document.getElementById('launch-match-btn');
          if (launch) launch.textContent = "Challenger joined - Enter match";
          this.setRoomStatus(`Challenger joined and is assigned ${room.hostColor === "white" ? "Black" : "White"}. Connecting both players...`);
          if (isHost && !this.roomSocket) void this.openMatchBoard();
        }
      } catch (error) {
        this.setRoomStatus(error instanceof Error ? error.message : 'Could not refresh room status.');
      } finally {
        this.pollInFlight = false;
      }
    }, 500);
  }

  private updateLobby(room: Room, isHost: boolean): void {
    const badge = document.getElementById('lobby-status-badge');
    const hostName = document.getElementById('lobby-host-name');
    const hostSeat = document.getElementById('lobby-host-seat');
    const guestSlot = document.getElementById('lobby-guest-slot');
    const startButton = document.getElementById('lobby-start-btn') as HTMLButtonElement | null;
    if (badge) {
      badge.textContent = room.status === 'finished'
        ? 'Finished'
        : room.guestId
          ? room.playersConnected ? 'Both players connected' : 'Challenger joined'
          : 'Waiting for challenger';
      badge.className = room.status === 'waiting' || (room.guestId && !room.playersConnected)
        ? 'px-2 py-0.5 text-xs rounded bg-warning/20 text-warning border border-warning/30 font-semibold'
        : 'px-2 py-0.5 text-xs rounded bg-success/20 text-success border border-success/30 font-semibold';
    }
    const hostColor = room.hostColor || 'white';
    const guestColor = hostColor === 'white' ? 'black' : 'white';
    const hostColorName = hostColor[0].toUpperCase() + hostColor.slice(1);
    const guestColorName = guestColor[0].toUpperCase() + guestColor.slice(1);
    const hostSeatName = hostColor === 'white' ? room.whiteName : room.blackName;
    if (hostName) hostName.textContent = isHost ? 'You (Host)' : `${hostSeatName || 'Host'} (Host)`;
    if (hostSeat) hostSeat.textContent = `${hostColorName} Player - Host`;
    if (guestSlot) {
      guestSlot.replaceChildren();
      const title = document.createElement('span');
      title.className = `text-xs font-semibold block ${room.guestId ? 'text-text-primary' : 'text-text-muted'}`;
      const guestSeatName = guestColor === 'white' ? room.whiteName : room.blackName;
      const isCurrentChallenger = String(room.guestId || "") === String(this.currentUser?.id || "");
      title.textContent = room.guestId
        ? isCurrentChallenger
          ? `You are ${guestColorName} - Challenger`
          : `${guestSeatName || "Challenger"} (${guestColorName} - Challenger)`
        : `Waiting for challenger - ${guestColorName} seat - Share code ${room.code}`;
      guestSlot.appendChild(title);
      guestSlot.className = room.guestId
        ? 'flex items-center justify-between p-3 bg-bg-secondary rounded-lg border border-border-color'
        : 'flex items-center justify-between p-3 bg-bg-secondary/40 rounded-lg border border-dashed border-border-color';
    }
    if (startButton) {
      startButton.disabled = !room.guestId;
      startButton.textContent = room.guestId ? 'Start / enter match' : 'Waiting for challenger';
      startButton.onclick = () => { void this.openMatchBoard(); };
    }
  }

  private async openMatchBoard(): Promise<void> {
    const room = this.currentRoom;
    if (!room) return;
    const isHost = String(room.hostId) === String(this.currentUser?.id || '');
    if ((!room.guestId || room.status !== 'active') && !isHost && this.roomRole !== 'spectator') {
      this.setRoomStatus('The match starts after a challenger joins the room.');
      return;
    }
    if (this.roomSocket && this.activeRoomId === room.roomId) return;
    if (this.roomSocket && this.activeRoomId !== room.roomId) this.roomSocket.disconnect();

    try {
      this.currentUser = this.currentUser || await this.loadCurrentUser();
    } catch (error) {
      this.showError(error);
      return;
    }
    if (this.pollInterval !== null) {
      window.clearInterval(this.pollInterval);
      this.pollInterval = null;
    }

    const arena = document.getElementById('room-match-arena');
    const boardContainer = document.getElementById('room-board');
    if (!arena || !boardContainer) return;
    arena.classList.remove('hidden');
    arena.scrollIntoView({ behavior: 'smooth' });
    this.authoritativeFen = room.currentFen || this.authoritativeFen;
    boardContainer.replaceChildren();
    this.board = new ChessBoard(boardContainer, {
      fen: this.authoritativeFen,
      movableColor: 'none',
      onMove: (from, to, _state, san) => {
        this.board?.setMovableColor('none');
        const promotion = san.match(/=([QRBN])/i)?.[1].toLowerCase() || '';
        const sent = this.roomSocket?.sendMove(from, to, promotion);
        if (!sent) {
          this.board?.setPosition(this.authoritativeFen);
          this.setRoomStatus('Waiting for the room connection; your move was not sent.');
        }
      },
    });
    this.renderClocks(room.whiteTimeMs || 0, room.blackTimeMs || 0);
    this.roomSocket = new RoomSocket(
      room.roomId,
      event => this.applyGameEvent(event),
      status => {
        const seat = this.roomRole ? `${this.roomRole[0].toUpperCase()}${this.roomRole.slice(1)}` : 'spectator';
        this.setRoomStatus(status === "connected"
          ? `Connected to live room as ${seat}.`
          : status === "connecting"
            ? `Connecting to live room as ${seat}...`
            : "Room disconnected. Reconnecting...");
      },
    );
    this.roomSocket.connect();
  }

  private applyGameEvent(event: RoomGameEvent): void {
    if (this.currentRoom && event.roomId === this.currentRoom.roomId) {
      this.currentRoom = {
        ...this.currentRoom,
        status: event.status || this.currentRoom.status,
        hostColor: event.hostColor || this.currentRoom.hostColor,
        hostId: event.hostId || this.currentRoom.hostId,
        guestId: event.guestId === undefined ? this.currentRoom.guestId : event.guestId,
        whiteId: event.whiteId === undefined ? this.currentRoom.whiteId : event.whiteId,
        blackId: event.blackId === undefined ? this.currentRoom.blackId : event.blackId,
        whiteName: event.whiteName || this.currentRoom.whiteName,
        blackName: event.blackName || this.currentRoom.blackName,
        whiteTimeMs: event.whiteTimeMs ?? this.currentRoom.whiteTimeMs,
        blackTimeMs: event.blackTimeMs ?? this.currentRoom.blackTimeMs,
        playersConnected: event.playersConnected,
        currentFen: event.fen || this.currentRoom.currentFen,
        moves: event.moves || this.currentRoom.moves,
        turn: event.turn || this.currentRoom.turn,
        result: event.result ?? this.currentRoom.result,
        drawOfferBy: event.drawOfferBy === undefined ? this.currentRoom.drawOfferBy : event.drawOfferBy,
        drawOfferByName: event.drawOfferByName === undefined ? this.currentRoom.drawOfferByName : event.drawOfferByName,
      };
      this.updateLobby(this.currentRoom, String(event.hostId || this.currentRoom.hostId) === String(this.currentUser?.id));
      this.updateDrawControls();
      if (event.drawOfferBy && String(event.drawOfferBy) !== String(this.currentUser?.id)) {
        this.setRoomStatus(`Draw offer received from ${event.drawOfferByName || 'your opponent'}.`);
      }
      if (event.guestId) {
        const assignedColor = event.hostColor === 'black' ? 'white' : 'black';
        this.setRoomStatus(event.playersConnected
          ? `Challenger joined as ${assignedColor}. Both players are connected; the clock is running.`
          : `Challenger joined as ${assignedColor}. Waiting for both player connections.`);
      }
    }
    if (event.fen) {
      this.authoritativeFen = event.fen;
      this.board?.setPosition(event.fen);
    }
    if (event.color && this.board) {
      this.board.setOrientation(event.color === 'black' ? 'black' : 'white');
      this.board.setMovableColor(
        event.color === 'spectator' || event.status !== 'active' || event.playersConnected === false
          ? 'none'
          : event.color,
      );
    }
    if (typeof event.whiteTimeMs === 'number' && typeof event.blackTimeMs === 'number') {
      this.renderClocks(event.whiteTimeMs, event.blackTimeMs);
    }
    const white = document.getElementById('room-white-player');
    const black = document.getElementById('room-black-player');
    if (white) white.textContent = event.whiteName || 'White';
    if (black) black.textContent = event.blackName || 'Black';
    if (event.moves) this.renderMoves(event.moves);

    const matchStatus = document.getElementById('room-match-status');
    if (event.status === 'finished') {
      if (matchStatus) {
        matchStatus.textContent = event.result === '1/2-1/2' ? 'Draw agreed'
          : event.result === '1-0' ? 'White wins'
          : event.result === '0-1' ? 'Black wins'
          : 'Finished';
      }
      this.board?.setMovableColor('none');
    } else if (matchStatus && event.status === 'active') {
      matchStatus.textContent = event.playersConnected === false
        ? 'Challenger joined - waiting for both players'
        : event.turn === 'w' ? 'White to move' : 'Black to move';
    }
    if (event.type === 'error') {
      this.setRoomStatus(event.message || 'Move rejected by the room server.');
      if (event.color && event.color !== 'spectator') this.board?.setMovableColor(event.color);
    }
  }

  private renderMoves(moves: string[]): void {
    const list = document.getElementById('room-moves-list');
    if (!list) return;
    list.replaceChildren();
    if (!moves.length) {
      list.textContent = 'White to move.';
      return;
    }
    for (let index = 0; index < moves.length; index += 2) {
      const line = document.createElement('div');
      line.textContent = `${Math.floor(index / 2) + 1}. ${moves[index]}${moves[index + 1] ? `   ${moves[index + 1]}` : ''}`;
      list.appendChild(line);
    }
  }

  private updateDrawControls(): void {
    const room = this.currentRoom;
    const drawButton = document.getElementById('room-draw-btn') as HTMLButtonElement | null;
    const resignButton = document.getElementById('room-resign-btn') as HTMLButtonElement | null;
    const response = document.getElementById('room-draw-response');
    const offerLabel = document.getElementById('room-draw-offer-label');
    if (!room) return;
    const currentId = String(this.currentUser?.id || '');
    const offerBy = String(room.drawOfferBy || '');
    const isOpponentOffer = Boolean(offerBy && offerBy !== currentId);
    const isActivePlayer = (this.roomRole === 'white' || this.roomRole === 'black') && room.status === 'active';
    if (drawButton) {
      drawButton.disabled = !isActivePlayer || !room.playersConnected || offerBy === currentId;
      drawButton.textContent = offerBy === currentId ? 'Draw offered' : 'Offer draw';
    }
    if (resignButton) resignButton.disabled = !isActivePlayer || !room.playersConnected;
    response?.classList.toggle('hidden', !isOpponentOffer || room.status !== 'active');
    if (offerLabel && isOpponentOffer) offerLabel.textContent = `Draw offer from ${room.drawOfferByName || 'your opponent'}.`;
  }

  private renderClocks(whiteMs: number, blackMs: number): void {
    const format = (ms: number) => {
      const seconds = Math.max(0, Math.ceil(ms / 1000));
      return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
    };
    const white = document.getElementById('room-white-clock');
    const black = document.getElementById('room-black-clock');
    if (white) white.textContent = format(whiteMs);
    if (black) black.textContent = format(blackMs);
  }

  private setRoomStatus(message: string): void {
    const status = document.getElementById('room-connection-status');
    if (status) status.textContent = message;
  }

  private showError(error: unknown): void {
    const message = error instanceof Error ? error.message : 'The room request failed.';
    this.setRoomStatus(message);
    window.alert(message);
  }
}

document.addEventListener('DOMContentLoaded', () => { new RoomController(); });

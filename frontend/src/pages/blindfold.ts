/**
 * TECHNICAL: Page controller for Blindfold Chess Training mode.
 *            Manages hidden-board state, voice and text SAN input parsing,
 *            AI opponent move requests, temporary board reveals, and move narration.
 *
 * PLAIN ENGLISH: Lets you play a game of chess against AI with the board hidden
 *                so you can train your visualization skills. You can peek for 3 seconds
 *                or abort to reveal the full board.
 */

import { Chess } from 'chess.js';
import { ChessBoard } from '../board/ChessBoard';
import { BlindFoldController } from '../board/BlindFoldController';
import { getMaiaMove, getEngineAnalysis } from '../api/analysis.api';

export class BlindfoldTrainingPage {
  private chess: Chess;
  private board: ChessBoard | null = null;
  private controller: BlindFoldController;
  private moveHistory: string[] = [];
  private isAborted: boolean = false;
  private isGameOver: boolean = false;
  private aiThinking: boolean = false;
  private voiceRecognition: any = null;
  private isListeningVoice: boolean = false;
  private revealInterval: number | null = null;

  // DOM Elements
  private boardContainer: HTMLElement | null = null;
  private overlay: HTMLElement | null = null;
  private countdownBadge: HTMLElement | null = null;
  private moveInput: HTMLInputElement | null = null;
  private submitBtn: HTMLButtonElement | null = null;
  private voiceBtn: HTMLButtonElement | null = null;
  private revealBtn: HTMLButtonElement | null = null;
  private abortBtn: HTMLButtonElement | null = null;
  private newGameBtn: HTMLButtonElement | null = null;
  private statusText: HTMLElement | null = null;
  private feedbackText: HTMLElement | null = null;
  private narrationList: HTMLElement | null = null;
  private speechToggle: HTMLInputElement | null = null;

  constructor() {
    this.chess = new Chess();
    this.controller = new BlindFoldController();
    this.initDOM();
    this.initBoard();
    this.initSpeechRecognition();
    this.bindEvents();
    this.startNewGame();
  }

  private initDOM(): void {
    this.boardContainer = document.getElementById('blindfold-board');
    this.overlay = document.getElementById('blindfold-overlay');
    this.countdownBadge = document.getElementById('reveal-countdown-badge');
    this.moveInput = document.getElementById('move-input') as HTMLInputElement;
    this.submitBtn = document.getElementById('submit-move-btn') as HTMLButtonElement;
    this.voiceBtn = document.getElementById('voice-btn') as HTMLButtonElement;
    this.revealBtn = document.getElementById('reveal-btn') as HTMLButtonElement;
    this.abortBtn = document.getElementById('abort-btn') as HTMLButtonElement;
    this.newGameBtn = document.getElementById('new-game-btn') as HTMLButtonElement;
    this.statusText = document.getElementById('blindfold-status');
    this.feedbackText = document.getElementById('move-feedback');
    this.narrationList = document.getElementById('narration-list');
    this.speechToggle = document.getElementById('voice-narrate-toggle') as HTMLInputElement;
  }

  private initBoard(): void {
    if (!this.boardContainer) return;

    this.board = new ChessBoard(this.boardContainer, {
      fen: this.chess.fen(),
      orientation: 'white',
      movableColor: 'both',
      onMove: (_orig, _dest, _state, san) => {
        // Allow physical piece movement if board is revealed or aborted
        if (!this.controller.isActive() || this.isAborted) {
          this.handlePlayerMove(san);
        }
      }
    });

    // Subscribe to blindfold visibility state changes
    this.controller.subscribe((active, temporaryReveal) => {
      this.updateBoardVisibility(active, temporaryReveal);
    });
  }

  private updateBoardVisibility(active: boolean, temporaryReveal: boolean): void {
    if (!this.overlay) return;

    if (temporaryReveal) {
      // Board is temporarily revealed
      this.overlay.classList.add('opacity-0', 'pointer-events-none');
      this.overlay.classList.remove('opacity-100');
      if (this.countdownBadge) {
        this.countdownBadge.classList.remove('hidden');
      }
    } else if (active && !this.isAborted) {
      // Board is hidden
      this.overlay.classList.remove('hidden', 'opacity-0', 'pointer-events-none');
      this.overlay.classList.add('opacity-100');
      if (this.countdownBadge) {
        this.countdownBadge.classList.add('hidden');
      }
    } else {
      // Board permanently revealed (aborted or disabled)
      this.overlay.classList.add('hidden');
      if (this.countdownBadge) {
        this.countdownBadge.classList.add('hidden');
      }
    }
  }

  private bindEvents(): void {
    // Submit move button
    this.submitBtn?.addEventListener('click', () => this.submitUserMoveFromInput());

    // Enter key inside move input
    this.moveInput?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        this.submitUserMoveFromInput();
      }
    });

    // Reveal Board (3s) button
    this.revealBtn?.addEventListener('click', () => this.handleRevealBoard());

    // Abort button
    this.abortBtn?.addEventListener('click', () => this.handleAbortGame());

    // New game button
    this.newGameBtn?.addEventListener('click', () => this.startNewGame());

    // Voice button
    this.voiceBtn?.addEventListener('click', () => this.toggleVoiceInput());
  }

  private initSpeechRecognition(): void {
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (SpeechRecognition) {
      this.voiceRecognition = new SpeechRecognition();
      this.voiceRecognition.continuous = false;
      this.voiceRecognition.interimResults = false;
      this.voiceRecognition.lang = 'en-US';

      this.voiceRecognition.onresult = (event: any) => {
        const transcript = event.results[0][0].transcript;
        this.showFeedback(`🎙 Heard: "${transcript}"`, 'info');
        const parsedSAN = this.controller.parseVoiceInput(transcript);
        if (parsedSAN) {
          if (this.moveInput) this.moveInput.value = parsedSAN;
          this.submitUserMove(parsedSAN);
        } else {
          this.showFeedback(`Could not interpret "${transcript}" as a chess move. Try saying "e4" or "Knight to f3".`, 'error');
        }
        this.stopVoiceListening();
      };

      this.voiceRecognition.onerror = () => {
        this.showFeedback('Voice recognition error or not permitted.', 'error');
        this.stopVoiceListening();
      };

      this.voiceRecognition.onend = () => {
        this.stopVoiceListening();
      };
    }
  }

  private toggleVoiceInput(): void {
    if (!this.voiceRecognition) {
      this.showFeedback('Voice recognition is not supported in this browser.', 'error');
      return;
    }

    if (this.isListeningVoice) {
      this.voiceRecognition.stop();
      this.stopVoiceListening();
    } else {
      try {
        this.voiceRecognition.start();
        this.isListeningVoice = true;
        this.voiceBtn?.classList.add('bg-accent-gold', 'text-bg-primary', 'animate-pulse');
        this.showFeedback('Listening for move... (e.g. "Knight to f3" or "e4")', 'info');
      } catch (err) {
        console.warn('Speech recognition start failed:', err);
      }
    }
  }

  private stopVoiceListening(): void {
    this.isListeningVoice = false;
    this.voiceBtn?.classList.remove('bg-accent-gold', 'text-bg-primary', 'animate-pulse');
  }

  private submitUserMoveFromInput(): void {
    if (!this.moveInput) return;
    const rawVal = this.moveInput.value.trim();
    if (!rawVal) {
      this.showFeedback('Please enter a move in SAN notation (e.g. e4, Nf3, O-O).', 'error');
      return;
    }
    this.submitUserMove(rawVal);
  }

  private submitUserMove(sanOrUci: string): void {
    if (this.isGameOver || this.aiThinking) return;

    // Normalize input
    let clean = sanOrUci.trim();
    // Support common input like nf3 -> Nf3
    if (/^[nbrqk][a-h][1-8]$/i.test(clean)) {
      clean = clean.charAt(0).toUpperCase() + clean.slice(1).toLowerCase();
    }

    try {
      const moveResult = this.chess.move(clean);
      if (!moveResult) {
        this.showFeedback(`Illegal move: "${clean}". Double-check your mental board!`, 'error');
        return;
      }

      // Valid move!
      if (this.moveInput) this.moveInput.value = '';
      this.showFeedback('', 'info');

      this.handlePlayerMove(moveResult.san);
    } catch {
      this.showFeedback(`Invalid move notation: "${clean}". Use standard SAN (e.g. e4, Nf3, exd5).`, 'error');
    }
  }

  private async handlePlayerMove(san: string): Promise<void> {
    this.moveHistory.push(san);

    // Sync board state
    if (this.board) {
      this.board.setPosition(this.chess.fen());
    }

    const moveNumber = Math.ceil(this.moveHistory.length / 2);
    this.appendNarration(moveNumber, 'White', san);

    // Check game termination
    if (this.checkGameTermination()) return;

    // Trigger AI response
    await this.triggerAiMove();
  }

  private async triggerAiMove(): Promise<void> {
    this.aiThinking = true;
    this.setStatus('AI (Stockfish) is thinking...', 'warning');

    try {
      const currentFen = this.chess.fen();
      let bestMoveSAN = '';

      // Try Maia / Stockfish backend endpoint
      const maiaResp = await getMaiaMove(currentFen, 2200);
      if (maiaResp) {
        bestMoveSAN = maiaResp;
      } else {
        const engineLines = await getEngineAnalysis(currentFen, 10);
        if (engineLines && engineLines.length > 0 && engineLines[0].pv?.length > 0) {
          bestMoveSAN = engineLines[0].pv[0];
        }
      }

      // Fallback: pick legal move if offline
      if (!bestMoveSAN) {
        const legal = this.chess.moves();
        if (legal.length > 0) {
          bestMoveSAN = legal[Math.floor(Math.random() * legal.length)];
        }
      }

      if (bestMoveSAN) {
        // Execute AI move
        const moveObj = this.chess.move(bestMoveSAN);
        if (moveObj) {
          this.moveHistory.push(moveObj.san);
          if (this.board) {
            this.board.setPosition(this.chess.fen());
          }

          const moveNumber = Math.ceil(this.moveHistory.length / 2);
          this.appendNarration(moveNumber, 'Black', moveObj.san);

          // Audio speech narration if enabled
          this.speakMove(`Black played ${moveObj.san}`);
        }
      }
    } catch (err) {
      console.warn('AI move error, choosing fallback:', err);
      const legal = this.chess.moves();
      if (legal.length > 0) {
        const fallback = legal[0];
        const moveObj = this.chess.move(fallback);
        if (moveObj) {
          this.moveHistory.push(moveObj.san);
          if (this.board) this.board.setPosition(this.chess.fen());
          const moveNumber = Math.ceil(this.moveHistory.length / 2);
          this.appendNarration(moveNumber, 'Black', moveObj.san);
          this.speakMove(`Black played ${moveObj.san}`);
        }
      }
    } finally {
      this.aiThinking = false;
      if (!this.checkGameTermination()) {
        const moveNumber = Math.ceil((this.moveHistory.length + 1) / 2);
        this.setStatus(`Your turn (White) — Move ${moveNumber}`, 'success');
      }
    }
  }

  private checkGameTermination(): boolean {
    if (this.chess.isCheckmate()) {
      const winner = this.chess.turn() === 'w' ? 'Black' : 'White';
      this.setStatus(`Checkmate! ${winner} wins.`, 'danger');
      this.speakMove(`Checkmate! ${winner} wins.`);
      this.isGameOver = true;
      this.handleAbortGame(false);
      return true;
    }
    if (this.chess.isDraw()) {
      let reason = 'Draw';
      if (this.chess.isStalemate()) reason = 'Draw by stalemate';
      else if (this.chess.isThreefoldRepetition()) reason = 'Draw by repetition';
      else if (this.chess.isInsufficientMaterial()) reason = 'Draw by insufficient material';
      this.setStatus(reason, 'warning');
      this.isGameOver = true;
      this.handleAbortGame(false);
      return true;
    }
    return false;
  }

  private handleRevealBoard(): void {
    if (this.isAborted || this.isGameOver) return;

    if (this.revealInterval !== null) {
      clearInterval(this.revealInterval);
      this.revealInterval = null;
    }

    let secondsLeft = 3;
    if (this.countdownBadge) {
      this.countdownBadge.textContent = `Revealed: ${secondsLeft}s`;
    }

    this.controller.revealTemporarily(3000);

    this.revealInterval = window.setInterval(() => {
      secondsLeft -= 1;
      if (secondsLeft > 0 && this.countdownBadge) {
        this.countdownBadge.textContent = `Revealed: ${secondsLeft}s`;
      } else {
        if (this.revealInterval !== null) {
          clearInterval(this.revealInterval);
          this.revealInterval = null;
        }
      }
    }, 1000);
  }

  private handleAbortGame(userTriggered: boolean = true): void {
    this.isAborted = true;
    this.controller.disable();
    this.updateBoardVisibility(false, false);

    if (userTriggered) {
      this.setStatus('Game aborted. Board revealed for review.', 'danger');
      this.showFeedback('Game stopped. You can inspect the position on the visible board.', 'info');
    }
  }

  public startNewGame(): void {
    this.chess.reset();
    this.moveHistory = [];
    this.isAborted = false;
    this.isGameOver = false;
    this.aiThinking = false;

    if (this.board) {
      this.board.setPosition(this.chess.fen());
    }

    this.controller.enable();
    this.updateBoardVisibility(true, false);

    if (this.narrationList) {
      this.narrationList.innerHTML = `
        <div class="text-text-muted italic">Position reset. Enter your first move as White to begin.</div>
      `;
    }

    this.setStatus('Your turn (White) — Move 1', 'success');
    this.showFeedback('', 'info');
    if (this.moveInput) {
      this.moveInput.value = '';
      this.moveInput.focus();
    }
  }

  private appendNarration(moveNumber: number, player: 'White' | 'Black', san: string): void {
    if (!this.narrationList) return;

    // Check if initial placeholder exists
    if (this.narrationList.querySelector('.italic')) {
      this.narrationList.innerHTML = '';
    }

    const englishMove = this.describeMoveInEnglish(san);

    if (player === 'White') {
      const row = document.createElement('div');
      row.className = 'border-b border-border-color/30 pb-2 mb-2';
      row.id = `narration-move-${moveNumber}`;
      row.innerHTML = `<span class="text-accent-gold font-semibold">Move ${moveNumber}:</span> White played ${englishMove}.`;
      this.narrationList.appendChild(row);
    } else {
      const row = document.getElementById(`narration-move-${moveNumber}`);
      if (row) {
        row.innerHTML += ` Black played ${englishMove}.`;
      } else {
        const newRow = document.createElement('div');
        newRow.className = 'border-b border-border-color/30 pb-2 mb-2';
        newRow.innerHTML = `<span class="text-accent-gold font-semibold">Move ${moveNumber}:</span> Black played ${englishMove}.`;
        this.narrationList.appendChild(newRow);
      }
    }

    this.narrationList.scrollTop = this.narrationList.scrollHeight;
  }

  private describeMoveInEnglish(san: string): string {
    if (san === 'O-O') return 'Castles Kingside';
    if (san === 'O-O-O') return 'Castles Queenside';

    const pieceMap: Record<string, string> = {
      N: 'Knight',
      B: 'Bishop',
      R: 'Rook',
      Q: 'Queen',
      K: 'King'
    };

    const firstChar = san.charAt(0);
    const piece = pieceMap[firstChar] || 'Pawn';
    const isCapture = san.includes('x');
    const dest = san.replace(/[+#x]/g, '').slice(-2);

    if (isCapture) {
      return `${piece} captures on ${dest}`;
    }
    return `${piece} to ${dest}`;
  }

  private speakMove(text: string): void {
    if (!this.speechToggle || this.speechToggle.checked) {
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.rate = 1.0;
        utterance.pitch = 1.0;
        window.speechSynthesis.speak(utterance);
      }
    }
  }

  private setStatus(msg: string, type: 'success' | 'warning' | 'danger' = 'success'): void {
    if (!this.statusText) return;
    this.statusText.textContent = msg;

    const colors: Record<string, string> = {
      success: 'text-success',
      warning: 'text-warning',
      danger: 'text-danger'
    };
    this.statusText.className = `text-sm font-semibold ${colors[type] || 'text-text-primary'}`;
  }

  private showFeedback(msg: string, type: 'error' | 'info' = 'info'): void {
    if (!this.feedbackText) return;
    this.feedbackText.textContent = msg;
    if (type === 'error') {
      this.feedbackText.className = 'text-xs text-danger min-h-[18px]';
    } else {
      this.feedbackText.className = 'text-xs text-text-muted min-h-[18px]';
    }
  }
}

// Bootstrap on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  new BlindfoldTrainingPage();
});

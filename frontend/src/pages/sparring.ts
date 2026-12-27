import { ChessBoard } from '../board/ChessBoard';
import { getMaiaMove, getEngineAnalysis } from '../api/analysis.api';
import { GameState } from '../types/chess.types';

export interface BotProfile {
  name: string;
  avatar: string;
  elo: number;
  archetype: string;
  quotes: {
    start: string;
    move: string[];
    check: string;
    win: string;
    loss: string;
  };
}

const BOTS: Record<string, BotProfile> = {
  tal: {
    name: 'Mikhail Tal (AI)',
    avatar: '♞',
    elo: 2350,
    archetype: 'Attacker Coach',
    quotes: {
      start: 'You dare challenge the Magician from Riga? You must take your opponent into a deep dark forest where 2+2=5!',
      move: [
        'A quiet move, but fire is brewing on the board.',
        'You defend well, but complications are inevitable!',
        'Every pawn step creates weakness. Be careful!',
        'The initiative belongs to who strikes first.'
      ],
      check: 'Check! Your King feels the heat!',
      win: 'A glorious attack! There are two types of sacrifices: correct ones, and mine.',
      loss: 'Remarkable resilience! You navigated the complications masterfully.'
    }
  },
  kasparov: {
    name: 'Garry Kasparov (AI)',
    avatar: '♜',
    elo: 2550,
    archetype: 'Tactical Dynamo',
    quotes: {
      start: 'Prepare for high-pressure chess. Every square is a battlefield!',
      move: [
        'Dynamic energy is everything.',
        'I see through your preparation.',
        'Tactics flow from a superior position.',
        'Pressure applied on the central squares.'
      ],
      check: 'Check! Relentless pressure on your lines!',
      win: 'Calculated to the very end. Precision wins the day.',
      loss: 'A brilliant game from you. Deep calculation prevailed.'
    }
  },
  fischer: {
    name: 'Bobby Fischer (AI)',
    avatar: '♝',
    elo: 2450,
    archetype: 'Universal Legend',
    quotes: {
      start: 'I believe in good moves. Let the classical truth of chess speak.',
      move: [
        'Clear, direct, and uncompromising.',
        'Weakening your pawns was a structural error.',
        'Active piece play decides the game.',
        'Best move played.'
      ],
      check: 'Check! Direct and forceful!',
      win: 'Chess is a matter of delicate timing. Good game.',
      loss: 'You played like a true master. Well earned.'
    }
  }
};

export class SparringController {
  private board: ChessBoard | null = null;
  private currentBot: BotProfile = BOTS.tal;
  private playerColor: 'white' | 'black' = 'white';
  private playerTime: number = 300; // 5 min
  private botTime: number = 300;
  private timerInterval: number | null = null;
  private isGameOver: boolean = false;
  private botThinking: boolean = false;

  constructor() {
    this.init();
  }

  private init(): void {
    this.bindBotSelection();
  }

  private bindBotSelection(): void {
    const buttons = document.querySelectorAll<HTMLButtonElement>('[data-bot-challenge]');
    buttons.forEach((btn) => {
      btn.addEventListener('click', () => {
        const botKey = btn.getAttribute('data-bot-challenge') || 'tal';
        this.startSparringGame(botKey);
      });
    });

    // Also support clicking cards if buttons lack attribute
    const challengeTal = Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Challenge Tal'));
    if (challengeTal) challengeTal.onclick = () => this.startSparringGame('tal');

    const challengeKasparov = Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Challenge Kasparov'));
    if (challengeKasparov) challengeKasparov.onclick = () => this.startSparringGame('kasparov');

    const challengeFischer = Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Challenge Fischer'));
    if (challengeFischer) challengeFischer.onclick = () => this.startSparringGame('fischer');
  }

  public startSparringGame(botKey: string): void {
    this.currentBot = BOTS[botKey] || BOTS.tal;
    this.isGameOver = false;
    this.playerTime = 300;
    this.botTime = 300;

    // Reveal sparring arena
    const arena = document.getElementById('sparring-arena');
    const placeholder = document.getElementById('sparring-placeholder');
    if (arena && placeholder) {
      placeholder.classList.add('hidden');
      arena.classList.remove('hidden');
      arena.scrollIntoView({ behavior: 'smooth' });
    }

    // Update Bot Info
    const botNameEl = document.getElementById('bot-name');
    const botEloEl = document.getElementById('bot-elo');
    const botAvatarEl = document.getElementById('bot-avatar');
    const botSpeechEl = document.getElementById('bot-speech');

    if (botNameEl) botNameEl.innerText = this.currentBot.name;
    if (botEloEl) botEloEl.innerText = `${this.currentBot.elo} ELO • ${this.currentBot.archetype}`;
    if (botAvatarEl) botAvatarEl.innerText = this.currentBot.avatar;
    if (botSpeechEl) botSpeechEl.innerText = `"${this.currentBot.quotes.start}"`;

    // Initialize ChessBoard
    const boardContainer = document.getElementById('sparring-board');
    if (!boardContainer) return;

    boardContainer.innerHTML = '';
    this.board = new ChessBoard(boardContainer, {
      orientation: this.playerColor,
      movableColor: this.playerColor,
      onMove: (_orig, _dest, state, san) => this.onUserMove(state, san),
    });

    this.bindArenaActions();
    this.startClocks();
    this.updateStatus('Your move (White)');
  }

  private bindArenaActions(): void {
    const resignBtn = document.getElementById('sparring-resign-btn');
    if (resignBtn) {
      resignBtn.onclick = () => {
        if (this.isGameOver) return;
        this.isGameOver = true;
        this.stopClocks();
        this.updateStatus('You resigned. Game over.');
        const speech = document.getElementById('bot-speech');
        if (speech) speech.innerText = `"${this.currentBot.quotes.win}"`;
      };
    }

    const undoBtn = document.getElementById('sparring-undo-btn');
    if (undoBtn) {
      undoBtn.onclick = () => {
        if (this.isGameOver || this.botThinking) return;
        // Undo bot move + user move
        this.board?.undo();
        this.board?.undo();
        this.updateMovesList();
        this.updateStatus('Move taken back. Your turn.');
      };
    }

    const hintBtn = document.getElementById('sparring-hint-btn');
    if (hintBtn) {
      hintBtn.onclick = async () => {
        if (this.isGameOver || !this.board) return;
        const fen = this.board.getFen();
        const hintMove = await getMaiaMove(fen);
        alert(`Coach Hint: Consider examining ${hintMove || 'developing your pieces'} in this position.`);
      };
    }

    const newGameBtn = document.getElementById('sparring-new-game-btn');
    if (newGameBtn) {
      newGameBtn.onclick = () => {
        this.board?.reset();
        this.isGameOver = false;
        this.playerTime = 300;
        this.botTime = 300;
        this.updateMovesList();
        this.startClocks();
        this.updateStatus('Your move (White)');
      };
    }
  }

  private onUserMove(state: GameState, _san: string): void {
    this.updateMovesList();

    if (state.isGameOver) {
      this.handleGameOver(state);
      return;
    }

    // Bot's turn
    this.botThinking = true;
    this.updateStatus(`${this.currentBot.name} is thinking...`);

    // Bot response after realistic thinking duration
    setTimeout(() => {
      this.makeBotMove();
    }, 600);
  }

  private async makeBotMove(): Promise<void> {
    if (!this.board || this.isGameOver) return;
    const fen = this.board.getFen();

    let chosenMove = '';

    // 1. Query Stockfish with bot personality ELO metrics
    try {
      const botMove = await getMaiaMove(fen, this.currentBot.elo);
      if (botMove) {
        chosenMove = botMove;
      }
    } catch {
      // Fallback
    }

    // 2. Try Engine PV line
    if (!chosenMove) {
      try {
        const engineLines = await getEngineAnalysis(fen, 15);
        if (engineLines && engineLines.length > 0 && engineLines[0].pv?.length) {
          chosenMove = engineLines[0].pv[0];
        }
      } catch {
        // Fallback
      }
    }

    // 3. Make move on the board
    let success = false;
    if (chosenMove) {
      success = this.board.makeMove(chosenMove);
    }

    // 4. Tactical fallback: defend threats, never allow mate-in-1, or play legal move
    if (!success) {
      const chess = this.board.getChess();
      const legalMoves = chess.moves({ verbose: true });
      let safeMove = '';

      for (const m of legalMoves) {
        // Test simulation
        chess.move(m.san);
        const oppMoves = chess.moves({ verbose: true });
        let allowsMate = false;
        for (const opp of oppMoves) {
          chess.move(opp.san);
          if (chess.isCheckmate()) {
            allowsMate = true;
          }
          chess.undo();
          if (allowsMate) break;
        }
        chess.undo();

        if (!allowsMate) {
          safeMove = m.san;
          if (m.captured || m.san.includes('+')) {
            break; // Prefer capture or check
          }
        }
      }

      if (safeMove) {
        success = this.board.makeMove(safeMove);
      } else if (legalMoves.length > 0) {
        success = this.board.makeMove(legalMoves[0].san);
      }
    }

    this.botThinking = false;
    this.updateMovesList();

    // Check game outcome or random bot dialogue
    const state = this.board.getGameState();
    if (state.isGameOver) {
      this.handleGameOver(state);
    } else {
      const inCheck = this.board['moveHandler'].inCheck();
      const speech = document.getElementById('bot-speech');
      if (inCheck) {
        this.updateStatus('Check! Defend your King.');
        if (speech) speech.innerText = `"${this.currentBot.quotes.check}"`;
      } else {
        this.updateStatus('Your turn (White)');
        if (speech && Math.random() > 0.6) {
          const randomQuote = this.currentBot.quotes.move[Math.floor(Math.random() * this.currentBot.quotes.move.length)];
          speech.innerText = `"${randomQuote}"`;
        }
      }
    }
  }

  private handleGameOver(state: GameState): void {
    this.isGameOver = true;
    this.stopClocks();

    const speech = document.getElementById('bot-speech');
    if (state.result === 'white-wins') {
      this.updateStatus('Checkmate! You won! 🎉');
      if (speech) speech.innerText = `"${this.currentBot.quotes.loss}"`;
    } else if (state.result === 'black-wins') {
      this.updateStatus('Checkmate! Bot wins.');
      if (speech) speech.innerText = `"${this.currentBot.quotes.win}"`;
    } else {
      this.updateStatus('Game drawn.');
      if (speech) speech.innerText = '"A hard fought draw!"';
    }
  }

  private updateMovesList(): void {
    if (!this.board) return;
    const history = this.board.getHistory();
    const movesList = document.getElementById('sparring-moves-list');
    if (!movesList) return;

    if (history.length === 0) {
      movesList.innerHTML = '<span class="text-text-muted italic">Game started. Make your first move.</span>';
      return;
    }

    let html = '';
    for (let i = 0; i < history.length; i += 2) {
      const moveNum = Math.floor(i / 2) + 1;
      const white = history[i];
      const black = history[i + 1] || '';
      html += `<div class="flex justify-between py-1 border-b border-border-color/30 text-xs">
        <span class="text-text-muted">${moveNum}.</span>
        <span class="font-mono text-text-primary font-semibold">${white}</span>
        <span class="font-mono text-text-secondary">${black}</span>
      </div>`;
    }
    movesList.innerHTML = html;
    movesList.scrollTop = movesList.scrollHeight;
  }

  private updateStatus(text: string): void {
    const statusEl = document.getElementById('sparring-status');
    if (statusEl) statusEl.innerText = text;
  }

  private startClocks(): void {
    this.stopClocks();
    this.timerInterval = window.setInterval(() => {
      if (this.isGameOver) return;
      if (this.botThinking) {
        this.botTime = Math.max(0, this.botTime - 1);
      } else {
        this.playerTime = Math.max(0, this.playerTime - 1);
      }
      this.renderClocks();
    }, 1000);
  }

  private stopClocks(): void {
    if (this.timerInterval) {
      clearInterval(this.timerInterval);
      this.timerInterval = null;
    }
  }

  private renderClocks(): void {
    const playerClock = document.getElementById('player-clock');
    const botClock = document.getElementById('bot-clock');

    const fmt = (t: number) => {
      const mins = Math.floor(t / 60);
      const secs = t % 60;
      return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
    };

    if (playerClock) playerClock.innerText = fmt(this.playerTime);
    if (botClock) botClock.innerText = fmt(this.botTime);
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new SparringController();
});

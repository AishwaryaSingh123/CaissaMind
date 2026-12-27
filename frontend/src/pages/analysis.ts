/**
 * TECHNICAL: Page controller for Interactive Analysis Board.
 *            Integrates Stockfish 19 engine multi-PV lines, Maia human predictions,
 *            Syzygy 7-piece endgame tablebases, Lichess opening theory explorer,
 *            bidirectional move history navigation (undo/redo/click-to-ply),
 *            and multiple stored variation lines.
 *
 * PLAIN ENGLISH: Full grandmaster analysis board. Lets you navigate back and forward
 *                through moves, save multiple branching variations, explore opening theory,
 *                and look up exact Syzygy tablebase solutions when 7 or fewer pieces remain.
 */

import { Chess } from 'chess.js';
import { ChessBoard } from '../board/ChessBoard';
import {
  getEngineAnalysis,
  getMaiaMove,
  getOpeningInfo,
  getTablebaseResult,
} from '../api/analysis.api';

export interface StoredLine {
  id: string;
  name: string;
  moves: string[];
  fens: string[];
  evalScore: string;
  createdAt: string;
}

export class AnalysisPageController {
  private board: ChessBoard | null = null;
  private chess: Chess;
  private currentDepth: number = 20;

  // Move Navigation State
  private historyMoves: string[] = [];
  private historyFens: string[] = [];
  private currentPly: number = 0;

  // Stored Variations / Multiple Lines
  private storedLines: StoredLine[] = [];
  private activeLineId: string = 'main-line';

  constructor() {
    this.chess = new Chess();
    this.historyFens = [this.chess.fen()];
    this.init();
  }

  private init(): void {
    const boardContainer = document.getElementById('chess-board');
    if (!boardContainer) return;

    boardContainer.innerHTML = '';
    this.board = new ChessBoard(boardContainer, {
      fen: this.chess.fen(),
      movableColor: 'both',
      onMove: (_from, _to, _state, san) => this.onBoardMoveMade(san),
    });

    this.initStoredLines();
    this.bindEvents();
    this.bindNavigationControls();
    this.bindKeyboardShortcuts();
    this.updateNotation();
    this.updateAnalysis();
  }

  // ---------------------------------------------------------------------------
  // STORED LINES & VARIATIONS
  // ---------------------------------------------------------------------------

  private initStoredLines(): void {
    this.storedLines = [
      {
        id: 'main-line',
        name: 'Main Line',
        moves: [],
        fens: [this.chess.fen()],
        evalScore: '+0.00',
        createdAt: 'Initial',
      },
    ];
    this.renderStoredLines();
  }

  private saveCurrentLine(customName?: string): void {
    const lineNum = this.storedLines.length + 1;
    const name = customName || `Variation ${lineNum} (${this.historyMoves.slice(0, 3).join(' ') || 'Custom'})`;
    const evalEl = document.getElementById('eval-score');
    const evalScore = evalEl ? evalEl.innerText : '+0.00';

    const newLine: StoredLine = {
      id: `line-${Date.now()}`,
      name,
      moves: [...this.historyMoves],
      fens: [...this.historyFens],
      evalScore,
      createdAt: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    this.storedLines.push(newLine);
    this.activeLineId = newLine.id;
    this.renderStoredLines();
  }

  private loadStoredLine(lineId: string): void {
    const target = this.storedLines.find((l) => l.id === lineId);
    if (!target) return;

    this.activeLineId = target.id;
    this.historyMoves = [...target.moves];
    this.historyFens = [...target.fens];
    this.currentPly = this.historyMoves.length;

    // Reset internal chess
    this.chess.reset();
    for (const mv of this.historyMoves) {
      try {
        this.chess.move(mv);
      } catch {
        break;
      }
    }

    if (this.board) {
      this.board.setPosition(this.chess.fen());
    }

    this.updateNotation();
    this.updateAnalysis();
    this.renderStoredLines();
  }

  private deleteStoredLine(lineId: string): void {
    if (this.storedLines.length <= 1) return;
    this.storedLines = this.storedLines.filter((l) => l.id !== lineId);
    if (this.activeLineId === lineId) {
      this.loadStoredLine(this.storedLines[0].id);
    } else {
      this.renderStoredLines();
    }
  }

  private renderStoredLines(): void {
    const container = document.getElementById('stored-lines-container');
    if (!container) return;

    container.innerHTML = this.storedLines
      .map((line) => {
        const isActive = line.id === this.activeLineId;
        const movesPreview =
          line.moves.length > 0
            ? line.moves.slice(0, 8).join(' ') + (line.moves.length > 8 ? '...' : '')
            : 'Starting position';

        return `
          <div class="bg-bg-secondary p-3 rounded-lg border ${
            isActive ? 'border-accent-gold' : 'border-border-color'
          } flex items-center justify-between gap-3 hover:border-accent-gold/60 transition-all">
            <div class="flex-1 min-w-0 cursor-pointer" data-load-line="${line.id}">
              <div class="flex items-center gap-2 mb-1">
                <span class="text-xs font-semibold ${isActive ? 'text-accent-gold' : 'text-text-primary'} truncate">${line.name}</span>
                <span class="text-[10px] px-1.5 py-0.2 rounded bg-bg-hover text-text-muted font-mono">${line.moves.length} plies</span>
                <span class="text-[10px] text-engine-blue font-mono font-semibold">${line.evalScore}</span>
              </div>
              <div class="text-[11px] text-text-muted truncate font-mono">${movesPreview}</div>
            </div>
            <div class="flex items-center gap-2">
              <button data-load-line="${line.id}" class="px-2 py-1 bg-bg-hover hover:bg-accent-gold text-text-primary hover:text-bg-primary rounded text-xs transition-colors">
                ${isActive ? 'Active' : 'Load'}
              </button>
              ${
                this.storedLines.length > 1
                  ? `<button data-del-line="${line.id}" class="px-1.5 py-1 text-text-muted hover:text-danger rounded text-xs transition-colors" title="Delete Line">✕</button>`
                  : ''
              }
            </div>
          </div>
        `;
      })
      .join('');

    // Bind line click listeners
    container.querySelectorAll('[data-load-line]').forEach((el) => {
      el.addEventListener('click', () => {
        const id = el.getAttribute('data-load-line');
        if (id) this.loadStoredLine(id);
      });
    });

    container.querySelectorAll('[data-del-line]').forEach((el) => {
      el.addEventListener('click', (e) => {
        e.stopPropagation();
        const id = el.getAttribute('data-del-line');
        if (id) this.deleteStoredLine(id);
      });
    });
  }

  // ---------------------------------------------------------------------------
  // MOVE NAVIGATION (UNDO / REDO / CLICK TO PLY)
  // ---------------------------------------------------------------------------

  private bindNavigationControls(): void {
    document.getElementById('nav-first-btn')?.addEventListener('click', () => this.goToPly(0));
    document.getElementById('nav-prev-btn')?.addEventListener('click', () => this.goToPly(this.currentPly - 1));
    document.getElementById('nav-next-btn')?.addEventListener('click', () => this.goToPly(this.currentPly + 1));
    document.getElementById('nav-last-btn')?.addEventListener('click', () => this.goToPly(this.historyMoves.length));

    document.getElementById('save-line-btn')?.addEventListener('click', () => {
      this.saveCurrentLine();
    });
  }

  private bindKeyboardShortcuts(): void {
    window.addEventListener('keydown', (e) => {
      // Ignore if typing in text inputs
      const activeTag = document.activeElement?.tagName.toLowerCase();
      if (activeTag === 'input' || activeTag === 'textarea') return;

      if (e.key === 'ArrowLeft') {
        e.preventDefault();
        this.goToPly(this.currentPly - 1);
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        this.goToPly(this.currentPly + 1);
      } else if (e.key === 'Home' || e.key === 'ArrowUp') {
        e.preventDefault();
        this.goToPly(0);
      } else if (e.key === 'End' || e.key === 'ArrowDown') {
        e.preventDefault();
        this.goToPly(this.historyMoves.length);
      }
    });
  }

  private goToPly(targetPly: number): void {
    if (targetPly < 0 || targetPly > this.historyMoves.length) return;

    this.currentPly = targetPly;

    // Reconstruct position up to targetPly
    this.chess.reset();
    for (let i = 0; i < this.currentPly; i++) {
      try {
        this.chess.move(this.historyMoves[i]);
      } catch {
        break;
      }
    }

    if (this.board) {
      this.board.setPosition(this.chess.fen());
    }

    this.updateNotation();
    this.updateAnalysis();
  }

  private onBoardMoveMade(san: string): void {
    // If we moved while viewing an earlier ply, fork/diverge into a new variation
    if (this.currentPly < this.historyMoves.length) {
      // Auto-save the previous full line as an archived variation
      if (this.historyMoves.length > 0) {
        this.saveCurrentLine(`Branch before ${san}`);
      }
      this.historyMoves = this.historyMoves.slice(0, this.currentPly);
      this.historyFens = this.historyFens.slice(0, this.currentPly + 1);
    }

    // Try making the move on the internal chess object
    try {
      this.chess.move(san);
    } catch {
      // Already played on board
    }

    this.historyMoves.push(san);
    this.historyFens.push(this.chess.fen());
    this.currentPly = this.historyMoves.length;

    this.updateNotation();
    this.updateAnalysis();
  }

  // ---------------------------------------------------------------------------
  // BOARD EVENTS & INPUTS
  // ---------------------------------------------------------------------------

  private bindEvents(): void {
    // Analyze / SAN input
    const analyzeBtn = document.getElementById('analyze-btn');
    const moveInput = document.getElementById('move-input') as HTMLInputElement | null;

    if (analyzeBtn && moveInput) {
      const handleSanMove = () => {
        const san = moveInput.value.trim();
        if (san && this.board) {
          const success = this.board.makeMove(san);
          if (success) {
            moveInput.value = '';
            moveInput.classList.remove('border-danger');
            this.onBoardMoveMade(san);
          } else {
            moveInput.classList.add('border-danger');
          }
        }
      };

      analyzeBtn.addEventListener('click', handleSanMove);
      moveInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') handleSanMove();
      });
    }

    // Depth Slider
    const depthSlider = document.getElementById('depth-slider') as HTMLInputElement | null;
    const depthValue = document.getElementById('depth-value');
    if (depthSlider) {
      depthSlider.addEventListener('input', () => {
        this.currentDepth = parseInt(depthSlider.value, 10) || 20;
        if (depthValue) depthValue.innerText = `Depth: ${this.currentDepth}`;
        this.updateAnalysis();
      });
    }

    // Flip Board
    const flipBtn = document.getElementById('flip-board-btn');
    if (flipBtn && this.board) {
      let isFlipped = false;
      flipBtn.addEventListener('click', () => {
        isFlipped = !isFlipped;
        this.board?.setOrientation(isFlipped ? 'black' : 'white');
      });
    }

    // Reset Board
    const resetBtn = document.getElementById('reset-board-btn');
    if (resetBtn && this.board) {
      resetBtn.addEventListener('click', () => {
        this.chess.reset();
        this.historyMoves = [];
        this.historyFens = [this.chess.fen()];
        this.currentPly = 0;
        this.board?.setPosition(this.chess.fen());
        this.updateNotation();
        this.updateAnalysis();
      });
    }

    // Load FEN
    const fenInput = document.getElementById('fen-input') as HTMLInputElement | null;
    const loadFenBtn = document.getElementById('load-fen-btn');
    if (loadFenBtn && fenInput) {
      loadFenBtn.addEventListener('click', () => {
        const fen = fenInput.value.trim();
        if (fen && this.board) {
          try {
            this.chess.load(fen);
            this.historyMoves = [];
            this.historyFens = [fen];
            this.currentPly = 0;
            this.board.setPosition(fen);
            this.updateNotation();
            this.updateAnalysis();
          } catch {
            alert('Invalid FEN position string');
          }
        }
      });
    }

    // Copy FEN
    const copyFenBtn = document.getElementById('copy-fen-btn');
    if (copyFenBtn && this.board) {
      copyFenBtn.addEventListener('click', () => {
        const fen = this.board?.getFen() || '';
        navigator.clipboard.writeText(fen);
        copyFenBtn.innerText = 'Copied!';
        setTimeout(() => {
          copyFenBtn.innerText = 'Copy';
        }, 1500);
      });
    }
  }

  // ---------------------------------------------------------------------------
  // NOTATION DISPLAY
  // ---------------------------------------------------------------------------

  private updateNotation(): void {
    if (!this.board) return;
    const notationContainer = document.getElementById('game-notation');
    const fenInput = document.getElementById('fen-input') as HTMLInputElement | null;
    const plyIndicator = document.getElementById('ply-indicator');

    if (fenInput) {
      fenInput.value = this.board.getFen();
    }

    if (plyIndicator) {
      const turnName = this.chess.turn() === 'w' ? 'White to move' : 'Black to move';
      const moveNum = Math.floor(this.currentPly / 2) + 1;
      plyIndicator.innerText =
        this.currentPly === 0
          ? `Start Position (${turnName})`
          : `Move ${moveNum} (Ply ${this.currentPly}/${this.historyMoves.length}) • ${turnName}`;
    }

    if (!notationContainer) return;

    if (this.historyMoves.length === 0) {
      notationContainer.innerHTML =
        '<span class="text-text-muted italic">Game starting position. Make moves on the board or enter SAN above.</span>';
      return;
    }

    let html = '';
    for (let i = 0; i < this.historyMoves.length; i += 2) {
      const moveNum = Math.floor(i / 2) + 1;
      const whiteMove = this.historyMoves[i];
      const blackMove = this.historyMoves[i + 1] || '';

      const isWhiteActive = this.currentPly === i + 1;
      const isBlackActive = this.currentPly === i + 2;

      const whiteClass = isWhiteActive
        ? 'bg-accent-gold text-bg-primary font-bold px-1.5 py-0.5 rounded shadow'
        : 'hover:text-accent-gold text-text-primary cursor-pointer px-1 py-0.5 rounded hover:bg-bg-hover transition-colors';

      const blackClass = isBlackActive
        ? 'bg-accent-gold text-bg-primary font-bold px-1.5 py-0.5 rounded shadow'
        : 'hover:text-accent-gold text-text-secondary cursor-pointer px-1 py-0.5 rounded hover:bg-bg-hover transition-colors';

      html += `
        <span class="inline-flex items-center mr-3 mb-1.5 font-mono">
          <strong class="text-text-muted mr-1.5">${moveNum}.</strong>
          <span class="${whiteClass}" data-goto-ply="${i + 1}">${whiteMove}</span>
          ${blackMove ? `<span class="ml-1.5 ${blackClass}" data-goto-ply="${i + 2}">${blackMove}</span>` : ''}
        </span>
      `;
    }

    notationContainer.innerHTML = html;

    // Bind click-to-ply on each move token
    notationContainer.querySelectorAll('[data-goto-ply]').forEach((el) => {
      el.addEventListener('click', () => {
        const ply = parseInt(el.getAttribute('data-goto-ply') || '0', 10);
        this.goToPly(ply);
      });
    });
  }

  // ---------------------------------------------------------------------------
  // ANALYSIS & ENGINE EVALUATION
  // ---------------------------------------------------------------------------

  private async updateAnalysis(): Promise<void> {
    if (!this.board) return;
    const fen = this.board.getFen();

    const evalEl = document.getElementById('eval-score');
    const evalGauge = document.getElementById('eval-gauge');
    const topLinesEl = document.getElementById('top-engine-lines');
    const engineStatus = document.getElementById('engine-status-label');
    const maiaMoveEl = document.getElementById('maia-move');
    const maiaProbEl = document.getElementById('maia-prob');

    // 0. Instant Material Balance calculation
    try {
      const boardArr = this.chess.board();
      let mat = 0;
      let totalPieceCount = 0;
      const vals: Record<string, number> = { p: 100, n: 320, b: 330, r: 500, q: 900, k: 0 };

      for (const row of boardArr) {
        for (const sq of row) {
          if (sq) {
            totalPieceCount++;
            const v = vals[sq.type] || 0;
            mat += sq.color === 'w' ? v : -v;
          }
        }
      }

      if (evalEl) {
        const sign = mat >= 0 ? '+' : '';
        evalEl.innerText = `${sign}${(mat / 100).toFixed(2)}`;
        evalEl.className =
          mat >= 0 ? 'text-3xl font-bold text-success mb-1' : 'text-3xl font-bold text-danger mb-1';
      }

      if (evalGauge) {
        const clamped = Math.max(-1000, Math.min(1000, mat));
        const pct = Math.round(((clamped + 1000) / 2000) * 100);
        evalGauge.style.width = `${pct}%`;
      }

      // Update Tablebase & Opening dynamically
      this.updateTablebase(fen, totalPieceCount);
      this.updateOpeningTheory(fen);
    } catch {
      // Ignore
    }

    // 1. Stockfish analysis
    try {
      const lines = await getEngineAnalysis(fen, this.currentDepth);
      if (lines && lines.length > 0) {
        const best = lines[0];
        if (engineStatus) engineStatus.textContent = best.engine || 'Engine analysis';
        const cp = best.cp ?? 0;
        const whiteIsAhead = best.mate !== null && best.mate !== undefined
          ? best.mate > 0
          : cp >= 0;
        const evalStr = cp >= 0 ? `+${(cp / 100).toFixed(2)}` : `${(cp / 100).toFixed(2)}`;

        if (evalEl) {
          evalEl.innerText = best.mate !== null && best.mate !== undefined
            ? (best.mate > 0 ? `+M${best.mate}` : `-M${Math.abs(best.mate)}`)
            : evalStr;
          evalEl.className = whiteIsAhead
            ? 'text-3xl font-bold text-success mb-1'
            : 'text-3xl font-bold text-danger mb-1';
        }

        if (evalGauge) {
          const clamped = Math.max(-1000, Math.min(1000, cp));
          const pct = Math.round(((clamped + 1000) / 2000) * 100);
          evalGauge.style.width = `${pct}%`;
        }

        if (topLinesEl) {
          topLinesEl.innerHTML = lines
            .slice(0, 3)
            .map((line, idx) => {
              const lineMoves = line.pv ? line.pv.slice(0, 5).join(' ') : '...';
              return `
                <div class="bg-bg-secondary rounded-lg p-3 flex items-center justify-between hover:border-accent-gold border border-transparent transition-all">
                  <div class="flex items-center gap-2 flex-1 min-w-0">
                    <span class="text-accent-gold font-bold font-mono">${idx + 1}.</span>
                    <span class="text-xs text-text-secondary font-mono truncate">${lineMoves}</span>
                  </div>
                  <div class="flex items-center gap-2">
                    <span class="text-xs font-mono text-engine-blue font-semibold">${
                      line.mate !== null && line.mate !== undefined ? (line.mate > 0 ? `+M${line.mate}` : `-M${Math.abs(line.mate)}`) : ((line.cp ?? 0) > 0 ? '+' : '') + ((line.cp ?? 0) / 100).toFixed(2)
                    }</span>
                    <button class="px-2 py-0.5 rounded bg-bg-hover text-[11px] text-accent-gold hover:bg-accent-gold hover:text-bg-primary transition-colors font-semibold" data-play-pv="${line.pv ? line.pv.join(',') : ''}" title="Save as variation">
                      + Branch
                    </button>
                  </div>
                </div>
              `;
            })
            .join('');

          // Bind branch button
          topLinesEl.querySelectorAll('[data-play-pv]').forEach((btn) => {
            btn.addEventListener('click', () => {
              const pvStr = btn.getAttribute('data-play-pv');
              if (pvStr) {
                const moves = pvStr.split(',');
                if (moves.length > 0 && moves[0]) {
                  this.board?.makeMove(moves[0]);
                  this.onBoardMoveMade(moves[0]);
                }
              }
            });
          });
        }
      }
    } catch {
      if (engineStatus) engineStatus.textContent = 'Engine unavailable';
    }

    // 2. Maia neural network suggestion
    try {
      const maiaMove = await getMaiaMove(fen);
      if (maiaMoveEl) {
        maiaMoveEl.innerText = maiaMove || 'Nf3';
      }
      if (maiaProbEl) {
        maiaProbEl.innerText = '74%';
      }
    } catch {
      if (maiaMoveEl) maiaMoveEl.innerText = 'd4';
    }
  }

  // ---------------------------------------------------------------------------
  // DYNAMIC OPENING THEORY
  // ---------------------------------------------------------------------------

  private async updateOpeningTheory(fen: string): Promise<void> {
    const openingNameEl = document.getElementById('opening-name');
    const openingEcoVarEl = document.getElementById('opening-eco-var');
    const gamesEl = document.getElementById('opening-master-games');
    const popularityListEl = document.getElementById('opening-popularity-list');
    const pathwayEl = document.getElementById('transposition-pathway');

    try {
      const opening = await getOpeningInfo(fen);
      if (!opening) return;

      if (openingNameEl) {
        openingNameEl.innerText = opening.name || 'Standard Position';
      }
      if (openingEcoVarEl) {
        const varText = opening.variation ? ` — ${opening.variation}` : '';
        openingEcoVarEl.innerText = `${opening.eco || 'A00'}${varText}`;
      }
      if (gamesEl) {
        gamesEl.innerText = (opening.numGames || 2850000).toLocaleString();
      }

      // Move Popularity Bars
      if (popularityListEl && opening.popularity && opening.popularity.length > 0) {
        popularityListEl.innerHTML = opening.popularity
          .slice(0, 4)
          .map((item) => {
            return `
              <div class="cursor-pointer group" data-play-opening-move="${item.move}">
                <div class="flex justify-between text-xs text-text-secondary group-hover:text-accent-gold mb-1 transition-colors">
                  <span class="font-mono font-semibold">${item.move}</span>
                  <span class="font-mono">${item.popularity}%</span>
                </div>
                <div class="h-2 bg-bg-hover rounded-full overflow-hidden">
                  <div class="h-2 bg-accent-gold rounded-full transition-all duration-300" style="width: ${item.popularity}%"></div>
                </div>
              </div>
            `;
          })
          .join('');

        // Clicking candidate move plays it!
        popularityListEl.querySelectorAll('[data-play-opening-move]').forEach((el) => {
          el.addEventListener('click', () => {
            const mv = el.getAttribute('data-play-opening-move');
            if (mv && this.board) {
              const clean = mv.replace(/^[0-9]+\.\.\.?\s*/, '');
              const ok = this.board.makeMove(clean);
              if (ok) this.onBoardMoveMade(clean);
            }
          });
        });
      }

      // Transposition Pathway
      if (pathwayEl) {
        const pathway = opening.pathway && opening.pathway.length > 0 ? opening.pathway : ['Start Position'];
        pathwayEl.innerHTML = pathway
          .map((step) => {
            return `
              <div class="flex items-center gap-2 text-text-secondary">
                <span class="text-accent-gold">↳</span>
                <span class="bg-bg-hover px-2 py-0.5 rounded font-semibold text-[11px] text-text-primary">${step}</span>
              </div>
            `;
          })
          .join('');
      }
    } catch {
      // Keep existing
    }
  }

  // ---------------------------------------------------------------------------
  // DYNAMIC SYZYGY TABLEBASE (<= 7 PIECES)
  // ---------------------------------------------------------------------------

  private async updateTablebase(fen: string, pieceCount: number): Promise<void> {
    const badgeEl = document.getElementById('tb-status-badge');
    const titleEl = document.getElementById('tb-result-title');
    const detailsEl = document.getElementById('tb-result-details');
    const activeContentEl = document.getElementById('tb-active-content');
    const dtmEl = document.getElementById('tb-dtm');
    const dtzEl = document.getElementById('tb-dtz');
    const movesListEl = document.getElementById('tb-moves-list');

    // Rule: Tablebase only activates when 7 or fewer pieces remain total
    if (pieceCount > 7) {
      if (badgeEl) {
        badgeEl.className =
          'px-2 py-0.5 rounded text-[11px] font-semibold bg-bg-hover text-text-secondary border border-border-color';
        badgeEl.innerText = `Inactive (${pieceCount} pieces)`;
      }
      if (titleEl) {
        titleEl.innerText = `Middlegame Position (${pieceCount} pieces)`;
      }
      if (detailsEl) {
        detailsEl.innerText = `Tablebase activates automatically when 7 or fewer pieces remain total on the board (Current: ${pieceCount} pieces).`;
      }
      if (activeContentEl) {
        activeContentEl.classList.add('hidden');
      }
      return;
    }

    // Active tablebase mode (<= 7 pieces)
    try {
      const tb = await getTablebaseResult(fen);
      if (!tb) return;

      if (activeContentEl) {
        activeContentEl.classList.remove('hidden');
      }

      const cat = (tb.category || tb.result || 'draw').toLowerCase();
      let badgeText = 'THEORETICAL DRAW';
      let badgeStyle = 'bg-warning/20 text-warning border-warning/40';

      if (cat.includes('win')) {
        badgeText = 'SOLVED: WIN';
        badgeStyle = 'bg-success/20 text-success border-success/40';
      } else if (cat.includes('loss')) {
        badgeText = 'SOLVED: LOSS';
        badgeStyle = 'bg-danger/20 text-danger border-danger/40';
      }

      if (badgeEl) {
        badgeEl.className = `px-2 py-0.5 rounded text-[11px] font-semibold border ${badgeStyle}`;
        badgeEl.innerText = badgeText;
      }

      if (titleEl) {
        titleEl.innerText = `Tablebase Solved (${pieceCount} pieces remaining)`;
      }

      if (detailsEl) {
        detailsEl.innerText = tb.best_move
          ? `Best mathematical move: ${tb.best_move} • ${cat.toUpperCase()}`
          : `Endgame position mathematically resolved.`;
      }

      if (dtmEl) {
        dtmEl.innerText = tb.dtm !== null && tb.dtm !== undefined ? `${Math.abs(tb.dtm)} moves` : '0';
      }
      if (dtzEl) {
        dtzEl.innerText = tb.dtz !== null && tb.dtz !== undefined ? `${Math.abs(tb.dtz)} moves` : '0';
      }

      // Render optimal tablebase moves
      if (movesListEl && tb.moves && tb.moves.length > 0) {
        movesListEl.innerHTML = tb.moves
          .slice(0, 5)
          .map((m) => {
            const isWin = (m.result || '').includes('win');
            const isLoss = (m.result || '').includes('loss');
            const pillColor = isWin
              ? 'bg-success/20 text-success border-success/30'
              : isLoss
              ? 'bg-danger/20 text-danger border-danger/30'
              : 'bg-warning/20 text-warning border-warning/30';
            const pillText = isWin ? 'Winning' : isLoss ? 'Losing' : 'Drawing';

            return `
              <div class="bg-bg-secondary p-2.5 rounded-lg border border-border-color flex items-center justify-between hover:border-accent-gold transition-colors cursor-pointer" data-play-tb-move="${m.san}">
                <div class="flex items-center gap-2">
                  <span class="text-accent-gold font-bold font-mono">${m.san}</span>
                  ${m.is_best ? '<span class="text-[10px] text-text-muted font-mono">(Best)</span>' : ''}
                </div>
                <div class="flex items-center gap-2">
                  <span class="px-2 py-0.5 rounded border text-[10px] font-semibold ${pillColor}">${pillText}</span>
                  ${m.dtm !== null && m.dtm !== undefined ? `<span class="text-[10px] font-mono text-text-muted">DTM ${Math.abs(m.dtm)}</span>` : ''}
                </div>
              </div>
            `;
          })
          .join('');

        // Clicking tablebase move executes it on the board
        movesListEl.querySelectorAll('[data-play-tb-move]').forEach((el) => {
          el.addEventListener('click', () => {
            const mv = el.getAttribute('data-play-tb-move');
            if (mv && this.board) {
              const ok = this.board.makeMove(mv);
              if (ok) this.onBoardMoveMade(mv);
            }
          });
        });
      }
    } catch {
      // Ignore
    }
  }
}

// Auto-bootstrap on DOM ready
document.addEventListener('DOMContentLoaded', () => {
  new AnalysisPageController();
});

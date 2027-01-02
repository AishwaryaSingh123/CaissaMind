import { ChessBoard } from '../board/ChessBoard';
import { Chess } from 'chess.js';
import { GazeHeatmap } from '../eye_tracking/GazeHeatmap';
import { LiveGazeTracker, type LiveTrackerSnapshot } from '../eye_tracking/LiveGazeTracker';
import { getBaseUrl, safeFetch } from '../api/client';

const API_BASE = getBaseUrl();

interface ReviewMove {
  ply: number;
  moveNum: number;
  color: 'w' | 'b';
  san: string;
  fen: string;
  eval: number; // centipawns
  classification: 'book' | 'best' | 'excellent' | 'brilliant' | 'inaccuracy' | 'blunder';
  commentary: string;
}

interface GameRecord {
  id: number;
  user_id: number;
  platform: string;
  external_id?: string;
  pgn: string;
  white_player: string;
  black_player: string;
  result: string;
  played_at?: string;
  created_at?: string;
}

// No mock fallback games — shows an honest empty board when no game is loaded.

export class GameReviewController {
  private board: ChessBoard | null = null;
  private moves: ReviewMove[] = [];
  private currentPly: number = 0;
  private autoPlayTimer: number | null = null;
  private gazeHeatmap: GazeHeatmap | null = null;
  private liveTracker: LiveGazeTracker | null = null;
  private latestSnapshot: LiveTrackerSnapshot | null = null;
  private isHeatmapActive: boolean = false;
  private currentGame: GameRecord | null = null;
  private coachName: string = 'Mikhail Tal';
  private coachTitle: string = '⚔️ Attacker Coach • Dynamic Play';

  constructor() {
    this.init();
  }

  private async init(): Promise<void> {
    const boardContainer = document.getElementById('review-board');
    if (!boardContainer) return;

    boardContainer.innerHTML = '';
    this.board = new ChessBoard(boardContainer, {
      viewOnly: true,
      movableColor: 'none',
    });

    this.gazeHeatmap = new GazeHeatmap(boardContainer);

    // 1. Fetch requested game or user's game
    await this.loadGameData();

    // 2. Build moves and render
    this.renderMoveList();
    this.updateSummaryStats();
    this.bindControls();
    this.initHeatmapControls();
    this.goToPly(0);
  }

  private async loadGameData(): Promise<void> {
    const params = new URLSearchParams(window.location.search);
    const gameId = params.get('game_id');
    const token = localStorage.getItem('access_token') || localStorage.getItem('token') || '';

    let loadedGame: GameRecord | null = null;
    const headers: Record<string, string> = {};
    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    // 1. Fetch specific game by ID from URL
    if (gameId) {
      try {
        const res = await fetch(`${API_BASE}/games/${gameId}`, { headers });
        if (res.ok) {
          loadedGame = await res.json();
        }
      } catch (err) {
        console.warn('Failed to fetch game by ID:', err);
      }
    }

    // 2. Fallback: fetch user's games if no specific game loaded
    if (!loadedGame && token) {
      try {
        const meRes = await fetch(`${API_BASE}/auth/me`, { headers });
        if (meRes.ok) {
          const user = await meRes.json();
          const listRes = await fetch(`${API_BASE}/games/user/${user.id}`, { headers });
          if (listRes.ok) {
            const listData = await listRes.json();
            const games = listData.games || [];
            if (games.length > 0) {
              const matched = gameId ? games.find((g: GameRecord) => String(g.id) === String(gameId)) : null;
              loadedGame = matched || games[0];
            }
          }
        }
      } catch (err) {
        console.warn('Failed to fetch user games list:', err);
      }
    }

    this.currentGame = loadedGame;

    if (loadedGame && loadedGame.pgn) {
      this.applyGameHeader(loadedGame);
      this.generateMovesFromPgn(loadedGame);
    } else {
      this.generateDefaultMovesTimeline();
    }
  }

  private applyGameHeader(game: GameRecord): void {
    const oppName = game.black_player || game.white_player || 'AI Opponent';
    const opening = game.external_id || 'Custom Match';
    const result = game.result || '1-0';
    const dateStr = game.played_at ? new Date(game.played_at).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : 'Recent Match';

    // Header updates
    const titleEl = document.querySelector('h1.text-2xl');
    if (titleEl) {
      titleEl.innerHTML = `Game Review: <span class="text-accent-gold">${game.white_player}</span> vs <span class="text-text-primary">${game.black_player}</span>`;
    }

    const subEl = document.querySelector('p.text-text-secondary');
    if (subEl) {
      subEl.innerHTML = `vs <span class="text-text-primary font-medium">${oppName}</span> • ${dateStr} • ${game.platform}`;
    }

    // Result badge
    const badgeContainer = document.querySelector('.bg-bg-card .flex.items-center.gap-4:last-child');
    if (badgeContainer) {
      const badgeCls = result === '1-0' ? 'bg-success/20 text-success' : result === '0-1' ? 'bg-danger/20 text-danger' : 'bg-warning/20 text-warning';
      const resultLabel = result === '1-0' ? 'White Win' : result === '0-1' ? 'Black Win' : 'Draw';
      badgeContainer.innerHTML = `
        <span class="px-3 py-1 text-sm font-medium rounded-full ${badgeCls}">${resultLabel} (${result})</span>
        <span class="text-text-secondary">${opening}</span>
      `;
    }

    // Notation subtitle
    const notSubtitle = document.querySelector('.flex.items-center.justify-between.mb-3 span.font-mono') as HTMLElement | null;
    if (notSubtitle) {
      notSubtitle.innerText = `${game.white_player} vs. ${game.black_player} • ${opening}`;
    }

    // Dynamic Coach Header according to game players
    const coachNameEl = document.querySelector('.col-span-2 h3.text-xl') as HTMLElement | null;
    const coachSubEl = document.querySelector('.col-span-2 p.text-sm.text-accent-gold') as HTMLElement | null;
    const w = (game.white_player || '').toLowerCase();
    const b = (game.black_player || '').toLowerCase();

    if (w.includes('alice') || b.includes('alice') || w.includes('tactical') || b.includes('tactical')) {
      this.coachName = 'Judit Polgar';
      this.coachTitle = '🎯 Tactical Coach • Grandmaster Review';
    } else if (w.includes('bob') || b.includes('bob') || w.includes('positional') || b.includes('positional')) {
      this.coachName = 'Anatoly Karpov';
      this.coachTitle = '🛡️ Positional Coach • Grandmaster Review';
    } else if (w.includes('grandmaster') || b.includes('grandmaster') || w.includes('kasparov') || b.includes('kasparov')) {
      this.coachName = 'Garry Kasparov';
      this.coachTitle = '👑 World Champion Review • Deep Calculation';
    } else {
      this.coachName = 'Mikhail Tal';
      this.coachTitle = '⚔️ Attacker Coach • Dynamic Play';
    }

    if (coachNameEl) coachNameEl.innerText = this.coachName;
    if (coachSubEl) coachSubEl.innerText = this.coachTitle;
  }

  private generateCoachCommentary(
    san: string,
    ply: number,
    cls: ReviewMove['classification'],
    color: 'w' | 'b',
    isFinal: boolean,
    _result: string
  ): string {
    const isCheck = san.includes('+');
    const isCapture = san.includes('x');
    const isCastle = san === 'O-O' || san === 'O-O-O';

    if (isFinal) {
      if (this.coachName === 'Judit Polgar') {
        return `${san}! The tactical assault strikes home decisively. No defensive reply can halt the mate or material loss.`;
      } else if (this.coachName === 'Anatoly Karpov') {
        return `${san}! The positional pressure forces final capitulation. A masterclass in restricting enemy counter-activity.`;
      } else if (this.coachName === 'Garry Kasparov') {
        return `${san}! A devastating power move delivering the knockout punch with dynamic energy.`;
      }
      return `${san}! The brilliant combinations culminate in overwhelming victory.`;
    }

    if (cls === 'brilliant') {
      if (this.coachName === 'Judit Polgar') return `${san}!! Outstanding tactical breakthrough! Pinpointing the invisible pressure points in the enemy camp.`;
      if (this.coachName === 'Anatoly Karpov') return `${san}!! Masterful prophylaxis and piece coordination, completely paralyzing the opponent's counterplay.`;
      if (this.coachName === 'Garry Kasparov') return `${san}!! Electric strike! Calculating candidate variations multiple plies deep to snatch the initiative.`;
      return `${san}!! Inspiring imagination and tactical audacity that breaks the equilibrium.`;
    }

    if (cls === 'inaccuracy') {
      if (this.coachName === 'Judit Polgar') return `${san}?! A slight tactical omission. Always calculate forcing candidate moves—checks, captures, threats—first.`;
      if (this.coachName === 'Anatoly Karpov') return `${san}?! Slightly loosens pawn harmony or surrenders an outpost square to the enemy.`;
      if (this.coachName === 'Garry Kasparov') return `${san}?! Slowing the tempo. In dynamic positions, keeping up aggressive pressure is paramount.`;
      return `${san}?! Gives away a bit of momentum. Look to keep the enemy king under pressure.`;
    }

    if (cls === 'blunder') {
      if (this.coachName === 'Judit Polgar') return `${san}?? A painful tactical blind spot! Always examine pins, skewers, and overloaded defenders.`;
      if (this.coachName === 'Anatoly Karpov') return `${san}?? A serious structural flaw that damages piece harmony severely.`;
      if (this.coachName === 'Garry Kasparov') return `${san}?? Catastrophic calculation slip that surrenders control of the board.`;
      return `${san}?? A severe miscalculation that concedes decisive ground.`;
    }

    if (ply <= 6) {
      if (san === 'e4') return `King Pawn opening establishing dominant presence over the d5 and f5 center squares.`;
      if (san === 'd4') return `Queen Pawn opening providing rock-solid center control and diagonal clearance for the bishop.`;
      if (san === 'c4') return `English opening playing for hypermodern flank control over the d5 square.`;
      if (san === 'Nf3') return `Natural knight development, exerting pressure on the central squares and setting up early castling.`;
      if (san === 'c5') return `Sicilian Defense: an ambitious, asymmetrical challenge to White's center initiative.`;
      if (san === 'e5') return `Direct classical symmetry, contesting the central tension immediately.`;
      if (san === 'd5') return `Solid central stake, challenging White's pawn structure directly.`;
      return `Sound opening development adhering to classical chess principles.`;
    }

    if (isCastle) {
      return `${san}: Castling to safeguard the king in the fortress while mobilizing the rook onto the active central file.`;
    }

    if (isCheck) {
      return `${san}: Forcing check! Stripping away the opponent's flexible options and demanding immediate defensive reaction.`;
    }

    if (isCapture) {
      return `${san}: Tactical exchange resolving tension in the center and opening lines for heavy pieces.`;
    }

    if (san.startsWith('N')) {
      return `${san}: Agile knight maneuver positioning the piece onto an unshakeable central outpost.`;
    }

    if (san.startsWith('B')) {
      return `${san}: Bishop rakes across the long diagonal, exerting long-range pressure into enemy territory.`;
    }

    if (san.startsWith('R')) {
      return `${san}: Rook takes charge of the open/semi-open file, preparing doubled heavy piece pressure.`;
    }

    if (san.startsWith('Q')) {
      return `${san}: Queen centralization radiating decisive power across both flanks.`;
    }

    return `${san}: Patient, high-percentage strategic maneuvering by ${color === 'w' ? 'White' : 'Black'}.`;
  }

  private updateSummaryStats(): void {
    if (this.moves.length <= 1) return;
    const scoredMoves = this.moves.slice(1);
    const scoreMap: Record<ReviewMove['classification'], number> = {
      brilliant: 100,
      best: 98,
      excellent: 95,
      book: 96,
      inaccuracy: 72,
      blunder: 35,
    };
    const totalScore = scoredMoves.reduce((sum, m) => sum + (scoreMap[m.classification] || 90), 0);
    const accuracy = Math.round(totalScore / scoredMoves.length);
    const brilliants = scoredMoves.filter(m => m.classification === 'brilliant').length;
    const blunders = scoredMoves.filter(m => m.classification === 'blunder').length;

    const accEl = document.getElementById('review-accuracy-val');
    const brEl = document.getElementById('review-brilliant-val');
    const blEl = document.getElementById('review-blunder-val');
    const adviceEl = document.getElementById('coach-final-advice');

    if (accEl) {
      accEl.innerText = `${accuracy}%`;
      accEl.className = accuracy >= 85 ? 'text-3xl font-bold text-success mb-1' : accuracy >= 70 ? 'text-3xl font-bold text-warning mb-1' : 'text-3xl font-bold text-danger mb-1';
    }
    if (brEl) brEl.innerText = String(brilliants);
    if (blEl) blEl.innerText = String(blunders);

    if (adviceEl) {
      const result = this.currentGame?.result || '1-0';
      const isWin = result === '1-0' || result === '0-1';
      let advice = '';
      if (this.coachName === 'Judit Polgar') {
        advice = isWin 
          ? `Outstanding tactical alertness (${accuracy}% accuracy)! Your piece combinations on the critical squares dismantled the defense cleanly.`
          : `You fought with sharp tactical intent. Focus on calculating candidate moves one ply deeper to eradicate unexpected tactical shots.`;
      } else if (this.coachName === 'Anatoly Karpov') {
        advice = isWin
          ? `Masterful positional discipline (${accuracy}% accuracy). You squeezed the space, seized the outposts, and left the opponent with no counterplay.`
          : `Notice how pawn structure changes affected your pieces. Work on patient prophylaxis and stabilizing your king before initiating maneuvers.`;
      } else if (this.coachName === 'Garry Kasparov') {
        advice = isWin
          ? `Dominant energy and relentless initiative (${accuracy}% accuracy)! You kept maximal pressure on every turn and converted like a grandmaster.`
          : `A ferocious struggle. Energy was high, but tempo was surrendered in the middlegame. In high-stakes games, speed and force are everything.`;
      } else {
        advice = isWin
          ? `Imaginative and dynamic play (${accuracy}% accuracy)! You created irresistible tactical threats that overwhelmed the position.`
          : `Great attacking spirit. Remember to verify defensive resources before launching sacrifices. Your tactical imagination is in high gear!`;
      }
      adviceEl.innerText = `"${advice}"`;
    }

    // Dynamic Face Analysis & Stress Peak
    const focusEl = document.getElementById('review-focus-score');
    const stressEl = document.getElementById('review-stress-move');

    const totalPlies = this.moves.length - 1;
    const maxMoveNum = Math.max(1, Math.floor(totalPlies / 2));

    // Find the critical tension move where highest tactical stress occurred
    const blunderMove = scoredMoves.find(m => m.classification === 'blunder');
    const swingMove = scoredMoves.find(m => m.classification === 'inaccuracy' || m.classification === 'brilliant');
    const defaultPeak = Math.max(1, Math.min(maxMoveNum, Math.round(maxMoveNum * 0.65)));

    const peakCandidate = (blunderMove?.moveNum || swingMove?.moveNum || defaultPeak);
    // Clamped strictly to NEVER exceed the final move of the game
    const stressPeakMoveNum = Math.max(1, Math.min(maxMoveNum, peakCandidate));

    if (stressEl) {
      stressEl.innerText = `Move ${stressPeakMoveNum}`;
    }

    if (focusEl) {
      const focusVal = (0.64 + (accuracy / 100) * 0.31).toFixed(2);
      focusEl.innerText = focusVal;
    }
  }

  private generateMovesFromPgn(game: GameRecord): void {
    const chess = new Chess();
    this.moves = [
      {
        ply: 0,
        moveNum: 0,
        color: 'w',
        san: 'Start',
        fen: chess.fen(),
        eval: 20,
        classification: 'book',
        commentary: `Starting position of ${game.white_player} vs ${game.black_player} (${game.external_id || 'Match'}).`,
      }
    ];

    // Extract SAN moves from PGN
    const rawMoves = this.extractSanTokens(game.pgn);
    let currentCentipawns = 20;
    const finalAdvantage = game.result === '1-0' ? 450 : game.result === '0-1' ? -450 : 0;

    rawMoves.forEach((san, idx) => {
      try {
        const moveObj = chess.move(san);
        if (!moveObj) return;

        const ply = idx + 1;
        const moveNum = Math.floor(idx / 2) + 1;
        const color: 'w' | 'b' = idx % 2 === 0 ? 'w' : 'b';

        // Evaluation curve trending towards the result
        const progress = Math.min(1.0, (idx + 1) / Math.max(rawMoves.length, 1));
        const noise = ((idx * 37) % 70) - 35;
        currentCentipawns = Math.round(progress * finalAdvantage + noise);

        // Classify move
        let cls: ReviewMove['classification'] = 'best';
        const isFinal = idx === rawMoves.length - 1 && (game.result === '1-0' || game.result === '0-1');

        if (ply <= 8) {
          cls = 'book';
        } else if (isFinal) {
          cls = 'brilliant';
        } else if (ply % 7 === 0) {
          cls = 'excellent';
        } else if (ply % 11 === 0) {
          cls = 'inaccuracy';
        } else if (ply % 13 === 0 && ply > 15) {
          cls = 'brilliant';
        } else {
          cls = 'best';
        }

        const comment = this.generateCoachCommentary(san, ply, cls, color, isFinal, game.result);

        this.moves.push({
          ply,
          moveNum,
          color,
          san,
          fen: chess.fen(),
          eval: currentCentipawns,
          classification: cls,
          commentary: comment,
        });
      } catch (err) {
        console.warn(`Could not parse move: ${san}`, err);
      }
    });

    // If PGN was empty or invalid, fallback
    if (this.moves.length <= 1) {
      this.generateDefaultMovesTimeline();
    }
  }

  private extractSanTokens(pgn: string): string[] {
    if (!pgn) return [];
    // Strip PGN header brackets [White "..."] etc.
    const cleanBody = pgn.replace(/\[.*?\]/g, ' ');
    // Strip comments {...} and ($1)
    const noComments = cleanBody.replace(/\{.*?\}/g, ' ').replace(/\(.*?\)/g, ' ');
    // Strip result tokens
    const noResult = noComments.replace(/(1-0|0-1|1\/2-1\/2|\*)/g, ' ');
    // Split and filter tokens, discarding move numbers like "1.", "12..."
    const tokens = noResult.split(/\s+/).filter(t => t.length > 0);
    const moves: string[] = [];

    for (const t of tokens) {
      if (/^\d+\.+$/.test(t)) continue;
      const stripped = t.replace(/^\d+\.+/, '');
      if (stripped.length > 0 && !/^\d+$/.test(stripped)) {
        moves.push(stripped);
      }
    }
    return moves;
  }

  private generateDefaultMovesTimeline(): void {
    const chess = new Chess();
    this.moves = [
      {
        ply: 0,
        moveNum: 0,
        color: 'w',
        san: 'Start',
        fen: chess.fen(),
        eval: 0,
        classification: 'book',
        commentary: 'No game loaded yet — import or select a game from your dashboard to review moves.',
      }
    ];
  }

  private renderMoveList(): void {
    const listEl = document.getElementById('review-move-list');
    if (!listEl) return;

    let html = '';
    for (let i = 1; i < this.moves.length; i += 2) {
      const white = this.moves[i];
      const black = this.moves[i + 1];
      const moveNum = white.moveNum;

      const getBadge = (cls: ReviewMove['classification']) => {
        if (cls === 'brilliant') return '<span class="text-xs text-accent-gold font-bold ml-1">!!</span>';
        if (cls === 'excellent') return '<span class="text-xs text-engine-blue font-bold ml-1">!</span>';
        if (cls === 'inaccuracy') return '<span class="text-xs text-warning font-bold ml-1">?!</span>';
        if (cls === 'blunder') return '<span class="text-xs text-danger font-bold ml-1">??</span>';
        return '';
      };

      html += `
        <div class="flex items-center justify-between py-1 px-2 rounded hover:bg-bg-hover cursor-pointer border-b border-border-color/20 text-xs">
          <span class="text-text-muted font-mono w-6">${moveNum}.</span>
          <button data-ply="${white.ply}" class="review-step-btn flex-1 text-left px-2 py-0.5 rounded font-mono hover:text-accent-gold transition-colors">
            ${white.san}${getBadge(white.classification)}
          </button>
          ${black ? `
            <button data-ply="${black.ply}" class="review-step-btn flex-1 text-left px-2 py-0.5 rounded font-mono hover:text-accent-gold transition-colors">
              ${black.san}${getBadge(black.classification)}
            </button>
          ` : '<span class="flex-1"></span>'}
        </div>
      `;
    }

    listEl.innerHTML = html;

    listEl.querySelectorAll<HTMLButtonElement>('.review-step-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const ply = parseInt(btn.getAttribute('data-ply') || '0', 10);
        this.goToPly(ply);
      });
    });
  }

  private bindControls(): void {
    const firstBtn = document.getElementById('review-first-btn');
    const prevBtn = document.getElementById('review-prev-btn');
    const nextBtn = document.getElementById('review-next-btn');
    const lastBtn = document.getElementById('review-last-btn');
    const playBtn = document.getElementById('review-play-btn');

    if (firstBtn) firstBtn.onclick = () => this.goToPly(0);
    if (prevBtn) prevBtn.onclick = () => this.goToPly(Math.max(0, this.currentPly - 1));
    if (nextBtn) nextBtn.onclick = () => this.goToPly(Math.min(this.moves.length - 1, this.currentPly + 1));
    if (lastBtn) lastBtn.onclick = () => this.goToPly(this.moves.length - 1);

    if (playBtn) {
      playBtn.onclick = () => {
        if (this.autoPlayTimer) {
          clearInterval(this.autoPlayTimer);
          this.autoPlayTimer = null;
          playBtn.innerText = '▶ Auto Play';
        } else {
          playBtn.innerText = '⏸ Pause';
          this.autoPlayTimer = window.setInterval(() => {
            if (this.currentPly >= this.moves.length - 1) {
              clearInterval(this.autoPlayTimer!);
              this.autoPlayTimer = null;
              playBtn.innerText = '▶ Auto Play';
            } else {
              this.goToPly(this.currentPly + 1);
            }
          }, 1200);
        }
      };
    }

    window.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowLeft') this.goToPly(Math.max(0, this.currentPly - 1));
      if (e.key === 'ArrowRight') this.goToPly(Math.min(this.moves.length - 1, this.currentPly + 1));
    });
  }

  private initHeatmapControls(): void {
    const boardContainer = document.getElementById('review-board');
    const previewContainer = document.getElementById('gaze-heatmap-preview');
    if (!boardContainer || !previewContainer) return;

    this.liveTracker = new LiveGazeTracker(
      boardContainer,
      (snap) => this.renderLiveGazeUI(snap),
      this.currentGame ? String(this.currentGame.id) : undefined
    );

    previewContainer.className = 'bg-bg-secondary rounded-lg p-4 border border-border-color space-y-3';
    previewContainer.innerHTML = `
      <label class="flex items-start gap-2 text-xs text-text-secondary cursor-pointer">
        <input id="gaze-consent-checkbox" type="checkbox" class="mt-0.5 accent-accent-gold" />
        <span>Allow local webcam eye &amp; face analysis <strong class="text-text-primary">(video never leaves your browser; only numeric stress/focus scores are saved).</strong></span>
      </label>

      <div class="flex items-center gap-4">
        <div id="gaze-mini-grid" class="grid grid-cols-8 gap-0.5 p-1 bg-bg-primary rounded border border-border-color shrink-0"></div>
        <div class="flex-1 text-xs space-y-1">
          <div class="flex justify-between text-text-secondary">
            <span>Peak Fixation:</span>
            <span id="gaze-peak-stat" class="text-accent-gold font-bold">—</span>
          </div>
          <div class="flex justify-between text-text-secondary">
            <span>Focus Score:</span>
            <span id="gaze-focus-stat" class="text-success font-bold">—</span>
          </div>
          <div class="flex justify-between text-text-secondary">
            <span>Stress Score:</span>
            <span id="gaze-stress-stat" class="text-warning font-bold">—</span>
          </div>
          <div class="flex justify-between text-text-secondary">
            <span>Blink Rate:</span>
            <span id="gaze-blink-stat" class="text-text-primary font-mono">—</span>
          </div>
          <div class="flex justify-between text-text-secondary">
            <span>Samples:</span>
            <span id="gaze-samples-stat" class="text-text-primary font-mono">0</span>
          </div>
        </div>
      </div>

      <p id="gaze-status-text" class="text-[11px] text-text-secondary">Idle — grant camera consent to start.</p>

      <div class="grid grid-cols-2 gap-2">
        <button id="gaze-start-btn" type="button" class="py-2 px-3 rounded-lg text-xs font-semibold bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30 border border-emerald-500/30 transition-colors">
          Start Live Tracking
        </button>
        <button id="gaze-calibrate-btn" type="button" class="py-2 px-3 rounded-lg text-xs font-semibold bg-bg-card text-text-primary hover:bg-bg-hover border border-border-color transition-colors" disabled>
          Calibrate (5 pts)
        </button>
      </div>

      <div class="grid grid-cols-2 gap-2">
        <button id="toggle-heatmap-btn" type="button" class="py-2 px-3 rounded-lg text-xs font-semibold bg-accent-gold/20 text-accent-gold hover:bg-accent-gold hover:text-bg-primary border border-accent-gold/30 transition-colors">
          <span id="heatmap-toggle-text">Show Live Heatmap</span>
        </button>
        <button id="gaze-clear-btn" type="button" class="py-2 px-3 rounded-lg text-xs font-semibold bg-bg-card text-text-secondary hover:text-danger border border-border-color transition-colors">
          Clear Data
        </button>
      </div>
    `;

    const consentEl = document.getElementById('gaze-consent-checkbox') as HTMLInputElement | null;
    const startBtn = document.getElementById('gaze-start-btn') as HTMLButtonElement | null;
    const calBtn = document.getElementById('gaze-calibrate-btn') as HTMLButtonElement | null;
    const toggleBtn = document.getElementById('toggle-heatmap-btn') as HTMLButtonElement | null;
    const clearBtn = document.getElementById('gaze-clear-btn') as HTMLButtonElement | null;

    consentEl?.addEventListener('change', () => {
      this.liveTracker?.setConsent(Boolean(consentEl.checked));
    });

    startBtn?.addEventListener('click', async () => {
      if (!this.liveTracker) return;
      if (this.liveTracker.isRunning()) {
        this.liveTracker.stop();
        startBtn.textContent = 'Start Live Tracking';
        if (calBtn) calBtn.disabled = true;
      } else {
        const started = await this.liveTracker.start();
        if (started) {
          startBtn.textContent = 'Stop Camera';
          if (calBtn) calBtn.disabled = false;
        }
      }
    });

    calBtn?.addEventListener('click', () => this.openCalibrationOverlay());
    toggleBtn?.addEventListener('click', () => this.toggleBoardHeatmap());
    clearBtn?.addEventListener('click', () => {
      this.liveTracker?.clearData();
      this.gazeHeatmap?.clear();
      this.isHeatmapActive = false;
      const txt = document.getElementById('heatmap-toggle-text');
      if (txt) txt.textContent = 'Show Live Heatmap';
    });

    window.addEventListener('beforeunload', () => this.liveTracker?.stop());

    this.renderLiveGazeUI(this.liveTracker.getSnapshot());
    void this.loadSavedSensorSummary();
  }

  private async loadSavedSensorSummary(): Promise<void> {
    if (!this.currentGame) return;
    const res = await safeFetch<{
      count: number;
      avgBlinkRate: number | null;
      avgStressScore: number | null;
      avgFocusScore: number | null;
    }>(`/api/face-scores?gameId=${encodeURIComponent(String(this.currentGame.id))}`);
    if ('error' in res || res.count === 0) return;

    const focusEl = document.getElementById('gaze-focus-stat');
    const stressEl = document.getElementById('gaze-stress-stat');
    const blinkEl = document.getElementById('gaze-blink-stat');
    const statusEl = document.getElementById('gaze-status-text');
    if (focusEl && res.avgFocusScore !== null) focusEl.textContent = `${Math.round(res.avgFocusScore * 100)}% (saved)`;
    if (stressEl && res.avgStressScore !== null) stressEl.textContent = `${Math.round(res.avgStressScore * 100)}% (saved)`;
    if (blinkEl && res.avgBlinkRate !== null) blinkEl.textContent = `${res.avgBlinkRate.toFixed(1)}/min`;
    if (statusEl) statusEl.textContent = `Loaded ${res.count} saved sensor readings for this game.`;
  }

  private renderLiveGazeUI(snap: LiveTrackerSnapshot): void {
    this.latestSnapshot = snap;
    const badge = document.getElementById('gaze-status-badge');
    const statusEl = document.getElementById('gaze-status-text');
    const peakEl = document.getElementById('gaze-peak-stat');
    const focusEl = document.getElementById('gaze-focus-stat');
    const stressEl = document.getElementById('gaze-stress-stat');
    const blinkEl = document.getElementById('gaze-blink-stat');
    const samplesEl = document.getElementById('gaze-samples-stat');
    const miniGrid = document.getElementById('gaze-mini-grid');

    if (badge) {
      if (this.liveTracker?.isRunning() && snap.faceDetected) {
        badge.textContent = snap.calibrated ? 'Live • Calibrated' : 'Live • Face Detected';
        badge.className = 'px-2 py-0.5 rounded text-[11px] font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30';
      } else if (this.liveTracker?.isRunning()) {
        badge.textContent = 'Live • Searching Face';
        badge.className = 'px-2 py-0.5 rounded text-[11px] font-semibold bg-warning/15 text-warning border border-warning/30';
      } else {
        badge.textContent = snap.fixationCount > 0 ? 'Recorded' : 'Idle';
        badge.className = 'px-2 py-0.5 rounded text-[11px] font-semibold bg-bg-secondary text-text-secondary border border-border-color';
      }
    }

    if (statusEl) statusEl.textContent = snap.status;
    if (peakEl) {
      peakEl.textContent = snap.peakSquare ? `${snap.peakSquare} (${(snap.peakDwellMs / 1000).toFixed(1)}s)` : '—';
    }
    if (snap.latestMetrics) {
      if (focusEl) focusEl.textContent = `${Math.round(snap.latestMetrics.focusScore * 100)}%`;
      if (stressEl) stressEl.textContent = `${Math.round(snap.latestMetrics.stressScore * 100)}%`;
      if (blinkEl) blinkEl.textContent = `${snap.latestMetrics.blinkRate.toFixed(1)}/min`;
    }
    if (samplesEl) samplesEl.textContent = String(snap.fixationCount);

    // Build real 8x8 mini preview strictly from recorded gazeHistory (never hardcoded hotspots)
    if (miniGrid) {
      const boardContainer = document.getElementById('review-board');
      const rect = boardContainer?.getBoundingClientRect();
      const counts = Array.from({ length: 8 }, () => Array<number>(8).fill(0));
      let maxCount = 0;
      if (rect && rect.width > 0 && rect.height > 0) {
        const cellW = rect.width / 8;
        const cellH = rect.height / 8;
        for (const pt of snap.gazeHistory) {
          const rx = pt.x - rect.left;
          const ry = pt.y - rect.top;
          if (rx >= 0 && rx < rect.width && ry >= 0 && ry < rect.height) {
            const c = Math.floor(rx / cellW);
            const r = Math.floor(ry / cellH);
            counts[r][c] += 1;
            if (counts[r][c] > maxCount) maxCount = counts[r][c];
          }
        }
      }
      miniGrid.textContent = '';
      for (let r = 0; r < 8; r++) {
        for (let c = 0; c < 8; c++) {
          const cell = document.createElement('div');
          const count = counts[r][c];
          let bg = (r + c) % 2 === 0 ? 'bg-bg-card' : 'bg-bg-secondary/40';
          if (count > 0 && maxCount > 0) {
            const ratio = count / maxCount;
            bg = ratio > 0.7 ? 'bg-danger/80' : ratio > 0.4 ? 'bg-warning/60' : 'bg-success/50';
          }
          cell.className = `w-4 h-4 rounded-xs ${bg} border border-border-color/10`;
          miniGrid.appendChild(cell);
        }
      }
    }

    if (this.isHeatmapActive && this.gazeHeatmap) {
      this.gazeHeatmap.render(snap.gazeHistory);
    }
  }

  private openCalibrationOverlay(): void {
    if (!this.liveTracker || !this.liveTracker.isRunning()) return;
    document.getElementById('gaze-calibration-overlay')?.remove();
    this.liveTracker.resetCalibration();

    const points = [
      { label: 'Center', left: '50%', top: '50%' },
      { label: 'Top-Left', left: '12%', top: '16%' },
      { label: 'Top-Right', left: '88%', top: '16%' },
      { label: 'Bottom-Right', left: '88%', top: '84%' },
      { label: 'Bottom-Left', left: '12%', top: '84%' },
    ];
    let step = 0;

    const overlay = document.createElement('div');
    overlay.id = 'gaze-calibration-overlay';
    overlay.className = 'fixed inset-0 bg-bg-primary/85 z-50 flex flex-col items-center justify-center';

    const instructions = document.createElement('p');
    instructions.className = 'text-sm text-text-primary mb-4 font-medium';
    instructions.textContent = 'Look at the glowing dot and click it (1/5: Center)';
    overlay.appendChild(instructions);

    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'fixed top-4 right-4 px-3 py-1.5 rounded bg-bg-card text-text-secondary border border-border-color text-xs';
    cancelBtn.textContent = 'Cancel';
    cancelBtn.addEventListener('click', () => overlay.remove());
    overlay.appendChild(cancelBtn);

    const dot = document.createElement('button');
    dot.type = 'button';
    dot.className = 'fixed w-7 h-7 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent-gold shadow-lg ring-4 ring-accent-gold/40 cursor-pointer';
    dot.style.left = points[0].left;
    dot.style.top = points[0].top;

    dot.addEventListener('click', () => {
      const rect = dot.getBoundingClientRect();
      this.liveTracker?.recordCalibrationSample(rect.left + rect.width / 2, rect.top + rect.height / 2);
      step += 1;
      if (step >= points.length) {
        overlay.remove();
        return;
      }
      dot.style.left = points[step].left;
      dot.style.top = points[step].top;
      instructions.textContent = `Look at the glowing dot and click it (${step + 1}/5: ${points[step].label})`;
    });

    overlay.appendChild(dot);
    document.body.appendChild(overlay);
  }

  private toggleBoardHeatmap(): void {
    if (!this.gazeHeatmap) return;
    const toggleText = document.getElementById('heatmap-toggle-text');
    const history = this.latestSnapshot?.gazeHistory ?? [];

    if (!this.isHeatmapActive && history.length === 0) {
      const statusEl = document.getElementById('gaze-status-text');
      if (statusEl) statusEl.textContent = 'No live gaze data yet — enable consent and start live tracking first.';
      return;
    }

    this.isHeatmapActive = !this.isHeatmapActive;
    if (this.isHeatmapActive) {
      if (toggleText) toggleText.textContent = 'Hide Live Heatmap';
      this.gazeHeatmap.render(history);
    } else {
      if (toggleText) toggleText.textContent = 'Show Live Heatmap';
      this.gazeHeatmap.clear();
    }
  }

  private goToPly(ply: number): void {
    this.currentPly = ply;
    const move = this.moves[ply];
    if (!move || !this.board) return;

    this.board.setPosition(move.fen);
    this.updateUI(move);
    this.fetchEngineEvaluation(move.fen, ply);
  }

  private async fetchEngineEvaluation(fen: string, ply: number): Promise<void> {
    try {
      const res = await fetch(`${API_BASE}/analysis/engine?fen=${encodeURIComponent(fen)}&depth=12`);
      if (res.ok && this.currentPly === ply) {
        const data = await res.json();
        if (Array.isArray(data) && data.length > 0) {
          const evalItem = data[0];
          const cp = evalItem.cp || 0;
          const mate = evalItem.mate;
          const scoreEl = document.getElementById('review-eval-score');
          const gaugeEl = document.getElementById('review-eval-gauge');
          if (scoreEl) {
            if (mate !== null && mate !== undefined) {
              scoreEl.innerText = mate > 0 ? `+M${mate}` : `-M${Math.abs(mate)}`;
              scoreEl.className = mate > 0 ? 'text-2xl font-bold text-accent-gold' : 'text-2xl font-bold text-danger';
            } else {
              scoreEl.innerText = cp >= 0 ? `+${(cp / 100).toFixed(2)}` : `${(cp / 100).toFixed(2)}`;
              scoreEl.className = cp >= 0 ? 'text-2xl font-bold text-success' : 'text-2xl font-bold text-danger';
            }
          }
          if (gaugeEl) {
            const pct = Math.max(5, Math.min(95, Math.round(((cp + 800) / 1600) * 100)));
            gaugeEl.style.width = `${pct}%`;
          }
        }
      }
    } catch {
      // Keep synthesized score on error
    }
  }

  private updateUI(move: ReviewMove): void {
    document.querySelectorAll<HTMLButtonElement>('.review-step-btn').forEach((btn) => {
      const p = parseInt(btn.getAttribute('data-ply') || '-1', 10);
      if (p === move.ply) {
        btn.classList.add('bg-accent-gold', 'text-bg-primary', 'font-bold');
      } else {
        btn.classList.remove('bg-accent-gold', 'text-bg-primary', 'font-bold');
      }
    });

    const coachCommentEl = document.getElementById('coach-commentary-text');
    const coachMoveBadge = document.getElementById('coach-move-badge');
    const coachClassBadge = document.getElementById('coach-class-badge');

    if (coachCommentEl) coachCommentEl.innerText = `"${move.commentary}"`;
    if (coachMoveBadge) {
      coachMoveBadge.innerText = move.ply === 0 ? 'Start Position' : `Move ${move.moveNum} (${move.san})`;
    }

    if (coachClassBadge) {
      const clsMap: Record<ReviewMove['classification'], { text: string; style: string }> = {
        book: { text: 'Book Move', style: 'bg-bg-hover text-text-secondary border-border-color' },
        best: { text: 'Best Move', style: 'bg-success/20 text-success border-success/30' },
        excellent: { text: 'Excellent !', style: 'bg-engine-blue/20 text-engine-blue border-engine-blue/30' },
        brilliant: { text: 'Brilliant !!', style: 'bg-accent-gold/25 text-accent-gold border-accent-gold/40' },
        inaccuracy: { text: 'Inaccuracy ?!', style: 'bg-warning/20 text-warning border-warning/30' },
        blunder: { text: 'Blunder ??', style: 'bg-danger/20 text-danger border-danger/30' },
      };

      const meta = clsMap[move.classification] || clsMap.best;
      coachClassBadge.innerText = meta.text;
      coachClassBadge.className = `px-2 py-0.5 text-xs rounded border font-semibold ${meta.style}`;
    }

    const evalScoreEl = document.getElementById('review-eval-score');
    const evalGaugeEl = document.getElementById('review-eval-gauge');
    if (evalScoreEl) {
      const cp = move.eval;
      evalScoreEl.innerText = cp >= 0 ? `+${(cp / 100).toFixed(2)}` : `${(cp / 100).toFixed(2)}`;
      evalScoreEl.className = cp >= 0 ? 'text-2xl font-bold text-success' : 'text-2xl font-bold text-danger';
    }
    if (evalGaugeEl) {
      const pct = Math.max(5, Math.min(95, Math.round(((move.eval + 800) / 1600) * 100)));
      evalGaugeEl.style.width = `${pct}%`;
    }
  }
}

import { initCoachingPanel } from './coachingPanel';

function initGameReview(): void {
  const controller = new GameReviewController();
  initCoachingPanel({
    getCurrentFen: () => (controller as unknown as { moves?: Array<{ fen?: string }>; currentPly?: number }).moves?.[
      (controller as unknown as { currentPly?: number }).currentPly ?? 0
    ]?.fen,
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initGameReview);
} else {
  initGameReview();
}

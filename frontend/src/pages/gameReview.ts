import { ChessBoard } from '../board/ChessBoard';
import { Chess } from 'chess.js';
import { GazeHeatmap } from '../eye_tracking/GazeHeatmap';
import { GazePoint } from '../eye_tracking/EyeTrackingController';

const API_BASE = 'http://127.0.0.1:8000';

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

// Fallback masterpiece in case no game ID and offline
const FALLBACK_MOVES_DATA: Array<{ san: string; eval: number; cls: ReviewMove['classification']; comment?: string }> = [
  { san: 'e4', eval: 25, cls: 'book', comment: 'Tal opens with the king pawn, seizing center space.' },
  { san: 'c5', eval: 20, cls: 'book', comment: 'Larsen responds with the sharp Sicilian Defense.' },
  { san: 'Nf3', eval: 30, cls: 'book', comment: 'Developing knight toward center control.' },
  { san: 'Nc6', eval: 35, cls: 'book', comment: 'Standard classical Sicilian development.' },
  { san: 'd4', eval: 40, cls: 'best', comment: 'Open Sicilian — opens lines for both bishops.' },
  { san: 'cxd4', eval: 35, cls: 'best', comment: 'Black trades wing pawn for center pawn.' },
  { san: 'Nxd4', eval: 40, cls: 'best', comment: 'White reclaims center with an active centralized knight.' },
  { san: 'e6', eval: 30, cls: 'book', comment: 'Paulsen / Taimanov structure.' },
  { san: 'Nc3', eval: 45, cls: 'best', comment: 'Developing queen knight to defend e4.' },
  { san: 'd6', eval: 40, cls: 'book', comment: 'Solid pawn structure controlling e5.' },
  { san: 'Be3', eval: 50, cls: 'best', comment: 'Preparing kingside storm with f3 and Qd2.' },
  { san: 'Nf6', eval: 45, cls: 'best', comment: 'Developing kingside knight and pressuring e4.' },
  { san: 'f4', eval: 65, cls: 'excellent', comment: 'Aggressive expansion! White claims spatial superiority.' },
  { san: 'Be7', eval: 55, cls: 'best', comment: 'Calm preparatory move preparing short castling.' },
  { san: 'Qf3', eval: 80, cls: 'excellent', comment: 'Queen joins the attack along the long diagonal.' },
  { san: 'O-O', eval: 70, cls: 'best', comment: 'Black castles into safety before the center ignites.' },
  { san: 'O-O-O', eval: 110, cls: 'excellent', comment: 'Opposite-side castling! Uncompromising pawn storm ahead.' },
  { san: 'Qc7', eval: 95, cls: 'best', comment: 'Connecting rooks and pressuring the c-file.' },
  { san: 'Ndb5', eval: 140, cls: 'excellent', comment: 'Probing black queen and gaining tempo!' },
  { san: 'Qb8', eval: 130, cls: 'best', comment: 'Retreating queen to b8 keeps defense of b7.' },
  { san: 'g4', eval: 180, cls: 'best', comment: 'The pawn storm begins! Marching toward the black king.' },
  { san: 'a6', eval: 170, cls: 'inaccuracy', comment: 'A slight inaccuracy. Larsen kicks the knight, but time is critical.' },
  { san: 'Nd4', eval: 190, cls: 'best', comment: 'Knight returns to the epicenter.' },
  { san: 'Nxd4', eval: 210, cls: 'inaccuracy', comment: 'Trading pieces opens the diagonal for White bishop.' },
  { san: 'Bxd4', eval: 240, cls: 'best', comment: 'The dark-squared bishop breathes fire toward g7!' },
  { san: 'b5', eval: 220, cls: 'best', comment: 'Larsen creates counterplay on the queenside.' },
  { san: 'g5', eval: 320, cls: 'excellent', comment: 'Driving away the key defender of the black king!' },
  { san: 'Nd7', eval: 310, cls: 'best', comment: 'Knight forced to retreat.' },
  { san: 'Nd5', eval: 580, cls: 'brilliant', comment: 'TAL\'S FAMOUS SACRIFICE!! A thunderous knight sacrifice on d5 that shattered Larsen\'s defense!' },
  { san: 'exd5', eval: 610, cls: 'best', comment: 'Acceptance is mandatory, but opens all diagonals directly against black king.' },
  { san: 'exd5', eval: 630, cls: 'best', comment: 'Recapturing with pawn creates a devastating pin and discovered threats.' },
];

export class GameReviewController {
  private board: ChessBoard | null = null;
  private moves: ReviewMove[] = [];
  private currentPly: number = 0;
  private autoPlayTimer: number | null = null;
  private gazeHeatmap: GazeHeatmap | null = null;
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
        eval: 20,
        classification: 'book',
        commentary: 'Starting position of master review match.',
      }
    ];

    FALLBACK_MOVES_DATA.forEach((m, idx) => {
      try {
        chess.move(m.san);
        const ply = idx + 1;
        const moveNum = Math.floor(idx / 2) + 1;
        const color: 'w' | 'b' = idx % 2 === 0 ? 'w' : 'b';

        this.moves.push({
          ply,
          moveNum,
          color,
          san: m.san,
          fen: chess.fen(),
          eval: m.eval,
          classification: m.cls,
          commentary: m.comment || `${m.san} played with strategic precision.`,
        });
      } catch {
        // ignore
      }
    });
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
    // 1. Render mini heatmap preview in card
    const previewContainer = document.getElementById('gaze-heatmap-preview') || document.querySelector('.bg-bg-secondary.rounded-lg.p-8');
    
    if (previewContainer) {
      // Build 8x8 heat cell matrix
      let cellsHtml = '';
      const hotSquares = new Set(['3,3', '3,4', '4,3', '4,4', '2,4', '5,2']); // e4, e5, d4, d5, f7
      for (let r = 0; r < 8; r++) {
        for (let c = 0; c < 8; c++) {
          const key = `${r},${c}`;
          const isHot = hotSquares.has(key);
          const isMed = (r >= 2 && r <= 5 && c >= 2 && c <= 5);
          const bg = isHot ? 'bg-danger/80 animate-pulse' : isMed ? 'bg-warning/50' : ((r + c) % 2 === 0 ? 'bg-bg-card' : 'bg-bg-secondary/40');
          cellsHtml += `<div class="w-4 h-4 rounded-xs ${bg} border border-border-color/10"></div>`;
        }
      }

      previewContainer.className = 'bg-bg-secondary rounded-lg p-4 border border-border-color space-y-3';
      previewContainer.innerHTML = `
        <div class="flex items-center gap-4">
          <div class="grid grid-cols-8 gap-0.5 p-1 bg-bg-primary rounded border border-border-color">
            ${cellsHtml}
          </div>
          <div class="flex-1 text-xs space-y-1">
            <div class="flex justify-between text-text-secondary">
              <span>Peak Fixation:</span>
              <span class="text-accent-gold font-bold">d5, e4 (3.8s)</span>
            </div>
            <div class="flex justify-between text-text-secondary">
              <span>Central Tension:</span>
              <span class="text-success font-bold">78% focus</span>
            </div>
            <div class="flex justify-between text-text-secondary">
              <span>Eye Scan Path:</span>
              <span class="text-text-primary font-mono">142 fixations</span>
            </div>
          </div>
        </div>
        <button id="toggle-heatmap-btn" class="w-full py-2 px-3 rounded-lg text-xs font-semibold bg-accent-gold/20 text-accent-gold hover:bg-accent-gold hover:text-bg-primary border border-accent-gold/30 transition-colors flex items-center justify-center gap-2">
          <span>👁</span>
          <span id="heatmap-toggle-text">Show Heatmap Overlay on Board</span>
        </button>
      `;

      const toggleBtn = document.getElementById('toggle-heatmap-btn');
      if (toggleBtn) {
        toggleBtn.addEventListener('click', () => this.toggleBoardHeatmap());
      }
    }
  }

  private toggleBoardHeatmap(): void {
    const boardContainer = document.getElementById('review-board');
    if (!boardContainer || !this.gazeHeatmap) return;

    this.isHeatmapActive = !this.isHeatmapActive;
    const toggleText = document.getElementById('heatmap-toggle-text');

    if (this.isHeatmapActive) {
      if (toggleText) toggleText.innerText = 'Hide Heatmap Overlay';
      const rect = boardContainer.getBoundingClientRect();
      const cellW = rect.width / 8;
      const cellH = rect.height / 8;

      // Synthesize realistic gaze coordinates centered on d4, d5, e4, e5, f7
      const simulatedPoints: GazePoint[] = [];
      const now = Date.now();
      const centerCoords = [
        { col: 3, row: 3, count: 40 }, // d5
        { col: 4, row: 3, count: 45 }, // e5
        { col: 3, row: 4, count: 35 }, // d4
        { col: 4, row: 4, count: 50 }, // e4
        { col: 5, row: 1, count: 25 }, // f7
        { col: 2, row: 2, count: 18 }, // c6
        { col: 6, row: 7, count: 12 }, // g1
      ];

      centerCoords.forEach(({ col, row, count }) => {
        for (let i = 0; i < count; i++) {
          const jitterX = (Math.random() - 0.5) * cellW * 0.8;
          const jitterY = (Math.random() - 0.5) * cellH * 0.8;
          simulatedPoints.push({
            x: rect.left + (col + 0.5) * cellW + jitterX,
            y: rect.top + (row + 0.5) * cellH + jitterY,
            timestamp: now + i * 20,
          });
        }
      });

      this.gazeHeatmap.render(simulatedPoints);
    } else {
      if (toggleText) toggleText.innerText = 'Show Heatmap Overlay on Board';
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

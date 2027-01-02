/**
 * TECHNICAL: Controller class for managing blindfold chess training mode: what the board may show,
 * timed peeks, voice-to-SAN speech parsing, and narration text generation.
 *
 * PLAIN ENGLISH: Handles blindfold chess mode where pieces are hidden, allowing players to play by voice
 * or memory and peek at the board temporarily.
 */

import type { BoardView } from '../components/Board';

/** What takes the place of the pieces: a cover, or an empty board. */
export type HiddenStyle = 'hidden' | 'grid';

/** As many 3-second peeks as you like, one per game, or none. */
export type PeekRule = 'any' | 'once' | 'none';

export const PEEK_MS = 3000;

type BlindFoldListener = () => void;

export class BlindFoldController {
  private playing = false;
  private peekTimer: number | null = null;
  private peekUsed = false;
  private listeners: Set<BlindFoldListener> = new Set();

  constructor(
    private hiddenStyle: HiddenStyle = 'hidden',
    private peekRule: PeekRule = 'any',
  ) {}

  /**
   * TECHNICAL: Starts a game with the pieces hidden. Ends a peek that is still running.
   * PLAIN ENGLISH: Hides the pieces for a new game.
   */
  public start(): void {
    this.playing = true;
    this.peekUsed = false;
    this.endPeek();
  }

  /**
   * TECHNICAL: Ends blindfold mode and shows the pieces for good.
   * PLAIN ENGLISH: Shows the board when the game is over.
   */
  public stop(): void {
    this.playing = false;
    this.endPeek();
  }

  /** What the board may show right now. */
  public get view(): BoardView {
    if (!this.playing || this.isPeeking) return 'pieces';
    return this.hiddenStyle === 'grid' ? 'grid' : 'none';
  }

  public get isPlaying(): boolean {
    return this.playing;
  }

  public get isPeeking(): boolean {
    return this.peekTimer !== null;
  }

  public get canPeek(): boolean {
    if (!this.playing || this.isPeeking) return false;
    return this.peekRule === 'any' || (this.peekRule === 'once' && !this.peekUsed);
  }

  /**
   * TECHNICAL: Shows the pieces for PEEK_MS if the peek rule allows it. Returns whether it did.
   * PLAIN ENGLISH: Briefly shows the board so you can check your memory.
   */
  public peek(): boolean {
    if (!this.canPeek) return false;
    this.peekUsed = true;
    this.peekTimer = window.setTimeout(() => this.endPeek(), PEEK_MS);
    this.notifyListeners();
    return true;
  }

  public setHiddenStyle(style: HiddenStyle): void {
    this.hiddenStyle = style;
    this.notifyListeners();
  }

  public setPeekRule(rule: PeekRule): void {
    this.peekRule = rule;
    if (rule === 'none') this.endPeek();
    else this.notifyListeners();
  }

  private endPeek(): void {
    if (this.peekTimer !== null) window.clearTimeout(this.peekTimer);
    this.peekTimer = null;
    this.notifyListeners();
  }

  /**
   * TECHNICAL: Converts spoken English move descriptions (e.g. "knight to f3", "pawn to e4") to SAN format.
   * PLAIN ENGLISH: Converts spoken words into chess notation.
   */
  public parseVoiceInput(transcript: string): string | null {
    if (!transcript || typeof transcript !== 'string') {
      return null;
    }

    const clean = transcript.trim().toLowerCase();

    // Castling
    if (clean.includes('castle kingside') || clean.includes('short castle')) {
      return 'O-O';
    }
    if (clean.includes('castle queenside') || clean.includes('long castle')) {
      return 'O-O-O';
    }

    // Piece mapping
    const pieceMap: Record<string, string> = {
      knight: 'N',
      night: 'N',
      bishop: 'B',
      rook: 'R',
      rock: 'R',
      queen: 'Q',
      king: 'K',
      pawn: ''
    };

    // Regex matching "knight to f3", "knight takes f3", "e4", "nf3"
    const match = clean.match(/(pawn|knight|night|bishop|rook|rock|queen|king)?\s*(takes|to|x)?\s*([a-h][1-8])/i);
    if (!match) {
      return null;
    }

    const [, pieceWord, action, square] = match;
    const piecePrefix = pieceWord ? pieceMap[pieceWord.toLowerCase()] ?? '' : '';
    const isTakes = action === 'takes' || action === 'x';

    if (piecePrefix === '' && isTakes) {
      // Pawn capture like "e takes d5" -> "exd5"
      const fileMatch = clean.match(/([a-h])\s*takes\s*([a-h][1-8])/i);
      if (fileMatch) {
        return `${fileMatch[1]}x${fileMatch[2]}`;
      }
    }

    const captureSymbol = isTakes ? 'x' : '';
    return `${piecePrefix}${captureSymbol}${square.toLowerCase()}`;
  }

  /**
   * TECHNICAL: Formats the last N moves into plain English audio narration text.
   * PLAIN ENGLISH: Reads out the last few moves in natural English.
   */
  public narratePosition(moves: string[]): string {
    if (!moves || moves.length === 0) {
      return 'No moves have been played yet.';
    }

    const recentMoves = moves.slice(-3);
    const startIndex = moves.length - recentMoves.length;

    const descriptions = recentMoves.map((move, idx) => {
      const globalIdx = startIndex + idx;
      const player = globalIdx % 2 === 0 ? 'White' : 'Black';
      const actionDesc = this.moveToString(move);
      return `${player} played ${actionDesc}.`;
    });

    return descriptions.join(' ');
  }

  /**
   * Alias for misspelled method name requirement.
   */
  public naratePosition(moves: string[]): string {
    return this.narratePosition(moves);
  }

  public subscribe(listener: BlindFoldListener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  private notifyListeners(): void {
    this.listeners.forEach((listener) => listener());
  }

  private moveToString(move: string): string {
    if (move === 'O-O') return 'castles kingside';
    if (move === 'O-O-O') return 'castles queenside';

    const pieceNames: Record<string, string> = {
      N: 'Knight',
      B: 'Bishop',
      R: 'Rook',
      Q: 'Queen',
      K: 'King'
    };

    const firstChar = move.charAt(0);
    const isPiece = pieceNames[firstChar] !== undefined;
    const piece = isPiece ? pieceNames[firstChar] : 'Pawn';
    const square = move.slice(-2);

    return `${piece} to ${square}`;
  }
}

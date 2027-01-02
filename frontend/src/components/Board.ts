import { Chessground } from 'chessground';
import { ChessBoard, boardAnimation, type ChessBoardOptions } from '../board/ChessBoard';
import type { Key } from 'chessground/types';

/**
 * pieces: the normal board
 * grid:   squares and coordinates only
 * none:   nothing at all
 */
export type BoardView = 'pieces' | 'grid' | 'none';

export interface BoardOptions extends ChessBoardOptions {
  view?: BoardView;
}

const EMPTY_FEN = '8/8/8/8/8/8/8/8';

/**
 * The shared board. In the "grid" and "none" views no piece, highlight or ghost
 * element exists in the page: the old board is destroyed, not covered. The
 * position is still tracked, so the pieces can come back.
 */
export class Board extends ChessBoard {
  declare protected options: BoardOptions;
  /** The move that led to a position set from outside. */
  declare private setupMove?: [Key, Key];

  constructor(container: HTMLElement, options: BoardOptions = {}) {
    super(container, options);
  }

  public get view(): BoardView {
    return this.options.view ?? 'pieces';
  }

  public setView(view: BoardView): void {
    if (view === this.view) return;
    this.options.view = view;
    this.initBoard();
  }

  public override setPosition(fen: string, lastMove?: [string, string]): void {
    this.setupMove = lastMove as [Key, Key] | undefined;
    super.setPosition(fen);
  }

  public override syncCgState(): void {
    if (this.view !== 'pieces') return;
    super.syncCgState();
    const played = this.getChess().history({ verbose: true }).at(-1);
    this.cgApi?.set({ lastMove: played ? [played.from, played.to] : this.setupMove });
  }

  protected override initBoard(): void {
    this.destroy();
    this.container.replaceChildren();
    this.container.className = 'board-wrapper';

    if (this.view === 'pieces') {
      this.container.removeAttribute('aria-hidden');
      this.container.setAttribute('role', this.options.viewOnly ? 'img' : 'group');
      this.container.setAttribute('aria-label', 'Chess board');
      super.initBoard();
      this.syncCgState();
      return;
    }

    this.container.removeAttribute('role');
    this.container.removeAttribute('aria-label');
    this.container.setAttribute('aria-hidden', 'true');
    if (this.view === 'grid') {
      // Without these, Chessground adds a drag ghost piece and a layer for drawn pieces.
      this.cgApi = Chessground(this.container, {
        fen: EMPTY_FEN,
        orientation: this.orientation,
        coordinates: true,
        viewOnly: true,
        draggable: { enabled: false, showGhost: false },
        drawable: { enabled: false, visible: false },
        animation: boardAnimation(),
      });
    }
  }
}

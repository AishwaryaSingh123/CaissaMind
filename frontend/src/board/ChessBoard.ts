import { Chessground } from 'chessground';
import { Api } from 'chessground/api';
import { Config } from 'chessground/config';
import { MoveHandler } from './MoveHandler';
import { Key } from 'chessground/types';
import { GameState } from '../types/chess.types';
import '../styles/board.css';

/** Moves take 120ms, or are instant when the system asks for less motion. */
export function boardAnimation(): { enabled: boolean; duration: number } {
  const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  return { enabled: !reduced, duration: 120 };
}

export interface ChessBoardOptions {
  fen?: string;
  orientation?: 'white' | 'black';
  viewOnly?: boolean;
  movableColor?: 'white' | 'black' | 'both' | 'none';
  onMove?: (orig: string, dest: string, state: GameState, san: string) => void;
}

export class ChessBoard {
  protected cgApi: Api | null = null;
  protected moveHandler: MoveHandler;
  protected container: HTMLElement;
  protected options: ChessBoardOptions;
  protected orientation: 'white' | 'black';
  private movableColor: 'white' | 'black' | 'both' | 'none';

  constructor(container: HTMLElement, optionsOrFen?: ChessBoardOptions | string) {
    this.container = container;
    
    if (typeof optionsOrFen === 'string') {
      this.options = { fen: optionsOrFen };
    } else {
      this.options = optionsOrFen || {};
    }

    this.orientation = this.options.orientation || 'white';
    this.movableColor = this.options.movableColor || (this.options.viewOnly ? 'none' : 'both');
    this.moveHandler = new MoveHandler(this.options.fen);
    this.initBoard();
  }

  /**
   * TECHNICAL: Instantiates Chessground on target DOM element and binds event listeners.
   * PLAIN ENGLISH: Draws the visual chess board on screen and sets up mouse drag and click events.
   */
  protected initBoard(): void {
    // Ensure container has wrapping layout class
    if (!this.container.classList.contains('board-wrapper')) {
      this.container.classList.add('board-wrapper');
    }

    const gameState = this.moveHandler.getGameState();
    const config: Config = {
      fen: gameState.fen,
      orientation: this.orientation,
      turnColor: gameState.turn === 'w' ? 'white' : 'black',
      coordinates: true,
      animation: boardAnimation(),
      movable: {
        color: this.resolveMovableColor(gameState.turn),
        free: false,
        dests: this.getDests() as Map<Key, Key[]>,
        showDests: true,
      },
      events: {
        move: (from, to) => this.handleUserMove(from as string, to as string),
      },
    };

    this.cgApi = Chessground(this.container, config);
  }

  /**
   * TECHNICAL: Resolves whether white, black, or neither can be moved based on settings.
   */
  private resolveMovableColor(currentTurn: 'w' | 'b'): 'white' | 'black' | undefined {
    if (this.movableColor === 'none' || this.options.viewOnly) return undefined;
    if (this.movableColor === 'both') return currentTurn === 'w' ? 'white' : 'black';
    if (this.movableColor === 'white' && currentTurn === 'w') return 'white';
    if (this.movableColor === 'black' && currentTurn === 'b') return 'black';
    return undefined;
  }

  /**
   * TECHNICAL: Maps move handler's legal moves to Chessground's destination mapping configuration.
   * PLAIN ENGLISH: Finds which squares are safe for pieces to be dragged to.
   */
  private getDests(): Map<string, string[]> {
    if (this.movableColor === 'none' || this.options.viewOnly) {
      return new Map();
    }
    const destsMap = new Map<string, string[]>();
    const legalMoves = this.moveHandler.getLegalMoves();
    
    legalMoves.forEach((toSquares, fromSquare) => {
      destsMap.set(fromSquare, toSquares);
    });

    return destsMap;
  }

  /**
   * TECHNICAL: Fired on user chessground move drop. Synchronizes move with moveHandler.
   * PLAIN ENGLISH: Executed when a player drops a piece. Validates and records it in game history.
   */
  private handleUserMove(from: string, to: string): void {
    const nextState = this.moveHandler.makeMove({
      from,
      to,
      promotion: 'q',
    });

    if (nextState) {
      const san = this.moveHandler.getLastMoveSAN() || '';
      this.syncCgState();
      if (this.options.onMove) {
        this.options.onMove(from, to, nextState, san);
      }
    } else {
      // Revert illegal moves visually
      this.syncCgState();
    }
  }

  /**
   * TECHNICAL: Programmatically plays a move on the board (e.g. from engine, opponent, or PGN step).
   * PLAIN ENGLISH: Executes a move on the board made by AI or another player.
   */
  public makeMove(payload: { from: string; to: string; promotion?: string } | string): boolean {
    const nextState = this.moveHandler.makeMove(payload);
    if (nextState) {
      this.syncCgState();
      return true;
    }
    return false;
  }

  /**
   * TECHNICAL: Synchronizes chessground visual states with internal chess.js moveHandler.
   * PLAIN ENGLISH: Redraws pieces and markers to match the current virtual game position.
   */
  public syncCgState(): void {
    if (!this.cgApi) return;
    
    const gameState = this.moveHandler.getGameState();
    this.cgApi.set({
      fen: gameState.fen,
      turnColor: gameState.turn === 'w' ? 'white' : 'black',
      check: this.moveHandler.inCheck(),
      movable: {
        color: this.resolveMovableColor(gameState.turn),
        dests: this.getDests() as Map<Key, Key[]>,
      },
    });
  }

  /**
   * TECHNICAL: Loads a position from FEN and updates UI.
   * PLAIN ENGLISH: Sets up the board matching a FEN string position arrangement.
   */
  public setPosition(fen: string): void {
    this.moveHandler.loadPosition(fen);
    this.syncCgState();
  }

  /**
   * TECHNICAL: Returns current FEN string.
   */
  public getFen(): string {
    return this.moveHandler.getGameState().fen;
  }

  /**
   * TECHNICAL: Returns current complete GameState.
   */
  public getGameState(): GameState {
    return this.moveHandler.getGameState();
  }

  /**
   * TECHNICAL: Returns move history in SAN.
   */
  public getHistory(): string[] {
    return this.moveHandler.getGameState().history;
  }

  /**
   * TECHNICAL: Flips or sets board viewing orientation.
   */
  public setOrientation(orientation: 'white' | 'black'): void {
    this.orientation = orientation;
    if (this.cgApi) {
      this.cgApi.set({ orientation });
    }
  }

  /**
   * TECHNICAL: Configures which player color is allowed to move pieces.
   */
  public setMovableColor(color: 'white' | 'black' | 'both' | 'none'): void {
    this.movableColor = color;
    this.syncCgState();
  }

  /**
   * TECHNICAL: Undoes the previous move.
   */
  public undo(): boolean {
    const state = this.moveHandler.undo();
    if (state) {
      this.syncCgState();
      return true;
    }
    return false;
  }

  /**
   * TECHNICAL: Resets board to standard starting position.
   */
  public reset(): void {
    this.moveHandler.reset();
    this.syncCgState();
  }

  /**
   * TECHNICAL: Returns underlying MoveHandler instance.
   */
  public getMoveHandler(): MoveHandler {
    return this.moveHandler;
  }

  /**
   * TECHNICAL: Returns underlying chess.js instance.
   */
  public getChess(): import('chess.js').Chess {
    return this.moveHandler.getChess();
  }

  /**
   * TECHNICAL: Destroys board instance and detaches DOM.
   */
  public destroy(): void {
    if (this.cgApi) {
      this.cgApi.destroy();
      this.cgApi = null;
    }
  }
}

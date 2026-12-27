import { Chess, Square } from 'chess.js';
import { GameState, MovePayload } from '../types/chess.types';

export class MoveHandler {
  private game: Chess;

  constructor(fen?: string) {
    this.game = new Chess(fen);
  }

  /**
   * TECHNICAL: Validates and makes a move on the internal chess.js instance.
   *            Returns the new GameState if successful, or null if illegal.
   * PLAIN ENGLISH: Checks if the piece can legally move to the target square and executes it.
   */
  public makeMove(payload: MovePayload | string): GameState | null {
    try {
      let move;
      if (typeof payload === 'string') {
        move = this.game.move(payload);
      } else {
        move = this.game.move({
          from: payload.from,
          to: payload.to,
          promotion: payload.promotion || 'q',
        });
      }

      if (move) {
        return this.getGameState();
      }
    } catch {
      // Illegal move
    }
    return null;
  }

  /**
   * TECHNICAL: Undoes the last move played on the board.
   * PLAIN ENGLISH: Takes back the last move.
   */
  public undo(): GameState | null {
    const undone = this.game.undo();
    if (undone) {
      return this.getGameState();
    }
    return null;
  }

  /**
   * TECHNICAL: Resets board to standard starting position.
   * PLAIN ENGLISH: Restarts the game from move 1.
   */
  public reset(): GameState {
    this.game.reset();
    return this.getGameState();
  }

  /**
   * TECHNICAL: Returns list of legal destination squares for a given square.
   * PLAIN ENGLISH: Highlights all the valid places a specific piece can move to.
   */
  public getLegalMovesForSquare(square: Square): Square[] {
    try {
      const moves = this.game.moves({ square, verbose: true });
      return moves.map(m => m.to as Square);
    } catch {
      return [];
    }
  }

  /**
   * TECHNICAL: Returns list of all legal moves grouped by origin square.
   * PLAIN ENGLISH: Compiles a dictionary of all playable moves for the board.
   */
  public getLegalMoves(): Map<string, string[]> {
    const movesMap = new Map<string, string[]>();
    try {
      const moves = this.game.moves({ verbose: true });
      
      for (const move of moves) {
        const from = move.from;
        const to = move.to;
        const existing = movesMap.get(from) || [];
        existing.push(to);
        movesMap.set(from, existing);
      }
    } catch {
      // Return empty map if in terminal or error state
    }
    
    return movesMap;
  }

  /**
   * TECHNICAL: Returns the complete current GameState details.
   * PLAIN ENGLISH: Fetches the active board position in FEN string and game results.
   */
  public getGameState(): GameState {
    let result: string | null = null;
    if (this.game.isGameOver()) {
      if (this.game.isCheckmate()) {
        result = this.game.turn() === 'w' ? 'black-wins' : 'white-wins';
      } else if (this.game.isDraw()) {
        result = 'draw';
      }
    }

    return {
      fen: this.game.fen(),
      history: this.game.history(),
      isGameOver: this.game.isGameOver(),
      result,
      turn: this.game.turn(),
    };
  }

  /**
   * TECHNICAL: Gets the last move notation in SAN format.
   */
  public getLastMoveSAN(): string | null {
    const history = this.game.history();
    return history.length > 0 ? history[history.length - 1] : null;
  }

  /**
   * TECHNICAL: Returns true if the active side is in check.
   */
  public inCheck(): boolean {
    return this.game.inCheck();
  }

  /**
   * TECHNICAL: Resets or loads a new position via FEN.
   * PLAIN ENGLISH: Loads a specific setup position onto the virtual board.
   */
  public loadPosition(fen: string): void {
    this.game.load(fen);
  }

  /**
   * TECHNICAL: Returns chess.js instance clone or reference.
   */
  public getChess(): Chess {
    return this.game;
  }
}

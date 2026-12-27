import { ChessBoard } from '../board/ChessBoard';
import { getTargetedPuzzles, submitPuzzleSolution, Puzzle } from '../api/puzzles.api';
import { GameState } from '../types/chess.types';

export class PuzzlesController {
  private board: ChessBoard | null = null;
  private puzzles: Puzzle[] = [];
  private currentIdx: number = 0;
  private currentStep: number = 0;
  private userRating: number = 1500;
  private streak: number = 0;
  private solvedInCurrent: boolean = false;
  private solutionPlaybackId: number = 0;

  constructor() {
    this.init();
  }

  private async init(): Promise<void> {
    try {
      const fetched = await getTargetedPuzzles();
      if (fetched && fetched.length > 0) {
        this.puzzles = fetched;
      } else {
        this.showUnavailable('No verified puzzles are available right now. Please try again shortly.');
        return;
      }
    } catch {
      this.showUnavailable('Could not verify puzzles with the server. Check your connection and try again.');
      return;
    }

    this.bindControls();
    this.loadPuzzle(0);
  }

  private showUnavailable(message: string): void {
    const statusEl = document.getElementById('puzzle-status');
    if (statusEl) {
      statusEl.innerText = message;
      statusEl.className = 'text-sm font-semibold text-warning';
    }
    const nextBtn = document.getElementById('next-puzzle-btn') as HTMLButtonElement | null;
    if (nextBtn) nextBtn.disabled = true;
  }

  private loadPuzzle(idx: number): void {
    this.solutionPlaybackId++;
    if (idx >= this.puzzles.length) {
      idx = 0;
    }
    this.currentIdx = idx;
    this.currentStep = 0;
    this.solvedInCurrent = false;

    const puzzle = this.puzzles[idx];
    const turnColor = puzzle.fen.split(' ')[1] === 'w' ? 'white' : 'black';

    // Update UI elements
    const themeEl = document.getElementById('puzzle-theme');
    const ratingEl = document.getElementById('puzzle-rating');
    const turnEl = document.getElementById('puzzle-turn');
    const statusEl = document.getElementById('puzzle-status');
    const promptEl = document.getElementById('puzzle-prompt');
    const nextBtn = document.getElementById('next-puzzle-btn') as HTMLButtonElement | null;
    const revealBtn = document.getElementById('reveal-solution-btn') as HTMLButtonElement | null;
    const solutionPanel = document.getElementById('puzzle-solution-panel');
    const solutionLine = document.getElementById('puzzle-solution-line');

    if (themeEl) themeEl.innerText = puzzle.theme || 'Tactical Pattern';
    if (ratingEl) ratingEl.innerText = `Rating: ${puzzle.rating}`;
    if (turnEl) turnEl.innerText = `${turnColor === 'white' ? 'White' : 'Black'} to move`;
    if (promptEl) promptEl.innerText = `Find the best move for ${turnColor === 'white' ? 'White' : 'Black'}!`;
    if (statusEl) {
      statusEl.innerText = 'Puzzle Active — Drag your piece to solve';
      statusEl.className = 'text-sm font-semibold text-text-primary';
    }
    if (nextBtn) {
      nextBtn.disabled = true;
      nextBtn.classList.add('opacity-50');
    }
    if (revealBtn) revealBtn.disabled = false;
    if (solutionPanel) solutionPanel.classList.add('hidden');
    if (solutionLine) solutionLine.textContent = '';

    const container = document.getElementById('puzzle-board');
    if (!container) return;

    container.innerHTML = '';
    this.board = new ChessBoard(container, {
      fen: puzzle.fen,
      orientation: turnColor,
      movableColor: turnColor,
      onMove: (_orig, _dest, state, san) => this.onUserMove(state, san),
    });
  }

  private async onUserMove(_state: GameState, san: string): Promise<void> {
    if (!this.board || this.solvedInCurrent) return;

    const puzzle = this.puzzles[this.currentIdx];
    const statusEl = document.getElementById('puzzle-status');

    // A move is correct only when the server validates the current solution step.
    let isCorrect = false;
    try {
      const res = await submitPuzzleSolution(puzzle.puzzleId, san, this.currentStep);
      isCorrect = res.correct === true;
    } catch {
      if (statusEl) {
        statusEl.innerText = 'Move could not be verified. Reconnecting to the puzzle server...';
        statusEl.className = 'text-sm font-semibold text-warning';
      }
      setTimeout(() => this.loadPuzzle(this.currentIdx), 900);
      return;
    }

    if (isCorrect) {
      this.currentStep++;

      // Check if puzzle is fully solved
      if (this.currentStep >= puzzle.solutionSAN.length) {
        this.solvedInCurrent = true;
        this.streak++;
        this.userRating += 15;
        this.updateStats();

        if (statusEl) {
          statusEl.innerText = '🎉 Brilliant! Puzzle solved! (+15 rating)';
          statusEl.className = 'text-sm font-bold text-success animate-bounce';
        }

        const nextBtn = document.getElementById('next-puzzle-btn') as HTMLButtonElement | null;
        if (nextBtn) {
          nextBtn.disabled = false;
          nextBtn.classList.remove('opacity-50');
          nextBtn.classList.add('animate-pulse');
        }
      } else {
        // Play opponent reply
        if (statusEl) {
          statusEl.innerText = 'Best move! Opponent replying...';
          statusEl.className = 'text-sm font-semibold text-engine-blue';
        }

        const opponentMove = puzzle.solutionSAN[this.currentStep];
        setTimeout(() => {
          if (this.board && opponentMove) {
            this.board.makeMove(opponentMove);
            this.currentStep++;
            if (statusEl) {
              statusEl.innerText = 'Find the winning continuation!';
              statusEl.className = 'text-sm font-semibold text-text-primary';
            }
          }
        }, 500);
      }
    } else {
      // Incorrect move
      this.streak = 0;
      this.userRating = Math.max(1000, this.userRating - 5);
      this.updateStats();

      if (statusEl) {
        statusEl.innerText = '❌ That is not the best move. Try again!';
        statusEl.className = 'text-sm font-bold text-danger';
      }

      // Reset board after short delay so user can try again
      setTimeout(() => {
        this.loadPuzzle(this.currentIdx);
      }, 900);
    }
  }

  private updateStats(): void {
    const streakEl = document.getElementById('puzzle-streak');
    const userRatingEl = document.getElementById('user-puzzle-rating');

    if (streakEl) streakEl.innerText = `🔥 Streak: ${this.streak}`;
    if (userRatingEl) userRatingEl.innerText = `${this.userRating}`;
  }

  private formatSolutionLine(fen: string, moves: string[]): string {
    const fields = fen.split(' ');
    let turn = fields[1] === 'b' ? 'b' : 'w';
    let moveNumber = Number(fields[5]) || 1;
    const startsBlack = turn === 'b';
    const tokens: string[] = [];

    moves.forEach((move, index) => {
      if (turn === 'w') {
        tokens.push(`${moveNumber}. ${move}`);
        turn = 'b';
      } else {
        tokens.push(startsBlack && index === 0 ? `${moveNumber}... ${move}` : move);
        turn = 'w';
        moveNumber++;
      }
    });
    return tokens.join(' ');
  }

  private async revealSolution(): Promise<void> {
    const puzzle = this.puzzles[this.currentIdx];
    if (!puzzle || !puzzle.solutionSAN.length) return;

    const boardContainer = document.getElementById('puzzle-board');
    const panel = document.getElementById('puzzle-solution-panel');
    const line = document.getElementById('puzzle-solution-line');
    const status = document.getElementById('puzzle-status');
    const nextBtn = document.getElementById('next-puzzle-btn') as HTMLButtonElement | null;
    const revealBtn = document.getElementById('reveal-solution-btn') as HTMLButtonElement | null;
    if (!boardContainer || !panel || !line) return;

    const playbackId = ++this.solutionPlaybackId;
    const orientation = puzzle.fen.split(' ')[1] === 'b' ? 'black' : 'white';
    this.solvedInCurrent = true;
    this.currentStep = 0;
    panel.classList.remove('hidden');
    line.textContent = this.formatSolutionLine(puzzle.fen, puzzle.solutionSAN);
    if (status) {
      status.textContent = 'Showing verified solution…';
      status.className = 'text-sm font-semibold text-engine-blue';
    }
    if (nextBtn) {
      nextBtn.disabled = true;
      nextBtn.classList.add('opacity-50');
    }
    if (revealBtn) revealBtn.disabled = true;

    boardContainer.replaceChildren();
    this.board = new ChessBoard(boardContainer, {
      fen: puzzle.fen,
      orientation,
      movableColor: 'none',
      viewOnly: true,
    });

    for (const move of puzzle.solutionSAN) {
      if (playbackId !== this.solutionPlaybackId || !this.board) return;
      if (!this.board.makeMove(move)) {
        if (status) {
          status.textContent = `The verified line stopped at ${move}; retry this puzzle or report the puzzle data.`;
          status.className = 'text-sm font-semibold text-warning';
        }
        if (revealBtn) revealBtn.disabled = false;
        return;
      }
      await new Promise(resolve => window.setTimeout(resolve, 420));
    }

    if (playbackId !== this.solutionPlaybackId) return;
    if (status) {
      status.textContent = 'Solution complete. Retry the puzzle or continue to the next one.';
      status.className = 'text-sm font-semibold text-success';
    }
    if (nextBtn) {
      nextBtn.disabled = false;
      nextBtn.classList.remove('opacity-50');
      nextBtn.classList.add('animate-pulse');
    }
    if (revealBtn) revealBtn.disabled = false;
  }

  private bindControls(): void {
    const nextBtn = document.getElementById('next-puzzle-btn');
    if (nextBtn) {
      nextBtn.addEventListener('click', () => {
        this.loadPuzzle(this.currentIdx + 1);
      });
    }

    const retryBtn = document.getElementById('retry-puzzle-btn');
    if (retryBtn) {
      retryBtn.addEventListener('click', () => {
        this.loadPuzzle(this.currentIdx);
      });
    }

    const hintBtn = document.getElementById('puzzle-hint-btn');
    if (hintBtn) {
      hintBtn.addEventListener('click', () => {
        const puzzle = this.puzzles[this.currentIdx];
        const nextMove = puzzle.solutionSAN[this.currentStep];
        alert(`Tactical Hint: Look for a move involving the theme "${puzzle.theme}". (First letter: ${nextMove ? nextMove[0] : 'Tactics'})`);
      });
    }

    const revealBtn = document.getElementById('reveal-solution-btn');
    if (revealBtn) revealBtn.addEventListener('click', () => { void this.revealSolution(); });
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new PuzzlesController();
});

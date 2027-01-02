/**
 * TECHNICAL: Page controller for Blindfold Chess Training mode.
 *            Manages hidden-board state, voice and text SAN input parsing,
 *            AI opponent move requests, timed peeks, and the move list.
 *
 * PLAIN ENGLISH: Lets you play a game of chess against the computer without seeing the
 *                pieces, so you can train your visualization skills.
 */

import { Chess } from 'chess.js';
import { getEngineAnalysis, getMaiaMove } from '../api/analysis.api';
import { BlindFoldController, PEEK_MS, type HiddenStyle, type PeekRule } from '../board/BlindFoldController';
import { Badge, Board, Button, Card, ChoiceField, Field, Icon, MoveList, PageHeader, h, showToast } from '../components';

const SETTINGS_KEY = 'blindfold-settings';
const HIDDEN_STYLES: HiddenStyle[] = ['hidden', 'grid'];
const PEEK_RULES: PeekRule[] = ['any', 'once', 'none'];

interface Settings {
  hiddenStyle: HiddenStyle;
  peekRule: PeekRule;
  speak: boolean;
}

function loadSettings(): Settings {
  let saved: Partial<Settings> = {};
  try {
    saved = JSON.parse(localStorage.getItem(SETTINGS_KEY) ?? '{}') ?? {};
  } catch {
    // Damaged settings fall back to the defaults below.
  }
  return {
    hiddenStyle: HIDDEN_STYLES.find((style) => style === saved.hiddenStyle) ?? 'hidden',
    peekRule: PEEK_RULES.find((rule) => rule === saved.peekRule) ?? 'any',
    speak: saved.speak !== false,
  };
}

export class BlindfoldTrainingPage {
  private readonly settings = loadSettings();
  private readonly controller = new BlindFoldController(this.settings.hiddenStyle, this.settings.peekRule);
  private readonly chess = new Chess();
  private readonly board: Board;
  /** Goes up with every game, so a late engine reply cannot land in the next one. */
  private gameNumber = 0;
  private aiThinking = false;
  private countdown: number | null = null;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  private recognition: any = null;
  private listening = false;

  private readonly boardElement = h('div', {});
  private readonly cover = h(
    'div',
    { class: 'board-cover' },
    Icon('eyeOff'),
    h('strong', {}, 'The board is hidden'),
    h('p', {}, 'Picture the position, then type or say your move.'),
  );
  private readonly status = h('p', { role: 'status' });
  private readonly peekBadge = h('span', {});
  private readonly moves = MoveList();
  private readonly noMoves = h('p', { class: 'field-hint' }, 'No moves yet. Play your first move as White.');

  private readonly voiceButton = Button({
    label: 'Say a move',
    icon: 'mic',
    iconOnly: true,
    onClick: () => this.toggleVoice(),
  });
  private readonly moveField = Field({
    label: 'Your move',
    hint: 'Use chess notation, such as e4, Nf3 or O-O.',
    placeholder: 'e4',
    after: this.voiceButton,
  });
  private readonly playButton = Button({ label: 'Play move', kind: 'primary', type: 'submit' });
  private readonly peekButton = Button({ label: 'Peek for 3 seconds', icon: 'eye', onClick: () => this.peek() });
  private readonly stopButton = Button({
    label: 'Stop and show board',
    kind: 'danger',
    onClick: () => this.stopGame('Game stopped. The board is shown.'),
  });

  constructor(root: HTMLElement) {
    this.board = new Board(this.boardElement, { viewOnly: true, view: this.controller.view });
    this.controller.start();
    this.render(root);
    this.initVoice();
    this.controller.subscribe(() => this.updateView());
    this.startNewGame();
  }

  private render(root: HTMLElement): void {
    const form = h(
      'form',
      { class: 'gr-side' },
      this.moveField.element,
      h('div', { class: 'btn-row' }, this.playButton, this.peekButton),
    );
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      this.submitTypedMove();
    });

    const speak = h('input', { type: 'checkbox', checked: this.settings.speak });
    speak.addEventListener('change', () => {
      this.settings.speak = speak.checked;
      this.saveSettings();
      if (!speak.checked) window.speechSynthesis?.cancel();
    });

    root.replaceChildren(
      PageHeader(
        'Blindfold training',
        'Play from memory. You have White, the computer has Black.',
        Button({ label: 'Start new game', onClick: () => this.startNewGame() }),
      ),
      h(
        'div',
        { class: 'gr-layout' },
        h(
          'div',
          { class: 'board-area' },
          h('div', { class: 'board-bar' }, this.status, this.peekBadge),
          h('div', { class: 'board-frame' }, this.boardElement, this.cover),
        ),
        h(
          'div',
          { class: 'gr-side' },
          Card('Enter your move', form),
          Card('Moves', this.noMoves, this.moves.element),
          Card(
            'Settings',
            ChoiceField<HiddenStyle>(
              'While you play, show',
              [
                { value: 'hidden', label: 'Nothing' },
                { value: 'grid', label: 'Empty board' },
              ],
              this.settings.hiddenStyle,
              (style) => {
                this.settings.hiddenStyle = style;
                this.saveSettings();
                this.controller.setHiddenStyle(style);
              },
            ),
            ChoiceField<PeekRule>(
              'Peeks of 3 seconds',
              [
                { value: 'any', label: 'Any time' },
                { value: 'once', label: 'One per game' },
                { value: 'none', label: 'None' },
              ],
              this.settings.peekRule,
              (rule) => {
                this.settings.peekRule = rule;
                this.saveSettings();
                this.controller.setPeekRule(rule);
              },
            ),
            h('label', { class: 'choice' }, speak, 'Read the computer’s moves aloud'),
            h('div', {}, this.stopButton),
          ),
        ),
      ),
    );
  }

  private saveSettings(): void {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(this.settings));
  }

  /** Makes the page match what the controller allows. */
  private updateView(): void {
    const { view, isPeeking, isPlaying, canPeek } = this.controller;
    this.board.setView(view);
    this.cover.hidden = view !== 'none';
    this.peekButton.disabled = !canPeek;
    this.stopButton.disabled = !isPlaying;
    this.playButton.disabled = !isPlaying || this.aiThinking;
    this.moveField.input.disabled = !isPlaying;
    this.voiceButton.disabled = !isPlaying;

    if (!isPeeking && this.countdown !== null) {
      window.clearInterval(this.countdown);
      this.countdown = null;
      this.peekBadge.replaceChildren();
    }
  }

  private peek(): void {
    if (!this.controller.peek()) return;
    let seconds = PEEK_MS / 1000;
    const show = (): void => this.peekBadge.replaceChildren(Badge(`Hides in ${seconds} s`, 'warning'));
    show();
    this.countdown = window.setInterval(() => {
      seconds = Math.max(1, seconds - 1);
      show();
    }, 1000);
    // The button is now disabled, so put the keyboard back where it is useful.
    this.moveField.input.focus();
  }

  public startNewGame(): void {
    this.gameNumber += 1;
    this.chess.reset();
    this.aiThinking = false;
    this.controller.start();
    this.showPosition();
    this.moveField.setError(null);
    this.moveField.input.value = '';
    this.setStatus('Your turn. Move 1.');
  }

  private stopGame(message: string): void {
    this.gameNumber += 1;
    this.aiThinking = false;
    window.speechSynthesis?.cancel();
    if (this.listening) this.recognition?.stop();
    this.controller.stop();
    this.setStatus(message);
  }

  private showPosition(): void {
    const last = this.chess.history({ verbose: true }).at(-1);
    this.board.setPosition(this.chess.fen(), last && [last.from, last.to]);
    const history = this.chess.history();
    this.moves.set(history);
    this.moves.element.hidden = history.length === 0;
    this.noMoves.hidden = history.length > 0;
  }

  private submitTypedMove(): void {
    const typed = this.moveField.input.value.trim();
    if (!typed) {
      this.moveField.setError('Enter a move first, for example e4.');
      return;
    }
    this.playMove(typed);
  }

  private playMove(text: string): void {
    if (!this.controller.isPlaying || this.aiThinking) return;

    // Accept a lower-case piece letter, such as nf3. "b" stays a pawn when that is legal.
    const attempts = [text, text.charAt(0).toUpperCase() + text.slice(1)];
    const played = attempts.some((san) => {
      try {
        return Boolean(this.chess.move(san));
      } catch {
        return false;
      }
    });
    if (!played) {
      this.moveField.setError(`“${text}” is not a legal move here. Check the position in your head and try again.`);
      return;
    }

    this.moveField.setError(null);
    this.moveField.input.value = '';
    this.showPosition();
    if (!this.finishIfOver()) void this.replyAsBlack();
  }

  private async replyAsBlack(): Promise<void> {
    const game = this.gameNumber;
    this.aiThinking = true;
    this.updateView();
    this.setStatus('The computer is thinking.');

    const fen = this.chess.fen();
    let reply = await getMaiaMove(fen, 2200).catch(() => '');
    if (!reply) {
      const lines = await getEngineAnalysis(fen, 10).catch(() => []);
      reply = lines?.[0]?.pv?.[0] ?? '';
    }
    if (game !== this.gameNumber) return;

    if (!this.tryMove(reply)) {
      const legal = this.chess.moves();
      this.tryMove(legal[Math.floor(Math.random() * legal.length)]);
      showToast('The engine did not answer, so Black played a random legal move.');
    }

    this.aiThinking = false;
    this.showPosition();
    this.updateView();
    const san = this.chess.history().at(-1) ?? '';
    this.speak(`Black played ${this.describe(san)}`);
    if (!this.finishIfOver()) {
      this.setStatus(`Black played ${san}. Your turn, move ${this.chess.moveNumber()}.`);
    }
  }

  private tryMove(san: string): boolean {
    if (!san) return false;
    try {
      return Boolean(this.chess.move(san));
    } catch {
      return false;
    }
  }

  private finishIfOver(): boolean {
    if (!this.chess.isGameOver()) return false;
    let result = 'Draw.';
    if (this.chess.isCheckmate()) result = `Checkmate. ${this.chess.turn() === 'w' ? 'Black' : 'White'} wins.`;
    else if (this.chess.isStalemate()) result = 'Draw by stalemate.';
    else if (this.chess.isThreefoldRepetition()) result = 'Draw by repetition.';
    else if (this.chess.isInsufficientMaterial()) result = 'Draw: not enough pieces to win.';
    this.stopGame(result);
    this.speak(result);
    return true;
  }

  private initVoice(): void {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const speech = window as any;
    const Recognition = speech.SpeechRecognition || speech.webkitSpeechRecognition;
    if (!Recognition) return;
    this.recognition = new Recognition();
    this.recognition.lang = 'en-US';
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    this.recognition.onresult = (event: any) => {
      const heard: string = event.results[0][0].transcript;
      const san = this.controller.parseVoiceInput(heard);
      if (san) {
        this.moveField.input.value = san;
        this.playMove(san);
      } else {
        this.moveField.setError(`Heard “${heard}”, which is not a move. Try “knight to f3”.`);
      }
    };
    this.recognition.onerror = () => {
      this.moveField.setError('The microphone did not work. Allow it in your browser, or type the move.');
    };
    this.recognition.onend = () => this.setListening(false);
  }

  private toggleVoice(): void {
    if (!this.recognition) {
      this.moveField.setError('This browser cannot listen for moves. Type the move instead.');
      return;
    }
    if (this.listening) {
      this.recognition.stop();
      return;
    }
    try {
      this.recognition.start();
      this.setListening(true);
    } catch {
      this.setListening(false);
    }
  }

  private setListening(listening: boolean): void {
    this.listening = listening;
    this.voiceButton.setAttribute('aria-pressed', String(listening));
    if (listening) showToast('Listening. Say a move, such as “knight to f3”.');
  }

  private describe(san: string): string {
    if (san.startsWith('O-O-O')) return 'castles queenside';
    if (san.startsWith('O-O')) return 'castles kingside';
    const names: Record<string, string> = { N: 'knight', B: 'bishop', R: 'rook', Q: 'queen', K: 'king' };
    const square = san.match(/[a-h][1-8](?!.*[a-h][1-8])/)?.[0] ?? '';
    return `${names[san.charAt(0)] ?? 'pawn'} ${san.includes('x') ? 'takes on' : 'to'} ${square}`;
  }

  private speak(text: string): void {
    if (!this.settings.speak || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(text));
  }

  private setStatus(message: string): void {
    this.status.textContent = message;
  }
}

const root = document.getElementById('blindfold-page');
if (root) new BlindfoldTrainingPage(root);

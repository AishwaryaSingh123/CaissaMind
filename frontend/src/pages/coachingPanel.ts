/**
 * TECHNICAL: XSS-safe AI Champion Coach UI hook for gameReview and analysis pages.
 * Renders all model output strictly via textContent (never innerHTML).
 * Connects to /api/coaching/ask using the existing coaching.api.ts client.
 *
 * Wave: 3 | Frontend coaching hook
 */

import { askCoach } from '../api/coaching.api';

export interface CoachingPanelOptions {
  containerId?: string;
  getCurrentFen?: () => string | undefined;
  getGameId?: () => string | undefined;
  getUserId?: () => string;
}

export function initCoachingPanel(options: CoachingPanelOptions = {}): void {
  const containerId = options.containerId || 'ai-coach-panel';
  const container = document.getElementById(containerId);
  if (!container) return;

  const form = container.querySelector('form') as HTMLFormElement | null;
  const input = container.querySelector('input, textarea') as HTMLInputElement | HTMLTextAreaElement | null;
  const output = container.querySelector('[data-coach-output]') as HTMLElement | null;
  const moveBadge = container.querySelector('[data-coach-move]') as HTMLElement | null;
  const submitBtn = container.querySelector('button[type="submit"]') as HTMLButtonElement | null;

  if (!form || !input || !output) return;

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const prompt = input.value.trim();
    if (!prompt) return;

    output.textContent = 'Consulting your coach...';
    if (moveBadge) moveBadge.textContent = '';
    if (submitBtn) submitBtn.disabled = true;

    try {
      const response = await askCoach({
        userId: options.getUserId ? options.getUserId() : '',
        gameId: options.getGameId ? options.getGameId() : undefined,
        userFen: options.getCurrentFen ? options.getCurrentFen() : undefined,
        prompt,
      });
      output.textContent = response.summary || 'No coaching response available.';
      if (moveBadge && response.recommendation?.suggestedMoveSAN) {
        moveBadge.textContent = `Suggested: ${response.recommendation.suggestedMoveSAN}`;
      }
    } catch {
      output.textContent = 'Coach service is currently unavailable.';
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}

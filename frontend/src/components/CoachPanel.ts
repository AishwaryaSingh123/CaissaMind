import { Badge, type BadgeTone } from './Badge';
import { Card } from './Card';
import { h, type Child } from './dom';
import { Icon } from './icons';

export interface CoachMessage {
  coach: string;
  text: string;
  /** For example "Great move". */
  verdict?: { text: string; tone: BadgeTone };
  actions?: Child[];
}

export function CoachPanel(message: CoachMessage): HTMLElement {
  return Card(
    null,
    h(
      'div',
      { class: 'coach-head' },
      Icon('coach'),
      h('strong', {}, message.coach),
      message.verdict && Badge(message.verdict.text, message.verdict.tone),
    ),
    h('p', {}, message.text),
    message.actions && h('div', { class: 'btn-row' }, ...message.actions),
  );
}

import { h } from './dom';
import { Icon, type IconName } from './icons';

export interface ButtonOptions {
  /** Starts with a verb, for example "Play move". */
  label: string;
  /** Use "primary" once per view. */
  kind?: 'primary' | 'secondary' | 'text' | 'danger';
  icon?: IconName;
  /** Shows only the icon. The label is still read out. */
  iconOnly?: boolean;
  type?: 'button' | 'submit';
  disabled?: boolean;
  onClick?: () => void;
}

export function Button(options: ButtonOptions): HTMLButtonElement {
  const { label, kind = 'secondary', icon, iconOnly = false, type = 'button', disabled = false, onClick } = options;
  const classes = ['btn', kind !== 'secondary' && `btn-${kind}`, iconOnly && 'btn-icon'].filter(Boolean).join(' ');
  return h(
    'button',
    {
      class: classes,
      type,
      disabled,
      'aria-label': iconOnly ? label : null,
      title: iconOnly ? label : null,
      onclick: onClick ? () => onClick() : null,
    },
    icon && Icon(icon),
    !iconOnly && label,
  );
}

import { h, uniqueId, type Child } from './dom';

export interface FieldOptions {
  label: string;
  hint?: string;
  placeholder?: string;
  /** Sits beside the input, for example an icon button. */
  after?: Child;
}

export interface FieldHandle {
  element: HTMLElement;
  input: HTMLInputElement;
  /** Shows an error under the input, or clears it with null. */
  setError(message: string | null): void;
}

export function Field(options: FieldOptions): FieldHandle {
  const id = uniqueId('field');
  const hintId = `${id}-hint`;
  const errorId = `${id}-error`;
  const input = h('input', {
    class: 'field-input',
    id,
    type: 'text',
    placeholder: options.placeholder,
    autocomplete: 'off',
    autocapitalize: 'off',
    spellcheck: 'false',
    'aria-describedby': options.hint ? `${hintId} ${errorId}` : errorId,
  });
  const error = h('p', { class: 'field-error', id: errorId, role: 'alert', hidden: true });

  return {
    input,
    element: h(
      'div',
      { class: 'field' },
      h('label', { class: 'field-label', for: id }, options.label),
      h('div', { class: 'field-row' }, input, options.after),
      options.hint && h('p', { class: 'field-hint', id: hintId }, options.hint),
      error,
    ),
    setError(message) {
      error.textContent = message ?? '';
      error.hidden = !message;
      if (message) input.setAttribute('aria-invalid', 'true');
      else input.removeAttribute('aria-invalid');
    },
  };
}

export interface Choice<T extends string> {
  value: T;
  label: string;
}

/** A labelled group of radio buttons. */
export function ChoiceField<T extends string>(
  label: string,
  choices: Choice<T>[],
  selected: T,
  onChange: (value: T) => void,
): HTMLFieldSetElement {
  const name = uniqueId('choice');
  return h(
    'fieldset',
    { class: 'field' },
    h('legend', { class: 'field-label' }, label),
    h(
      'div',
      { class: 'choices' },
      ...choices.map((choice) =>
        h(
          'label',
          { class: 'choice' },
          h('input', {
            type: 'radio',
            name,
            value: choice.value,
            checked: choice.value === selected,
            onchange: () => onChange(choice.value),
          }),
          choice.label,
        ),
      ),
    ),
  );
}

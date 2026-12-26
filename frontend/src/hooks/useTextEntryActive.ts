import { useEffect, useState } from 'react';

const NON_TEXT_INPUT_TYPES = new Set([
  'button',
  'checkbox',
  'color',
  'file',
  'image',
  'radio',
  'range',
  'reset',
  'submit',
]);

// Smallest viewport shrink taken for an on-screen keyboard (browser toolbars are smaller).
const KEYBOARD_MIN_HEIGHT = 120;
// Wait before reporting the end of typing. Tapping Send blurs the input first: changing
// the layout at once would move the button from under the finger and lose the tap.
export const TEXT_ENTRY_END_DELAY_MS = 300;

function isTextEntry(target: EventTarget | null): boolean {
  if (target instanceof HTMLInputElement) {
    return !NON_TEXT_INPUT_TYPES.has(target.type) && !target.readOnly && !target.disabled;
  }
  if (target instanceof HTMLTextAreaElement) return !target.readOnly && !target.disabled;
  return target instanceof HTMLElement && target.isContentEditable;
}

function viewportHeight(): number {
  return window.visualViewport?.height ?? window.innerHeight;
}

/**
 * True while the user is typing: a text field has focus and its on-screen keyboard was not
 * dismissed. Focus is the main signal because inside an iframe (Home Assistant) iOS does not
 * report the keyboard through the viewport. Where the viewport does shrink, growing back means
 * the keyboard was closed with the field still focused (Android's back button).
 */
export function useTextEntryActive(): boolean {
  const [active, setActive] = useState(false);

  useEffect(() => {
    let focused = false;
    let sawKeyboard = false;
    let fullHeight = viewportHeight();
    let width = window.innerWidth;
    let endTimer: number | undefined;

    const start = () => {
      window.clearTimeout(endTimer);
      setActive(true);
    };
    const end = () => {
      window.clearTimeout(endTimer);
      endTimer = window.setTimeout(() => setActive(false), TEXT_ENTRY_END_DELAY_MS);
    };

    const onFocusIn = (event: FocusEvent) => {
      focused = isTextEntry(event.target);
      if (focused) start();
      else end();
    };
    const onFocusOut = () => {
      focused = false;
      end();
    };
    const onResize = () => {
      const height = viewportHeight();
      if (window.innerWidth !== width) {
        // Rotated: the old full height means nothing any more.
        width = window.innerWidth;
        fullHeight = height;
        sawKeyboard = false;
        return;
      }
      fullHeight = Math.max(fullHeight, height);
      if (fullHeight - height >= KEYBOARD_MIN_HEIGHT) {
        sawKeyboard = true;
        if (focused) start();
      } else if (sawKeyboard) {
        sawKeyboard = false;
        end();
      }
    };

    document.addEventListener('focusin', onFocusIn);
    document.addEventListener('focusout', onFocusOut);
    window.addEventListener('resize', onResize);
    window.visualViewport?.addEventListener('resize', onResize);
    return () => {
      window.clearTimeout(endTimer);
      document.removeEventListener('focusin', onFocusIn);
      document.removeEventListener('focusout', onFocusOut);
      window.removeEventListener('resize', onResize);
      window.visualViewport?.removeEventListener('resize', onResize);
    };
  }, []);

  return active;
}

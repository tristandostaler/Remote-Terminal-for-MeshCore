import { useState } from 'react';
import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { SuggestInput } from '../components/ui/suggest-input';

const MODELS = [
  { value: 'deepseek-v4-pro', label: 'DeepSeek V4 Pro (default)' },
  { value: 'deepseek-flash', label: 'DeepSeek Flash (faster, cheaper)' },
];

function Field({ initial = '', onKeyDown }: { initial?: string; onKeyDown?: () => void }) {
  const [value, setValue] = useState(initial);
  return (
    <SuggestInput
      aria-label="Model"
      value={value}
      onValueChange={setValue}
      suggestions={MODELS}
      onKeyDown={onKeyDown}
    />
  );
}

const field = () => screen.getByRole('combobox', { name: 'Model' });

describe('SuggestInput', () => {
  it('offers every choice when opened on a saved value, and picks one', () => {
    render(<Field initial="deepseek-flash" />);
    fireEvent.click(field());
    expect(screen.getAllByRole('option')).toHaveLength(2);
    fireEvent.click(screen.getByText('DeepSeek V4 Pro (default)'));
    expect(field()).toHaveValue('deepseek-v4-pro');
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('narrows the list by value or label while typing, and accepts other text', () => {
    render(<Field />);
    fireEvent.change(field(), { target: { value: 'faster' } });
    expect(screen.getAllByRole('option')).toHaveLength(1);
    fireEvent.change(field(), { target: { value: 'my-own-model' } });
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(field()).toHaveValue('my-own-model');
  });

  it('picks with the keyboard and leaves other Enter presses to the caller', () => {
    const onKeyDown = vi.fn();
    render(<Field onKeyDown={onKeyDown} />);
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    fireEvent.keyDown(field(), { key: 'Enter' });
    expect(field()).toHaveValue('deepseek-v4-pro');
    expect(onKeyDown).not.toHaveBeenCalled();
    fireEvent.keyDown(field(), { key: 'Enter' });
    expect(onKeyDown).toHaveBeenCalledTimes(1);
  });

  it('opens from the arrow and closes on Escape or a press outside', () => {
    render(<Field />);
    fireEvent.click(screen.getByRole('button', { name: 'Show suggestions' }));
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    fireEvent.keyDown(field(), { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
    fireEvent.click(field());
    fireEvent.pointerDown(document.body);
    expect(screen.queryByRole('listbox')).toBeNull();
  });
});

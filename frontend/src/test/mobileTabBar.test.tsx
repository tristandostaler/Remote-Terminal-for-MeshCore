import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { MobileTabBar } from '../components/MobileTabBar';
import type { Conversation } from '../types';
import { TEXT_ENTRY_END_DELAY_MS } from '../hooks/useTextEntryActive';

function renderBar(overrides: Partial<Parameters<typeof MobileTabBar>[0]> = {}) {
  const props = {
    activeType: 'channel' as const,
    showSettings: false,
    unreadCounts: {},
    mentions: {},
    onChatsTap: vi.fn(),
    onToolsTap: vi.fn(),
    onOpenPage: vi.fn(),
    onToggleSettings: vi.fn(),
    ...overrides,
  };
  render(
    <>
      <textarea aria-label="Message" />
      <input type="checkbox" aria-label="Option" />
      <MobileTabBar {...props} />
    </>
  );
  return props;
}

const bar = () => screen.getByRole('navigation', { name: 'Main' });

describe('MobileTabBar', () => {
  it('opens each destination', () => {
    const onOpenPage = vi.fn<(page: Conversation) => void>();
    const props = renderBar({ onOpenPage });
    fireEvent.click(screen.getByRole('button', { name: 'Chats' }));
    fireEvent.click(screen.getByRole('button', { name: 'Tools' }));
    fireEvent.click(screen.getByRole('button', { name: 'Assistant' }));
    fireEvent.click(screen.getByRole('button', { name: 'Map' }));
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }));

    expect(props.onChatsTap).toHaveBeenCalledOnce();
    expect(props.onToolsTap).toHaveBeenCalledOnce();
    expect(onOpenPage.mock.calls.map(([page]) => page.type)).toEqual(['assistant', 'map']);
    expect(props.onToggleSettings).toHaveBeenCalledOnce();
  });

  it('marks only Settings as current while settings cover a page', () => {
    renderBar({ activeType: 'map', showSettings: true });
    expect(screen.getByRole('button', { name: 'Settings' })).toHaveAttribute(
      'aria-current',
      'page'
    );
    expect(screen.getByRole('button', { name: 'Map' })).not.toHaveAttribute('aria-current');
    expect(screen.getByRole('button', { name: 'Chats' })).not.toHaveAttribute('aria-current');
  });

  it.each([
    ['search', 'Tools'],
    ['statistics', 'Tools'],
    ['map', 'Map'],
    ['assistant', 'Assistant'],
    ['contact', 'Chats'],
  ] as const)('marks only one tab as current on the %s page', (activeType, label) => {
    renderBar({ activeType });
    const current = screen
      .getAllByRole('button')
      .filter((button) => button.getAttribute('aria-current') === 'page');
    expect(current).toEqual([screen.getByRole('button', { name: label })]);
  });

  it('shows the total unread count on Chats', () => {
    renderBar({ unreadCounts: { 'channel-a': 60, 'contact-b': 45 } });
    expect(screen.getByRole('button', { name: 'Chats, 105 unread' })).toHaveTextContent('99+');
  });

  describe('while typing', () => {
    const originalHeight = window.innerHeight;
    const setHeight = (height: number) => {
      Object.defineProperty(window, 'innerHeight', { value: height, configurable: true });
      fireEvent(window, new Event('resize'));
    };

    beforeEach(() => {
      vi.useFakeTimers();
    });
    afterEach(() => {
      vi.useRealTimers();
      Object.defineProperty(window, 'innerHeight', { value: originalHeight, configurable: true });
    });

    it('hides, and comes back only after a delay so the tap that ended typing lands', () => {
      renderBar();
      act(() => screen.getByLabelText('Message').focus());
      expect(bar()).toHaveClass('hidden');

      act(() => screen.getByLabelText('Message').blur());
      expect(bar()).toHaveClass('hidden');
      act(() => vi.advanceTimersByTime(TEXT_ENTRY_END_DELAY_MS));
      expect(bar()).not.toHaveClass('hidden');
    });

    it('stays for controls that open no keyboard', () => {
      renderBar();
      act(() => screen.getByLabelText('Option').focus());
      expect(bar()).not.toHaveClass('hidden');
    });

    it('comes back when the keyboard closes with the field still focused', () => {
      renderBar();
      act(() => screen.getByLabelText('Message').focus());
      act(() => setHeight(originalHeight - 300));
      act(() => setHeight(originalHeight));
      act(() => vi.advanceTimersByTime(TEXT_ENTRY_END_DELAY_MS));
      expect(bar()).not.toHaveClass('hidden');

      act(() => setHeight(originalHeight - 300));
      expect(bar()).toHaveClass('hidden');
    });
  });
});

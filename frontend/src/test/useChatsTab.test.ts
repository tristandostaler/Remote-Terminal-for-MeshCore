import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useChatsTab } from '../hooks/useChatsTab';
import type { Channel, Contact, Conversation } from '../types';

const CHANNEL: Conversation = { type: 'channel', id: 'AA', name: '#test' };
const CONTACT: Conversation = { type: 'contact', id: 'bb', name: 'Bob' };
const STATISTICS: Conversation = { type: 'statistics', id: 'statistics', name: 'Statistics' };
const MAP: Conversation = { type: 'map', id: 'map', name: 'Node Map' };
const SEARCH: Conversation = { type: 'search', id: 'search', name: 'Message Search' };

function setup(first: Conversation | null) {
  const spies = {
    onSelectConversation: vi.fn(),
    onCloseSettingsView: vi.fn(),
    onLeaveSettingsForPage: vi.fn(),
    onOpenList: vi.fn(),
  };
  const base = {
    activeConversation: first,
    showSettings: false,
    channels: [{ key: 'AA' }] as Channel[],
    contacts: [{ public_key: 'bb' }] as Contact[],
    ...spies,
  };
  const { result, rerender } = renderHook((props: typeof base) => useChatsTab(props), {
    initialProps: base,
  });
  return {
    ...spies,
    show: (changes: Partial<typeof base>) => rerender({ ...base, ...changes }),
    tap: () => result.current(),
  };
}

describe('useChatsTab', () => {
  it.each([CHANNEL, CONTACT])(
    'goes back to the open $type from another tab, then opens the list',
    (page) => {
      const t = setup(page);
      t.show({ activeConversation: SEARCH });
      t.show({ activeConversation: MAP });
      t.tap();
      expect(t.onSelectConversation).toHaveBeenCalledExactlyOnceWith(page);
      expect(t.onOpenList).not.toHaveBeenCalled();

      t.show({ activeConversation: page });
      t.tap();
      expect(t.onOpenList).toHaveBeenCalledOnce();
      expect(t.onSelectConversation).toHaveBeenCalledOnce();
    }
  );

  it('goes back to the chat from a tool page', () => {
    const t = setup(CHANNEL);
    t.show({ activeConversation: STATISTICS });
    t.tap();
    expect(t.onSelectConversation).toHaveBeenCalledExactlyOnceWith(CHANNEL);
    expect(t.onOpenList).not.toHaveBeenCalled();
  });

  it('only closes settings when they cover the chat', () => {
    const t = setup(CHANNEL);
    t.show({ showSettings: true });
    t.tap();
    expect(t.onCloseSettingsView).toHaveBeenCalledOnce();
    expect(t.onOpenList).not.toHaveBeenCalled();
    expect(t.onSelectConversation).not.toHaveBeenCalled();
  });

  it('goes back to the chat when settings cover another tab', () => {
    const t = setup(CHANNEL);
    t.show({ activeConversation: MAP });
    t.show({ activeConversation: MAP, showSettings: true });
    t.tap();
    expect(t.onLeaveSettingsForPage).toHaveBeenCalledOnce();
    expect(t.onCloseSettingsView).not.toHaveBeenCalled();
    expect(t.onSelectConversation).toHaveBeenCalledExactlyOnceWith(CHANNEL);
  });

  it('opens the list when no chat was open yet', () => {
    const t = setup(MAP);
    t.tap();
    expect(t.onOpenList).toHaveBeenCalledOnce();
    expect(t.onSelectConversation).not.toHaveBeenCalled();
  });

  it.each([
    [CHANNEL, { channels: [] }],
    [CONTACT, { contacts: [] }],
  ])('opens the list when the $type was deleted meanwhile', (page, changes) => {
    const t = setup(page);
    t.show({ activeConversation: MAP, ...changes });
    t.tap();
    expect(t.onOpenList).toHaveBeenCalledOnce();
    expect(t.onSelectConversation).not.toHaveBeenCalled();
  });
});

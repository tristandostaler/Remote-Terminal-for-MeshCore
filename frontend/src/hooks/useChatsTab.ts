import { useCallback, useEffect, useRef } from 'react';

import type { Channel, Contact, Conversation } from '../types';

/** Pages with their own tab in MobileTabBar. Everything else is reached from the Chats list. */
export function isUnderChatsTab(type: Conversation['type'] | undefined): boolean {
  return type !== 'search' && type !== 'assistant' && type !== 'map';
}

interface UseChatsTabArgs {
  activeConversation: Conversation | null;
  showSettings: boolean;
  channels: Channel[];
  contacts: Contact[];
  onSelectConversation: (conversation: Conversation) => void;
  onCloseSettingsView: () => void;
  onLeaveSettingsForPage: () => void;
  onOpenList: () => void;
}

/**
 * What a tap on the phone's Chats tab does: from another tab, go back to the chat (or tool page)
 * that was open; when already there, or when there is nothing to go back to, open the list.
 */
export function useChatsTab({
  activeConversation,
  showSettings,
  channels,
  contacts,
  onSelectConversation,
  onCloseSettingsView,
  onLeaveSettingsForPage,
  onOpenList,
}: UseChatsTabArgs): () => void {
  const lastPageRef = useRef<Conversation | null>(null);
  useEffect(() => {
    if (activeConversation && isUnderChatsTab(activeConversation.type)) {
      lastPageRef.current = activeConversation;
    }
  }, [activeConversation]);

  return useCallback(() => {
    if (activeConversation && isUnderChatsTab(activeConversation.type)) {
      // Settings only cover the page, so closing them is enough to go back to it.
      if (showSettings) onCloseSettingsView();
      else onOpenList();
      return;
    }

    const last = lastPageRef.current;
    // The chat may have been deleted while another tab was open.
    const stillExists =
      last?.type === 'channel'
        ? channels.some((channel) => channel.key === last.id)
        : last?.type === 'contact'
          ? contacts.some((contact) => contact.public_key === last.id)
          : last !== null;
    if (last && stillExists) {
      if (showSettings) onLeaveSettingsForPage();
      onSelectConversation(last);
      return;
    }

    // Closing settings also closes the drawer, so open it afterwards.
    if (showSettings) onCloseSettingsView();
    onOpenList();
  }, [
    activeConversation,
    showSettings,
    channels,
    contacts,
    onSelectConversation,
    onCloseSettingsView,
    onLeaveSettingsForPage,
    onOpenList,
  ]);
}

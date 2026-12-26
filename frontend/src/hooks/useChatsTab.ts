import { useCallback, useEffect, useRef } from 'react';

import type { Channel, Contact, Conversation } from '../types';

/** Whether the Chats tab is the current one: a conversation, or nothing open yet. */
export function isChat(type: Conversation['type'] | undefined): boolean {
  return type === undefined || type === 'channel' || type === 'contact';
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
 * What a tap on the phone's Chats tab does: from another tab, go back to the chat that
 * was open; when already there, or when there is nothing to go back to, open the list.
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
  const lastChatRef = useRef<Conversation | null>(null);
  useEffect(() => {
    if (activeConversation && isChat(activeConversation.type)) {
      lastChatRef.current = activeConversation;
    }
  }, [activeConversation]);

  return useCallback(() => {
    if (activeConversation && isChat(activeConversation.type)) {
      // Settings only cover the page, so closing them is enough to go back to it.
      if (showSettings) onCloseSettingsView();
      else onOpenList();
      return;
    }

    const last = lastChatRef.current;
    // The chat may have been deleted while another tab was open.
    const stillExists =
      last?.type === 'channel'
        ? channels.some((channel) => channel.key === last.id)
        : last?.type === 'contact'
          ? contacts.some((contact) => contact.public_key === last.id)
          : false;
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

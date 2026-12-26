import type { ReactNode } from 'react';
import { Map, MessageSquare, Settings, Sparkles, Wrench } from 'lucide-react';

import { isChat } from '../hooks/useChatsTab';
import { getTotalUnreadCount } from '../hooks/useFaviconBadge';
import { useTextEntryActive } from '../hooks/useTextEntryActive';
import type { Conversation } from '../types';
import { cn } from '@/lib/utils';

interface MobileTabBarProps {
  activeType: Conversation['type'] | undefined;
  showSettings: boolean;
  unreadCounts: Record<string, number>;
  mentions: Record<string, boolean>;
  onChatsTap: () => void;
  onToolsTap: () => void;
  onOpenPage: (page: Conversation) => void;
  onToggleSettings: () => void;
}

const ASSISTANT: Conversation = { type: 'assistant', id: 'assistant', name: 'Assistant' };
const MAP: Conversation = { type: 'map', id: 'map', name: 'Node Map' };

/** Phone navigation along the bottom. Hidden while typing, to leave the room to the keyboard. */
export function MobileTabBar({
  activeType,
  showSettings,
  unreadCounts,
  mentions,
  onChatsTap,
  onToolsTap,
  onOpenPage,
  onToggleSettings,
}: MobileTabBarProps) {
  const typing = useTextEntryActive();
  const unread = getTotalUnreadCount(unreadCounts);
  const hasMention = Object.values(mentions).some(Boolean);
  const pageType = showSettings ? undefined : activeType;
  const onChats = !showSettings && isChat(activeType);
  // Every page without a tab of its own is one of the tools.
  const onTools =
    !showSettings && !isChat(activeType) && activeType !== 'assistant' && activeType !== 'map';

  const tab = (
    label: string,
    icon: ReactNode,
    active: boolean,
    onClick: () => void,
    options: { ariaLabel?: string; highlighted?: boolean } = {}
  ) => (
    <button
      type="button"
      onClick={onClick}
      aria-label={options.ariaLabel}
      aria-current={active ? 'page' : undefined}
      className={cn(
        'flex min-w-0 flex-col items-center justify-end gap-0.5 rounded-lg py-1 text-[0.6875rem] font-semibold transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring',
        active || options.highlighted ? 'text-primary' : 'text-muted-foreground'
      )}
    >
      {icon}
      <span className="max-w-full truncate">{label}</span>
    </button>
  );

  return (
    <nav
      aria-label="Main"
      className={cn(
        'grid shrink-0 grid-cols-5 border-t border-border bg-card px-1.5 py-1 md:hidden',
        typing && 'hidden'
      )}
    >
      {tab(
        'Chats',
        <span className="relative">
          <MessageSquare className="h-5 w-5" aria-hidden="true" />
          {unread > 0 && (
            <span
              className={cn(
                'absolute -top-1.5 left-3 min-w-4 rounded-full px-1 text-center text-[0.625rem] leading-4',
                hasMention
                  ? 'bg-badge-mention text-badge-mention-foreground'
                  : 'bg-badge-unread text-badge-unread-foreground'
              )}
              aria-hidden="true"
            >
              {unread > 99 ? '99+' : unread}
            </span>
          )}
        </span>,
        onChats,
        onChatsTap,
        { ariaLabel: unread > 0 ? `Chats, ${unread} unread` : 'Chats' }
      )}
      {tab('Tools', <Wrench className="h-5 w-5" aria-hidden="true" />, onTools, onToolsTap)}
      {tab(
        'Assistant',
        <span className="grid h-7 w-10 place-items-center rounded-full bg-primary text-primary-foreground">
          <Sparkles className="h-4 w-4" aria-hidden="true" />
        </span>,
        pageType === 'assistant',
        () => onOpenPage(ASSISTANT),
        { highlighted: true }
      )}
      {tab('Map', <Map className="h-5 w-5" aria-hidden="true" />, pageType === 'map', () =>
        onOpenPage(MAP)
      )}
      {tab(
        'Settings',
        <Settings className="h-5 w-5" aria-hidden="true" />,
        showSettings,
        onToggleSettings
      )}
    </nav>
  );
}

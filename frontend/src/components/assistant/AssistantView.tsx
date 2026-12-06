/**
 * AI assistant workspace (#assistant): chat, scheduled tasks, provider settings.
 *
 * The backend runs the whole tool loop inside one POST and answers when the
 * assistant has replied or needs approval. While that request is in flight the
 * view polls the conversation so tool steps appear as they happen.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Bot,
  CalendarClock,
  Check,
  ChevronDown,
  ChevronRight,
  Loader2,
  Menu,
  MessageSquareText,
  Plus,
  Send,
  Sparkles,
  Trash2,
  Wrench,
  X,
} from 'lucide-react';

import { api } from '../../api';
import type {
  AssistantContentBlock,
  AssistantConversation,
  AssistantConversationSummary,
  AssistantSettings,
  Channel,
  Contact,
} from '../../types';
import { cn } from '@/lib/utils';
import { Button } from '../ui/button';
import { toast } from '../ui/sonner';
import { AssistantMarkdown } from './AssistantMarkdown';
import { AssistantSettingsPanel } from './AssistantSettingsPanel';
import { AssistantTasksPanel, browserTimeZone } from './AssistantTasksPanel';

const TABS = [
  { id: 'chat', label: 'Chat' },
  { id: 'tasks', label: 'Scheduled' },
  { id: 'settings', label: 'Settings' },
] as const;
type Tab = (typeof TABS)[number]['id'];

const SUGGESTIONS = [
  { icon: MessageSquareText, text: 'Summarize the Public channel for the past 24 hours' },
  { icon: BarChart3, text: 'Which repeaters and nodes were most active today?' },
  { icon: CalendarClock, text: "Send 'Good morning mesh!' on Public every day at 8:00" },
  {
    icon: Bot,
    text: 'Write a bot that answers !uptime with how long this server has been running',
  },
];

/** "now", "5m", "3h", "Yesterday", "Mar 4" for the conversation list. */
function relativeTime(ts: number): string {
  const diff = Date.now() / 1000 - ts;
  if (diff < 60) return 'now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m`;
  if (diff < 86_400) return `${Math.floor(diff / 3600)}h`;
  if (diff < 2 * 86_400) return 'Yesterday';
  if (diff < 7 * 86_400) {
    return new Date(ts * 1000).toLocaleDateString(undefined, { weekday: 'short' });
  }
  return new Date(ts * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

const POLL_MS = 1500;

/** Text shown for a tool result block (string or block list). */
function resultText(content: unknown): string {
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    return content
      .map((part) => (part && typeof part === 'object' && 'text' in part ? String(part.text) : ''))
      .join('\n');
  }
  return content == null ? '' : JSON.stringify(content);
}

type ChatItem =
  | { kind: 'user'; key: string; text: string }
  | { kind: 'assistant'; key: string; text: string }
  | {
      kind: 'tool';
      key: string;
      name: string;
      input: Record<string, unknown>;
      result?: string;
      isError?: boolean;
    };

/** Flatten stored provider-format messages into what the chat shows. */
function toChatItems(conversation: AssistantConversation | null): ChatItem[] {
  if (!conversation) return [];
  const results = new Map<string, AssistantContentBlock>();
  for (const message of conversation.messages) {
    for (const block of message.content) {
      if (block.type === 'tool_result' && block.tool_use_id) results.set(block.tool_use_id, block);
    }
  }
  const items: ChatItem[] = [];
  for (const message of conversation.messages) {
    message.content.forEach((block, i) => {
      const key = `${message.id}-${i}`;
      if (block.type === 'text' && typeof block.text === 'string') {
        if (message.role === 'user') {
          if (block.text.startsWith('<context>')) return;
          items.push({ kind: 'user', key, text: block.text });
        } else if (block.text.trim()) {
          items.push({ kind: 'assistant', key, text: block.text });
        }
      } else if (block.type === 'tool_use' && block.id) {
        const result = results.get(block.id);
        items.push({
          kind: 'tool',
          key,
          name: block.name ?? 'tool',
          input: (block.input as Record<string, unknown>) ?? {},
          result: result ? resultText(result.content) : undefined,
          isError: result?.is_error === true,
        });
      }
    });
  }
  return items;
}

function ToolStep({ item }: { item: Extract<ChatItem, { kind: 'tool' }> }) {
  const [open, setOpen] = useState(false);
  const inputPreview = JSON.stringify(item.input);
  return (
    <div className="max-w-full rounded-lg border border-border/70 bg-muted/30 text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="flex min-h-[2rem] w-full items-center gap-1.5 px-2.5 py-1.5 text-left text-muted-foreground hover:text-foreground"
      >
        {open ? <ChevronDown className="h-3 w-3" /> : <ChevronRight className="h-3 w-3" />}
        <Wrench className="h-3 w-3" aria-hidden="true" />
        <span className="font-mono">{item.name}</span>
        <span className="hidden truncate opacity-70 sm:inline">
          {inputPreview === '{}' ? '' : inputPreview.slice(0, 120)}
        </span>
        <span className="ml-auto flex-shrink-0">
          {item.result === undefined ? (
            <span className="text-warning">pending</span>
          ) : item.isError ? (
            <span className="text-destructive">error</span>
          ) : (
            <Check className="h-3 w-3 text-success" />
          )}
        </span>
      </button>
      {open && (
        <div className="space-y-1 border-t border-border/70 px-2 py-1.5">
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-all font-mono">
            {JSON.stringify(item.input, null, 2)}
          </pre>
          {item.result !== undefined && (
            <pre
              className={cn(
                'max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono',
                item.isError && 'text-destructive'
              )}
            >
              {item.result}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}

function ConversationList({
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
  onClose,
}: {
  conversations: AssistantConversationSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onClose?: () => void;
}) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 p-2">
        <Button className="flex-1" onClick={onNew}>
          <Plus className="mr-1 h-4 w-4" aria-hidden="true" />
          New chat
        </Button>
        {onClose && (
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            onClick={onClose}
            aria-label="Close conversations"
          >
            <X className="h-4 w-4" />
          </Button>
        )}
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-2">
        {conversations.length === 0 && (
          <li className="px-2 py-6 text-center text-xs text-muted-foreground">
            No conversations yet
          </li>
        )}
        {conversations.map((c) => (
          <li key={c.id}>
            <div
              className={cn(
                'group flex items-center gap-1 rounded-lg pr-1 text-sm transition-colors',
                c.id === activeId ? 'bg-accent text-accent-foreground' : 'hover:bg-accent/50'
              )}
            >
              <button
                type="button"
                className="min-w-0 flex-1 px-2.5 py-2 text-left"
                onClick={() => onSelect(c.id)}
                title={c.title || 'New chat'}
              >
                <span className="block truncate">{c.title || 'New chat'}</span>
                <span className="mt-0.5 flex items-center gap-1.5 text-[0.6875rem] text-muted-foreground">
                  {c.origin === 'task' && (
                    <span className="inline-flex items-center gap-0.5 rounded bg-info/15 px-1 text-info">
                      <CalendarClock className="h-2.5 w-2.5" aria-hidden="true" />
                      Scheduled run
                    </span>
                  )}
                  {relativeTime(c.updated_at)}
                </span>
              </button>
              <button
                type="button"
                className="flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-md text-muted-foreground transition-opacity hover:text-destructive md:opacity-0 md:focus-visible:opacity-100 md:group-hover:opacity-100"
                onClick={() => onDelete(c.id)}
                aria-label="Delete conversation"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function AssistantView({
  channels,
  contacts,
}: {
  channels: Channel[];
  contacts: Contact[];
}) {
  const [tab, setTab] = useState<Tab>('chat');
  const [settings, setSettings] = useState<AssistantSettings | null>(null);
  const [conversations, setConversations] = useState<AssistantConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [conversation, setConversation] = useState<AssistantConversation | null>(null);
  const [draft, setDraft] = useState('');
  const [optimistic, setOptimistic] = useState<string | null>(null);
  // Message count when the optimistic bubble was added: once polling brings in
  // the stored copy, the count grows and the optimistic bubble steps aside.
  const optimisticBase = useRef(0);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showList, setShowList] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const timezone = useMemo(() => browserTimeZone(), []);

  const refreshList = useCallback(async () => {
    try {
      setConversations(await api.getAssistantConversations());
    } catch {
      // the list is a convenience; the chat itself reports errors
    }
  }, []);

  useEffect(() => {
    void api
      .getAssistantSettings()
      .then(setSettings)
      .catch(() => setSettings(null));
    void refreshList();
  }, [refreshList]);

  useEffect(() => {
    if (!activeId) {
      setConversation(null);
      return;
    }
    const controller = new AbortController();
    api
      .getAssistantConversation(activeId, controller.signal)
      .then(setConversation)
      .catch(() => undefined);
    return () => controller.abort();
  }, [activeId]);

  // Poll while the backend works on this conversation (our own request or another tab's).
  const polling = working || conversation?.busy === true;
  useEffect(() => {
    if (!polling || !activeId) return;
    const timer = window.setInterval(() => {
      api
        .getAssistantConversation(activeId)
        .then((c) => {
          setConversation(c);
          if (!working && !c.busy) void refreshList();
        })
        .catch(() => undefined);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [polling, activeId, working, refreshList]);

  const items = useMemo(() => toChatItems(conversation), [conversation]);

  // Grow the composer with its content, up to max-h.
  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${el.scrollHeight}px`;
  }, [draft]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    // An empty chat starts at the top so the welcome is fully visible.
    el.scrollTop = items.length === 0 && optimistic === null ? 0 : el.scrollHeight;
  }, [items.length, optimistic, working, conversation?.pending_tool_calls.length]);

  const noKey = settings !== null && !settings.ready;
  const providerLabel = settings
    ? settings.provider === 'deepseek'
      ? `DeepSeek · ${settings.deepseek_model}`
      : settings.provider === 'gemini'
        ? `Gemini · ${settings.gemini_model}`
        : `Claude · ${settings.model}`
    : '';

  const runAction = async (action: (id: string) => Promise<AssistantConversation>) => {
    setError(null);
    setWorking(true);
    let id = activeId;
    try {
      if (!id) {
        const created = await api.createAssistantConversation();
        id = created.id;
        setActiveId(created.id);
        setConversation(created);
      }
      const updated = await action(id);
      setConversation(updated);
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setError(message);
      if (id) {
        api
          .getAssistantConversation(id)
          .then(setConversation)
          .catch(() => undefined);
      }
    } finally {
      setOptimistic(null);
      setWorking(false);
      void refreshList();
    }
  };

  const send = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || working) return;
    setDraft('');
    optimisticBase.current = conversation?.messages.length ?? 0;
    setOptimistic(trimmed);
    void runAction((id) => api.sendAssistantMessage(id, trimmed, timezone));
  };

  const resolve = (approve: boolean) => {
    if (working) return;
    void runAction((id) => api.resolveAssistantApproval(id, approve, timezone));
  };

  const newChat = () => {
    setActiveId(null);
    setConversation(null);
    setError(null);
    setShowList(false);
    setTab('chat');
  };

  const deleteConversation = async (id: string) => {
    if (!window.confirm('Delete this conversation?')) return;
    try {
      await api.deleteAssistantConversation(id);
      if (id === activeId) newChat();
      await refreshList();
    } catch (err) {
      toast.error('Could not delete', {
        description: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const openConversation = (id: string) => {
    setActiveId(id);
    setError(null);
    setShowList(false);
    setTab('chat');
  };

  const showOptimistic =
    optimistic !== null && (conversation?.messages.length ?? 0) <= optimisticBase.current;
  const pending = conversation?.pending_tool_calls ?? [];
  const awaitingApproval = !working && pending.some((p) => p.needs_approval);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex items-center gap-2 border-b border-border px-3 py-2 sm:gap-3 sm:px-4 sm:py-2.5">
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <div className="flex h-7 w-7 flex-shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
            <Sparkles className="h-4 w-4" aria-hidden="true" />
          </div>
          <div className="min-w-0">
            <h2 className="text-base font-semibold leading-tight tracking-tight">Assistant</h2>
            {providerLabel && (
              <p className="hidden truncate text-[0.6875rem] leading-tight text-muted-foreground sm:block">
                {providerLabel}
              </p>
            )}
          </div>
        </div>
        <div className="flex-shrink-0">
          <div role="tablist" className="inline-flex gap-0.5 rounded-lg bg-muted p-[3px]">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={tab === t.id}
                onClick={() => setTab(t.id)}
                className={cn(
                  'whitespace-nowrap rounded-md px-2.5 py-1 text-sm font-medium transition-colors sm:px-3.5',
                  tab === t.id
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                {t.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      {tab === 'settings' && <AssistantSettingsPanel settings={settings} onSaved={setSettings} />}
      {tab === 'tasks' && (
        <AssistantTasksPanel
          channels={channels}
          contacts={contacts}
          onOpenConversation={(id) => {
            openConversation(id);
            void refreshList();
          }}
        />
      )}
      {tab === 'chat' && (
        <div className="relative flex min-h-0 flex-1">
          {showList && (
            <button
              type="button"
              aria-label="Close conversations"
              className="absolute inset-0 z-10 bg-black/40 md:hidden"
              onClick={() => setShowList(false)}
            />
          )}
          <aside
            className={cn(
              'w-[17rem] max-w-[85%] flex-shrink-0 border-r border-border bg-background md:w-64',
              'absolute inset-y-0 left-0 z-20 md:static md:block',
              showList ? 'block shadow-xl' : 'hidden'
            )}
          >
            <ConversationList
              conversations={conversations}
              activeId={activeId}
              onSelect={openConversation}
              onNew={newChat}
              onDelete={(id) => void deleteConversation(id)}
              onClose={() => setShowList(false)}
            />
          </aside>

          <div className="flex min-w-0 flex-1 flex-col">
            <div className="flex items-center gap-1 border-b border-border px-2 py-1 md:hidden">
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setShowList(true)}
                aria-label="Conversations"
              >
                <Menu className="h-4 w-4" />
              </Button>
              <span className="min-w-0 flex-1 truncate text-sm font-medium">
                {conversation?.title || 'New chat'}
              </span>
              <Button variant="ghost" size="icon" onClick={newChat} aria-label="New chat">
                <Plus className="h-4 w-4" />
              </Button>
            </div>

            <div ref={scrollRef} className="flex-1 overflow-y-auto">
              <div className="mx-auto flex max-w-3xl flex-col gap-3 p-4">
                {noKey && (
                  <div className="flex items-start gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-sm">
                    <AlertTriangle className="mt-0.5 h-4 w-4 flex-shrink-0 text-warning" />
                    <div>
                      {settings?.provider === 'deepseek'
                        ? 'Sign in with your DeepSeek account or add a DeepSeek API key in'
                        : settings?.provider === 'gemini'
                          ? 'Add a free Gemini API key from Google AI Studio in'
                          : 'Add a Claude API key in'}{' '}
                      <button
                        type="button"
                        className="font-medium underline"
                        onClick={() => setTab('settings')}
                      >
                        Settings
                      </button>{' '}
                      to start using the assistant.
                    </div>
                  </div>
                )}

                {items.length === 0 && !showOptimistic && (
                  <div className="flex flex-col items-center gap-5 py-6 text-center sm:py-12">
                    <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                      <Sparkles className="h-6 w-6" aria-hidden="true" />
                    </div>
                    <div className="space-y-1.5">
                      <h3 className="text-lg font-semibold tracking-tight">
                        What can I do for your mesh?
                      </h3>
                      <p className="mx-auto max-w-md text-sm text-muted-foreground">
                        I can read messages and statistics, send messages, schedule work, write bots
                        and change settings
                        {settings?.require_approval !== false ? ' — with your approval' : ''}.
                      </p>
                    </div>
                    <div className="grid w-full gap-2 sm:grid-cols-2">
                      {SUGGESTIONS.map(({ icon: Icon, text }) => (
                        <button
                          key={text}
                          type="button"
                          onClick={() => send(text)}
                          disabled={working || noKey}
                          className="flex items-start gap-2.5 rounded-xl border border-border bg-card p-3 text-left text-sm shadow-sm transition-colors hover:border-primary/40 hover:bg-accent disabled:pointer-events-none disabled:opacity-50"
                        >
                          <Icon
                            className="mt-0.5 h-4 w-4 flex-shrink-0 text-primary"
                            aria-hidden="true"
                          />
                          <span>{text}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {items.map((item) => {
                  if (item.kind === 'user') {
                    return (
                      <div key={item.key} className="flex justify-end">
                        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-foreground shadow-sm">
                          {item.text}
                        </div>
                      </div>
                    );
                  }
                  if (item.kind === 'assistant') {
                    return (
                      <div key={item.key} className="max-w-[95%]">
                        <AssistantMarkdown text={item.text} />
                      </div>
                    );
                  }
                  return <ToolStep key={item.key} item={item} />;
                })}

                {showOptimistic && (
                  <div className="flex justify-end">
                    <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-br-md bg-primary px-3.5 py-2 text-sm text-primary-foreground shadow-sm opacity-80">
                      {optimistic}
                    </div>
                  </div>
                )}

                {awaitingApproval && (
                  <div className="space-y-2.5 rounded-xl border border-warning/50 bg-warning/5 p-3 shadow-sm">
                    <p className="flex items-center gap-1.5 text-sm font-medium">
                      <AlertTriangle className="h-4 w-4 text-warning" aria-hidden="true" />
                      The assistant wants to:
                    </p>
                    <ul className="space-y-1.5">
                      {pending
                        .filter((p) => p.needs_approval)
                        .map((p) => (
                          <li
                            key={p.id}
                            className="whitespace-pre-wrap break-words rounded bg-background px-2 py-1.5 font-mono text-xs"
                          >
                            {p.summary}
                          </li>
                        ))}
                    </ul>
                    <div className="flex justify-end gap-2">
                      <Button
                        variant="outline"
                        className="flex-1 sm:flex-none"
                        onClick={() => resolve(false)}
                      >
                        <X className="mr-1 h-4 w-4" aria-hidden="true" />
                        Decline
                      </Button>
                      <Button className="flex-1 sm:flex-none" onClick={() => resolve(true)}>
                        <Check className="mr-1 h-4 w-4" aria-hidden="true" />
                        Approve
                      </Button>
                    </div>
                  </div>
                )}

                {(working || conversation?.busy) && (
                  <div className="flex items-center gap-2 text-xs text-muted-foreground">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Working…
                  </div>
                )}

                {error && (
                  <div className="rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive">
                    {error}
                  </div>
                )}
              </div>
            </div>

            <form
              className="border-t border-border bg-background p-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] sm:p-3"
              onSubmit={(e) => {
                e.preventDefault();
                send(draft);
              }}
            >
              <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-input bg-card p-1.5 pl-3 shadow-sm focus-within:ring-1 focus-within:ring-ring">
                <textarea
                  ref={inputRef}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      send(draft);
                    }
                  }}
                  rows={1}
                  enterKeyHint="send"
                  aria-label="Message the assistant"
                  placeholder={awaitingApproval ? 'Reply, or approve above…' : 'Ask the assistant…'}
                  disabled={working}
                  className="max-h-40 min-h-[2.25rem] flex-1 resize-none bg-transparent py-1.5 text-base leading-6 placeholder:text-muted-foreground focus:outline-none md:text-sm"
                />
                <Button
                  type="submit"
                  size="icon"
                  className="h-9 w-9 flex-shrink-0 rounded-xl"
                  disabled={working || !draft.trim()}
                  aria-label="Send"
                >
                  {working ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Send className="h-4 w-4" />
                  )}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

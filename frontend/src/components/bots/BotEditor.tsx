import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react';
import { ArrowLeft, Copy, Play, Plus, Trash2, X } from 'lucide-react';

import { api } from '../../api';
import type {
  Bot,
  BotRun,
  BotScopeSelection,
  BotSettingsSchemaField,
  BotTestResponse,
  BotUiTrigger,
  BotUpdatePayload,
  Channel,
  Contact,
} from '../../types';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { toast } from '../ui/sonner';
import {
  isUnjoinedChannel,
  isUnknownRoom,
  roomContacts,
  scopeChannelLabel,
  scopeRoomLabel,
} from '../../utils/botScope';
import { cn } from '@/lib/utils';
import { BotTriggerChips } from './BotsView';
import { LlmModelFiles } from './LlmModelFiles';

const BotCodeEditor = lazy(() =>
  import('../BotCodeEditor').then((m) => ({ default: m.BotCodeEditor }))
);

const EDITOR_TABS = [
  { id: 'settings', label: 'Settings' },
  { id: 'triggers', label: 'Triggers' },
  { id: 'code', label: 'Code' },
  { id: 'test', label: 'Test' },
  { id: 'activity', label: 'Activity' },
] as const;

type EditorTab = (typeof EDITOR_TABS)[number]['id'];

type ScopeMode = 'all' | 'only' | 'except';

/**
 * Channels and rooms are the same selection over different key spaces, so the
 * editor drives both halves of `scope` through one pair of readers and one
 * builder. Only the fallback differs: a missing `channels` key is every channel,
 * while a missing `rooms` key is no room — rooms are opt-in, which is what the
 * backend does with it too.
 */
function scopeModeOf(
  selection: BotScopeSelection | undefined,
  fallback: ScopeMode = 'all'
): ScopeMode {
  if (typeof selection === 'object' && selection !== null) {
    if (selection.only) return 'only';
    if (selection.except) return 'except';
  }
  if (selection === 'all') return 'all';
  return fallback;
}

function scopeListOf(selection: BotScopeSelection | undefined): string[] {
  if (typeof selection === 'object' && selection !== null) {
    return selection.only ?? selection.except ?? [];
  }
  return [];
}

function buildSelection(mode: ScopeMode, keys: string[]): BotScopeSelection {
  if (mode === 'only') return { only: keys };
  if (mode === 'except') return { except: keys };
  return 'all';
}

/** Renders `backticked` spans as inline code — bot descriptions name commands. */
function withInlineCode(text: string) {
  return text.split('`').map((part, index) =>
    index % 2 === 1 ? (
      <code key={index} className="font-mono text-[0.75rem] bg-muted rounded px-1 py-0.5">
        {part}
      </code>
    ) : (
      part
    )
  );
}

function SectionTitle({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="mb-2.5">
      <h3 className="text-base font-semibold tracking-tight">{title}</h3>
      {hint && <p className="text-[0.8125rem] text-muted-foreground mt-0.5">{hint}</p>}
    </div>
  );
}

const REDACTED_SECRET = '__REMOTE_TERM_REDACTED__';

async function copyText(text: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(text);
    return;
  }
  const textarea = document.createElement('textarea');
  textarea.value = text;
  textarea.style.position = 'fixed';
  textarea.style.opacity = '0';
  document.body.appendChild(textarea);
  textarea.focus();
  textarea.select();
  try {
    if (!document.execCommand('copy')) throw new Error('Copy was rejected by the browser');
  } finally {
    textarea.remove();
  }
}

export function resolveGeneratedUrl(
  template: string,
  schema: BotSettingsSchemaField[],
  settings: Record<string, unknown>
): string {
  const settingFields = new Map(
    schema
      .filter((field) => field.type !== 'generated_url')
      .map((field) => [field.key, field] as const)
  );
  return template.replace(/\{([^{}]+)\}/g, (placeholder, key: string, offset: number) => {
    const settingField = settingFields.get(key);
    if (!settingField) return placeholder;
    const value = settings[key] ?? settingField.default;
    const resolved = value == null || value === REDACTED_SECRET ? '' : String(value).trim();
    const queryStart = template.indexOf('?');
    const parameterStart = Math.max(template.lastIndexOf('&', offset), queryStart);
    const equals = template.indexOf('=', parameterStart);
    return queryStart >= 0 && offset > queryStart && equals >= parameterStart && equals < offset
      ? encodeURIComponent(resolved)
      : resolved;
  });
}

export function validateGeneratedUrl(
  template: string,
  schema: BotSettingsSchemaField[],
  settings: Record<string, unknown>
): string | null {
  for (const field of schema) {
    if (field.type === 'generated_url' || !template.includes(`{${field.key}}`)) continue;
    const value = settings[field.key] ?? field.default;
    if (value == null || value === REDACTED_SECRET || String(value).trim() === '') {
      return `${field.label} is required`;
    }
  }
  try {
    const parsed = new URL(resolveGeneratedUrl(template, schema, settings));
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return 'URL must use HTTP or HTTPS';
    }
  } catch {
    return 'URL is not valid';
  }
  return null;
}

/** Entries of a `contact_list` value; text written by an older version splits like the backend does. */
export function contactListEntries(value: unknown): string[] {
  const raw = Array.isArray(value) ? value.map(String) : String(value ?? '').split(/[\s,;]+/);
  return raw.map((entry) => entry.trim()).filter(Boolean);
}

// Mirrors app/bots/api.py contact_listed: shorter prefixes never match anyone.
const MIN_CONTACT_PREFIX = 6;

/** Why an entry cannot be added, or null when it can. */
export function contactEntryError(entry: string, existing: string[]): string | null {
  if (entry !== '*' && !new RegExp(`^[0-9a-f]{${MIN_CONTACT_PREFIX},64}$`, 'i').test(entry)) {
    return `Enter a public key (or a prefix of at least ${MIN_CONTACT_PREFIX} hex characters), or * for everyone`;
  }
  if (existing.some((key) => key.toLowerCase() === entry.toLowerCase())) {
    return 'Already in the list';
  }
  return null;
}

/** A list of contacts: type or pick a key, Add, and remove each with its X. */
function ContactListField({
  field,
  value,
  contacts,
  onChange,
}: {
  field: BotSettingsSchemaField;
  value: unknown;
  contacts: Contact[];
  onChange: (value: unknown) => void;
}) {
  const [draft, setDraft] = useState('');
  const [error, setError] = useState<string | null>(null);
  const entries = contactListEntries(value ?? field.default);
  const inputId = `bot-setting-${field.key}`;
  const listId = `${inputId}-contacts`;

  const nameOf = (entry: string) => {
    if (entry === '*') return 'Every contact';
    const lowered = entry.toLowerCase();
    const matches = contacts.filter((c) => c.public_key.toLowerCase().startsWith(lowered));
    if (matches.length === 1) return matches[0].name || null;
    return matches.length > 1 ? `${matches.length} contacts match this prefix` : null;
  };

  const add = () => {
    const entry = draft.trim();
    if (!entry) return;
    const problem = contactEntryError(entry, entries);
    setError(problem);
    if (problem) return;
    onChange([...entries, entry.toLowerCase()]);
    setDraft('');
  };

  return (
    <div>
      <label htmlFor={inputId} className="block text-xs text-muted-foreground mb-1">
        {field.label}
      </label>
      <div className="flex gap-2">
        <Input
          id={inputId}
          list={listId}
          value={draft}
          placeholder="Public key, or pick a contact"
          onChange={(e) => {
            setDraft(e.target.value);
            setError(null);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault();
              add();
            }
          }}
          className="h-8 font-mono text-[0.8125rem]"
        />
        <datalist id={listId}>
          {contacts.map((contact) => (
            <option key={contact.public_key} value={contact.public_key}>
              {contact.name || contact.public_key.slice(0, 12)}
            </option>
          ))}
        </datalist>
        <Button type="button" variant="outline" size="sm" className="h-8 shrink-0" onClick={add}>
          <Plus className="h-3.5 w-3.5 mr-1" />
          Add
        </Button>
      </div>
      {error && <div className="text-[0.6875rem] text-destructive mt-1">{error}</div>}
      {entries.length > 0 && (
        <ul className="mt-2 space-y-1">
          {entries.map((entry) => {
            const name = nameOf(entry);
            return (
              <li
                key={entry}
                className="flex items-center gap-2 rounded-md border border-input bg-muted px-2.5 py-1"
              >
                <div className="min-w-0 flex-1">
                  {name && <div className="text-[0.8125rem] truncate">{name}</div>}
                  {entry !== '*' && (
                    <code className="block font-mono text-[0.6875rem] text-muted-foreground break-all">
                      {entry}
                    </code>
                  )}
                </div>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="h-6 w-6 shrink-0 p-0"
                  aria-label={`Remove ${name || entry}`}
                  onClick={() => onChange(entries.filter((key) => key !== entry))}
                >
                  <X className="h-3.5 w-3.5" />
                </Button>
              </li>
            );
          })}
        </ul>
      )}
      {field.help && (
        <div className="text-[0.6875rem] text-muted-foreground mt-1">{field.help}</div>
      )}
    </div>
  );
}

/** Renders one settings_schema field bound to the settings draft. */
function SchemaField({
  field,
  value,
  schema,
  settings,
  contacts,
  onChange,
}: {
  field: BotSettingsSchemaField;
  value: unknown;
  schema: BotSettingsSchemaField[];
  settings: Record<string, unknown>;
  contacts: Contact[];
  onChange: (value: unknown) => void;
}) {
  const [revealed, setRevealed] = useState(false);
  const current =
    field.type === 'password' && value === REDACTED_SECRET
      ? ''
      : (value ?? field.default ?? (field.type === 'bool' ? false : ''));

  if (field.type === 'generated_url') {
    const generatedUrl = resolveGeneratedUrl(field.template, schema, settings);
    return (
      <div>
        <div className="text-xs text-muted-foreground mb-1">{field.label}</div>
        {field.help && (
          <div className="text-[0.6875rem] text-muted-foreground mb-1.5">{field.help}</div>
        )}
        <div className="flex items-start gap-2 rounded-md border border-input bg-muted px-3 py-2">
          <code className="min-w-0 flex-1 font-mono text-xs break-all select-all">
            {generatedUrl}
          </code>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-7 shrink-0 px-2"
            onClick={async () => {
              try {
                await copyText(generatedUrl);
                toast.success(`${field.label} copied`);
              } catch (error) {
                toast.error('Copy failed', {
                  description: error instanceof Error ? error.message : undefined,
                });
              }
            }}
          >
            <Copy className="h-3.5 w-3.5 mr-1" />
            {field.copy_label ?? 'Copy'}
          </Button>
          {field.testable && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="h-7 shrink-0 px-2"
              onClick={() => {
                const error = validateGeneratedUrl(field.template, schema, settings);
                if (error) toast.error(error);
                else toast.success('URL is complete and valid; no request was sent');
              }}
            >
              {field.test_label ?? 'Test URL'}
            </Button>
          )}
        </div>
        {field.warning && (
          <div className="mt-2 rounded-md border border-destructive/60 bg-destructive/10 p-3 text-xs text-destructive">
            {field.warning}
          </div>
        )}
      </div>
    );
  }

  if (field.type === 'contact_list') {
    return <ContactListField field={field} value={value} contacts={contacts} onChange={onChange} />;
  }

  if (field.type === 'section') {
    return (
      <div className="pt-2 first:pt-0 border-t border-border first:border-t-0">
        <div className="text-[0.6875rem] uppercase tracking-wider text-muted-foreground font-medium pt-2">
          {field.label}
        </div>
        {field.help && (
          <div className="text-[0.6875rem] text-muted-foreground mt-0.5">{field.help}</div>
        )}
      </div>
    );
  }

  if (field.type === 'textarea') {
    const inputId = `bot-setting-${field.key}`;
    return (
      <div>
        <label htmlFor={inputId} className="block text-xs text-muted-foreground mb-1">
          {field.label}
        </label>
        <textarea
          id={inputId}
          value={String(current)}
          onChange={(e) => onChange(e.target.value)}
          rows={4}
          className="w-full rounded-md border border-input bg-transparent px-2.5 py-1.5 text-[0.8125rem] resize-y"
        />
        {field.help && (
          <div className="text-[0.6875rem] text-muted-foreground mt-1">{field.help}</div>
        )}
      </div>
    );
  }

  if (field.type === 'bool') {
    return (
      <div>
        <label className="flex items-center gap-2.5 cursor-pointer">
          <input
            type="checkbox"
            checked={Boolean(current)}
            onChange={(e) => onChange(e.target.checked)}
            className="w-4 h-4 rounded border-input accent-primary"
          />
          <span className="text-[0.8125rem]">{field.label}</span>
        </label>
        {field.help && (
          <div className="text-[0.6875rem] text-muted-foreground mt-1 ml-[1.625rem]">
            {field.help}
          </div>
        )}
      </div>
    );
  }

  if (field.type === 'select') {
    const inputId = `bot-setting-${field.key}`;
    const chosen = (field.options ?? []).find((opt) => opt.value === String(current));
    return (
      <div>
        <label htmlFor={inputId} className="block text-xs text-muted-foreground mb-1">
          {field.label}
        </label>
        <select
          id={inputId}
          value={String(current)}
          onChange={(e) => onChange(e.target.value)}
          className="h-8 w-full rounded-md border border-input bg-transparent px-2.5 text-[0.8125rem]"
        >
          {(field.options ?? []).map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        {chosen?.description && (
          <div className="text-[0.6875rem] text-foreground/80 mt-1.5 rounded-md border border-input bg-muted px-2.5 py-1.5">
            {chosen.description}
          </div>
        )}
        {field.help && (
          <div className="text-[0.6875rem] text-muted-foreground mt-1">{field.help}</div>
        )}
      </div>
    );
  }

  const isNumber = field.type === 'int' || field.type === 'float' || field.type === 'number';
  return (
    <div>
      <div className="text-xs text-muted-foreground mb-1">{field.label}</div>
      <div className="flex gap-2">
        <Input
          type={
            field.type === 'password' && !revealed
              ? 'password'
              : isNumber
                ? 'number'
                : field.type === 'url'
                  ? 'url'
                  : 'text'
          }
          value={String(current)}
          min={field.min}
          max={field.max}
          step={field.type === 'float' ? 'any' : undefined}
          onChange={(e) => {
            if (field.type === 'int')
              onChange(e.target.value === '' ? '' : parseInt(e.target.value, 10) || 0);
            else if (field.type === 'float' || field.type === 'number')
              onChange(e.target.value === '' ? '' : parseFloat(e.target.value) || 0);
            else onChange(e.target.value);
          }}
          className="h-8 text-[0.8125rem]"
        />
        {field.type === 'password' && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-8 px-2 text-xs"
            onClick={() => setRevealed((r) => !r)}
          >
            {revealed ? 'Hide' : 'Reveal'}
          </Button>
        )}
      </div>
      {field.help && (
        <div className="text-[0.6875rem] text-muted-foreground mt-1">{field.help}</div>
      )}
    </div>
  );
}

interface BotEditorProps {
  botId: string;
  channels: Channel[];
  contacts: Contact[];
  onBack: () => void;
  onDeleted: () => void;
}

export function BotEditor({ botId, channels, contacts, onBack, onDeleted }: BotEditorProps) {
  const [bot, setBot] = useState<Bot | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tab, setTab] = useState<EditorTab>('settings');
  const [saving, setSaving] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [nameDraft, setNameDraft] = useState('');

  // Draft state
  const [code, setCode] = useState('');
  const [enabled, setEnabled] = useState(false);
  const [scopeMode, setScopeMode] = useState<ScopeMode>('all');
  const [scopeList, setScopeList] = useState<string[]>([]);
  const [roomMode, setRoomMode] = useState<ScopeMode>('only');
  const [roomList, setRoomList] = useState<string[]>([]);
  const [respondToDms, setRespondToDms] = useState(true);
  const [adminOnly, setAdminOnly] = useState(false);
  const [isPrivate, setIsPrivate] = useState(false);
  const [cooldown, setCooldown] = useState('0');
  const [perUserCooldown, setPerUserCooldown] = useState('0');
  const [queueThreshold, setQueueThreshold] = useState('0');
  const [timeLimit, setTimeLimit] = useState('10');
  const [settings, setSettings] = useState<Record<string, unknown>>({});
  const [uiTriggers, setUiTriggers] = useState<BotUiTrigger[]>([]);
  const [newKeyword, setNewKeyword] = useState('');
  const [newCron, setNewCron] = useState('');
  const [cronPreview, setCronPreview] = useState<string | null>(null);

  // Test tab state
  const [testText, setTestText] = useState('');
  const [testWhere, setTestWhere] = useState<'channel' | 'dm' | 'room'>('channel');
  const [testSender, setTestSender] = useState('TestUser');
  const [testRunning, setTestRunning] = useState(false);
  const [transcript, setTranscript] = useState<
    { input: string; where: 'channel' | 'dm' | 'room'; response: BotTestResponse }[]
  >([]);

  // Activity tab state
  const [runs, setRuns] = useState<BotRun[]>([]);

  const applyBot = useCallback((loaded: Bot) => {
    setBot(loaded);
    setCode(loaded.code);
    setEnabled(loaded.enabled);
    setScopeMode(scopeModeOf(loaded.scope?.channels));
    setScopeList(scopeListOf(loaded.scope?.channels));
    setRoomMode(scopeModeOf(loaded.scope?.rooms, 'only'));
    setRoomList(scopeListOf(loaded.scope?.rooms));
    setRespondToDms(loaded.respond_to_dms);
    setAdminOnly(loaded.admin_only);
    setIsPrivate(loaded.private);
    setCooldown(String(loaded.cooldown_seconds));
    setPerUserCooldown(String(loaded.per_user_cooldown_seconds));
    setQueueThreshold(String(loaded.queue_threshold_seconds));
    setTimeLimit(String(loaded.timeout_seconds));
    setSettings({ ...loaded.settings });
    setUiTriggers([...loaded.ui_triggers]);
    setDirty(false);
  }, []);

  useEffect(() => {
    api
      .getBot(botId)
      .then((loaded) => {
        applyBot(loaded);
        setTestText(loaded.declared_keywords[0] ?? '');
      })
      .catch((err: unknown) =>
        setLoadError(err instanceof Error ? err.message : 'Failed to load bot')
      );
  }, [botId, applyBot]);

  useEffect(() => {
    if (tab !== 'activity') return;
    api
      .getBotRuns(botId, 50)
      .then(setRuns)
      .catch(() => setRuns([]));
  }, [tab, botId]);

  const markDirty = () => setDirty(true);

  const buildScope = (): Bot['scope'] => ({
    channels: buildSelection(scopeMode, scopeList),
    rooms: buildSelection(roomMode, roomList),
  });

  const handleSave = async (overrideEnabled?: boolean) => {
    if (!bot) return;
    setSaving(true);
    const payload: BotUpdatePayload = {
      code,
      enabled: overrideEnabled ?? enabled,
      scope: buildScope(),
      respond_to_dms: respondToDms,
      admin_only: adminOnly,
      private: isPrivate,
      cooldown_seconds: parseFloat(cooldown) || 0,
      per_user_cooldown_seconds: parseFloat(perUserCooldown) || 0,
      queue_threshold_seconds: parseFloat(queueThreshold) || 0,
      timeout_seconds: Math.min(120, Math.max(1, parseFloat(timeLimit) || 10)),
      settings,
      ui_triggers: uiTriggers,
    };
    try {
      const updated = await api.updateBot(bot.id, payload);
      applyBot(updated);
      toast.success(`${updated.name} saved`);
    } catch (err) {
      toast.error('Save failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    } finally {
      setSaving(false);
    }
  };

  const handleRename = async () => {
    setRenaming(false);
    const next = nameDraft.trim();
    if (!bot || !next || next === bot.name) return;
    try {
      const updated = await api.updateBot(bot.id, { name: next });
      // Adopt only the new name — leave any unsaved code/settings/scope drafts
      // in this session untouched (a full applyBot would reset them).
      setBot((prev) => (prev ? { ...prev, name: updated.name } : updated));
      toast.success(`Renamed to ${updated.name}`);
    } catch (err) {
      toast.error('Rename failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    }
  };

  const handleReset = async () => {
    if (!bot) return;
    try {
      const updated = await api.resetBot(bot.id);
      applyBot(updated);
      toast.success(`${updated.name} restored to the built-in version`);
    } catch (err) {
      toast.error('Reset failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    }
  };

  const handleDelete = async () => {
    if (!bot) return;
    if (!confirmDelete) {
      setConfirmDelete(true);
      return;
    }
    try {
      await api.deleteBot(bot.id);
      toast.success(`${bot.name} deleted`);
      onDeleted();
    } catch (err) {
      toast.error('Delete failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    }
  };

  const handleRunTest = async () => {
    if (!bot || !testText.trim()) return;
    setTestRunning(true);
    // Test runs store no messages, so a bot that reads a DM's history (tinyllm)
    // gets the panel's earlier DM exchanges instead. Clearing the transcript
    // starts that conversation over.
    const dmTranscript =
      testWhere === 'dm'
        ? transcript
            .filter((entry) => entry.where === 'dm')
            .flatMap((entry) => [
              { text: entry.input, outgoing: false },
              ...entry.response.replies.map((reply) => ({ text: reply.text, outgoing: true })),
            ])
            .slice(-200)
        : [];
    try {
      const response = await api.testBot(bot.id, {
        text: testText,
        is_dm: testWhere === 'dm',
        is_room: testWhere === 'room',
        sender_name: testSender || 'TestUser',
        transcript: dmTranscript,
      });
      setTranscript((prev) => [...prev, { input: testText, where: testWhere, response }]);
    } catch (err) {
      toast.error('Test run failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    } finally {
      setTestRunning(false);
    }
  };

  const handleAddKeyword = () => {
    const kw = newKeyword.trim().toLowerCase();
    if (!kw) return;
    if (uiTriggers.some((t) => t.kind === 'keyword' && t.spec === kw)) return;
    // The code owns the words it declares — the engine ignores an extra keyword
    // that collides with one, so say why instead of saving a chip that is inert.
    if (bot?.declared_keywords.some((declared) => declared.toLowerCase() === kw)) {
      toast.error(`'${kw}' is already declared in this bot's code`);
      return;
    }
    setUiTriggers((prev) => [...prev, { kind: 'keyword', spec: kw }]);
    setNewKeyword('');
    markDirty();
  };

  const handleAddCron = async () => {
    const cron = newCron.trim();
    if (!cron) return;
    try {
      const result = await api.validateCron(cron);
      if (!result.valid) {
        setCronPreview(null);
        toast.error(`Invalid cron: ${result.error}`);
        return;
      }
      setUiTriggers((prev) => [...prev, { kind: 'cron', spec: cron }]);
      setNewCron('');
      setCronPreview(null);
      markDirty();
    } catch (err) {
      toast.error('Cron validation failed', {
        description: err instanceof Error ? err.message : undefined,
      });
    }
  };

  useEffect(() => {
    const cron = newCron.trim();
    if (!cron) {
      setCronPreview(null);
      return;
    }
    const handle = setTimeout(() => {
      api
        .validateCron(cron)
        .then((result) => {
          if (!result.valid) {
            setCronPreview(result.error ? `invalid: ${result.error}` : 'invalid');
          } else {
            const runs = result.next_runs
              .slice(0, 3)
              .map((ts) =>
                new Date(ts * 1000).toLocaleString([], {
                  weekday: 'short',
                  hour: '2-digit',
                  minute: '2-digit',
                })
              )
              .join(', ');
            setCronPreview(runs ? `next: ${runs}` : 'never fires');
          }
        })
        .catch(() => setCronPreview(null));
    }, 350);
    return () => clearTimeout(handle);
  }, [newCron]);

  const hashtagChannels = useMemo(() => channels.filter((c) => c.key), [channels]);
  const unjoinedScopeLabels = useMemo(
    () =>
      scopeList
        .filter((key) => isUnjoinedChannel(key, channels))
        .map((key) => scopeChannelLabel(key, channels)),
    [scopeList, channels]
  );
  const knownRooms = useMemo(() => roomContacts(contacts), [contacts]);

  if (loadError) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center gap-3 text-muted-foreground">
        <div>{loadError}</div>
        <Button variant="outline" size="sm" onClick={onBack}>
          Back to Bots
        </Button>
      </div>
    );
  }

  if (!bot) {
    return (
      <div className="flex-1 flex items-center justify-center text-muted-foreground">
        Loading bot…
      </div>
    );
  }

  const genericCronHandler = bot.declared_crons.length === 0 && code.includes('on_cron()');

  return (
    <div className="flex-1 flex flex-col min-h-0">
      {/* Editor header — stacks into two rows below md so Save and the other
          actions stay reachable */}
      <div className="flex flex-col gap-2 md:flex-row md:items-center md:gap-2.5 px-4 py-2.5 border-b border-border flex-shrink-0">
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 min-w-0 md:flex-1">
          <button
            type="button"
            onClick={onBack}
            className="text-muted-foreground hover:text-foreground transition-colors flex-shrink-0"
            aria-label="Back to bots"
          >
            <ArrowLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={onBack}
            className="text-[0.8125rem] text-muted-foreground hover:text-foreground"
          >
            Bots
          </button>
          <span className="text-[0.8125rem] text-muted-foreground">/</span>
          {renaming ? (
            <Input
              value={nameDraft}
              autoFocus
              onChange={(e) => setNameDraft(e.target.value)}
              onFocus={(e) => e.currentTarget.select()}
              onBlur={() => void handleRename()}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  e.preventDefault();
                  e.currentTarget.blur();
                }
                if (e.key === 'Escape') {
                  e.preventDefault();
                  setRenaming(false);
                }
              }}
              aria-label="Bot name"
              className="h-7 w-44 text-base font-semibold"
            />
          ) : (
            <button
              type="button"
              onClick={() => {
                setNameDraft(bot.name);
                setRenaming(true);
              }}
              className="font-semibold text-base tracking-tight hover:text-foreground/80 cursor-text max-w-full truncate"
              title="Click to rename"
            >
              {bot.name}
            </button>
          )}
          <span className="text-[0.625rem] uppercase tracking-wider bg-muted text-muted-foreground rounded px-1.5 py-0.5 whitespace-nowrap">
            {bot.category}
          </span>
          {bot.builtin_key && (
            <span className="text-[0.6875rem] bg-info/15 text-info rounded-full px-2 py-0.5 whitespace-nowrap">
              built-in {bot.builtin_version ?? ''}
              {bot.modified ? ' · modified' : ''}
            </span>
          )}
          {dirty && (
            <span className="text-[0.6875rem] text-warning whitespace-nowrap">unsaved changes</span>
          )}
        </div>
        <div className="flex items-center gap-2.5 flex-shrink-0">
          <label className="flex items-center gap-2 cursor-pointer text-xs text-muted-foreground">
            <input
              type="checkbox"
              checked={enabled}
              onChange={(e) => {
                setEnabled(e.target.checked);
                markDirty();
              }}
              className="w-4 h-4 rounded border-input accent-primary"
            />
            Enabled
          </label>
          {bot.builtin_key && (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 px-2 text-xs"
              onClick={() => void handleReset()}
            >
              Reset to default
            </Button>
          )}
          {bot.deletable && (
            <Button
              variant="outline"
              size="sm"
              className="h-7 border-destructive/50 text-destructive hover:bg-destructive/10"
              onClick={() => void handleDelete()}
              onBlur={() => setConfirmDelete(false)}
            >
              {confirmDelete ? 'Confirm delete' : 'Delete'}
            </Button>
          )}
          <Button size="sm" className="h-7" onClick={() => void handleSave()} disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </div>

      {/* Sub-tab bar — the tab strip scrolls horizontally when it cannot fit */}
      <div className="flex items-center gap-3 px-4 py-2 border-b border-border flex-shrink-0">
        <div className="max-w-full overflow-x-auto">
          <div className="inline-flex gap-0.5 bg-muted rounded-lg p-[3px]">
            {EDITOR_TABS.map((entry) => (
              <button
                key={entry.id}
                type="button"
                onClick={() => setTab(entry.id)}
                className={cn(
                  'px-3.5 py-1 rounded-md text-sm font-medium transition-colors whitespace-nowrap',
                  tab === entry.id
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground'
                )}
              >
                {entry.label}
              </button>
            ))}
          </div>
        </div>
        <div className="flex-1" />
        <span className="hidden md:block text-[0.6875rem] text-muted-foreground">
          Runs in-process · 10s timeout · sends spaced by the engine
        </span>
      </div>

      {/* ── Settings ── */}
      {tab === 'settings' && (
        <div className="flex-1 min-h-0 overflow-y-auto p-4 flex flex-col gap-6">
          {(bot.description || bot.long_description) && (
            <div className="max-w-3xl">
              <SectionTitle title="What this bot does" />
              {bot.description && (
                <p className="text-[0.8125rem] leading-relaxed">
                  {withInlineCode(bot.description)}
                </p>
              )}
              {bot.long_description && (
                <p className="text-[0.8125rem] text-muted-foreground leading-relaxed mt-1.5 whitespace-pre-line">
                  {withInlineCode(bot.long_description)}
                </p>
              )}
            </div>
          )}
          <div className="flex flex-col md:flex-row gap-8">
            <div className="flex-1 max-w-md flex flex-col gap-5">
              <div>
                <SectionTitle
                  title="Where it runs"
                  hint="Which conversations this bot listens to. Triggers still apply. New bots start on #bot / #bots plus DMs and no room server, so they stay off Public and out of rooms until you pick one."
                />
                <div className="text-[0.6875rem] uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
                  Channels
                </div>
                <div
                  className="inline-flex gap-0.5 bg-muted rounded-lg p-[3px] mb-2.5"
                  role="group"
                  aria-label="Channels"
                >
                  {(['all', 'only', 'except'] as const).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => {
                        setScopeMode(mode);
                        markDirty();
                      }}
                      className={cn(
                        'px-3 py-1 rounded-md text-xs transition-colors',
                        scopeMode === mode
                          ? 'bg-background text-foreground shadow-sm'
                          : 'text-muted-foreground hover:text-foreground'
                      )}
                    >
                      {mode === 'all' ? 'All channels' : mode === 'only' ? 'Only…' : 'All except…'}
                    </button>
                  ))}
                </div>
                {scopeMode !== 'all' && (
                  <div className="flex flex-wrap gap-1.5 mb-2">
                    {scopeList.map((key) => {
                      const label = scopeChannelLabel(key, channels);
                      const unjoined = isUnjoinedChannel(key, channels);
                      return (
                        <span
                          key={key}
                          title={
                            unjoined
                              ? `${label} is not on this node — join it to let the bot answer there`
                              : undefined
                          }
                          className={cn(
                            'inline-flex items-center gap-1.5 text-xs rounded-md px-2 py-1',
                            unjoined
                              ? 'bg-muted text-muted-foreground'
                              : 'bg-primary/10 text-primary'
                          )}
                        >
                          {label}
                          {unjoined && <span className="text-[0.625rem]">not joined</span>}
                          <button
                            type="button"
                            onClick={() => {
                              setScopeList((prev) => prev.filter((k) => k !== key));
                              markDirty();
                            }}
                            aria-label={`Remove ${label}`}
                          >
                            <X className="h-3 w-3 opacity-70" />
                          </button>
                        </span>
                      );
                    })}
                    <select
                      value=""
                      onChange={(e) => {
                        if (e.target.value && !scopeList.includes(e.target.value)) {
                          setScopeList((prev) => [...prev, e.target.value]);
                          markDirty();
                        }
                      }}
                      className="h-7 rounded-md border border-dashed border-input bg-transparent px-2 text-xs text-muted-foreground"
                    >
                      <option value="">+ Add channel</option>
                      {hashtagChannels
                        .filter((c) => !scopeList.includes(c.key))
                        .map((c) => (
                          <option key={c.key} value={c.key}>
                            {c.name}
                          </option>
                        ))}
                    </select>
                  </div>
                )}
                {scopeMode === 'only' && unjoinedScopeLabels.length > 0 && (
                  <p className="text-[0.6875rem] text-muted-foreground mb-2 leading-relaxed">
                    {unjoinedScopeLabels.join(', ')}{' '}
                    {unjoinedScopeLabels.length === 1 ? 'is' : 'are'} not on this node, so nothing
                    arrives from there yet. Join with + New message › hashtag channel, or point the
                    bot at a channel you already have.
                  </p>
                )}
                <label className="flex items-center gap-2.5 cursor-pointer mt-3.5">
                  <input
                    type="checkbox"
                    checked={respondToDms}
                    onChange={(e) => {
                      setRespondToDms(e.target.checked);
                      markDirty();
                    }}
                    className="w-4 h-4 rounded border-input accent-primary"
                  />
                  <span className="text-[0.8125rem]">Respond to direct messages</span>
                </label>
                <div className="mt-3.5">
                  <div className="text-[0.6875rem] uppercase tracking-wider text-muted-foreground font-medium mb-1.5">
                    Room servers
                  </div>
                  <div
                    className="inline-flex gap-0.5 bg-muted rounded-lg p-[3px] mb-2.5"
                    role="group"
                    aria-label="Room servers"
                  >
                    {(['all', 'only', 'except'] as const).map((mode) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => {
                          setRoomMode(mode);
                          markDirty();
                        }}
                        className={cn(
                          'px-3 py-1 rounded-md text-xs transition-colors',
                          roomMode === mode
                            ? 'bg-background text-foreground shadow-sm'
                            : 'text-muted-foreground hover:text-foreground'
                        )}
                      >
                        {mode === 'all' ? 'All rooms' : mode === 'only' ? 'Only…' : 'All except…'}
                      </button>
                    ))}
                  </div>
                  {roomMode !== 'all' && (
                    <div className="flex flex-wrap gap-1.5 mb-2">
                      {roomList.map((key) => {
                        const label = scopeRoomLabel(key, contacts);
                        const unknown = isUnknownRoom(key, contacts);
                        return (
                          <span
                            key={key}
                            title={
                              unknown
                                ? `${label} is not a room this node knows — nothing arrives from it`
                                : undefined
                            }
                            className={cn(
                              'inline-flex items-center gap-1.5 text-xs rounded-md px-2 py-1',
                              unknown
                                ? 'bg-muted text-muted-foreground'
                                : 'bg-primary/10 text-primary'
                            )}
                          >
                            {label}
                            {unknown && <span className="text-[0.625rem]">not known</span>}
                            <button
                              type="button"
                              onClick={() => {
                                setRoomList((prev) => prev.filter((k) => k !== key));
                                markDirty();
                              }}
                              aria-label={`Remove ${label}`}
                            >
                              <X className="h-3 w-3 opacity-70" />
                            </button>
                          </span>
                        );
                      })}
                      <select
                        value=""
                        aria-label="Add room"
                        onChange={(e) => {
                          if (e.target.value && !roomList.includes(e.target.value)) {
                            setRoomList((prev) => [...prev, e.target.value]);
                            markDirty();
                          }
                        }}
                        className="h-7 rounded-md border border-dashed border-input bg-transparent px-2 text-xs text-muted-foreground"
                      >
                        <option value="">+ Add room</option>
                        {knownRooms
                          .filter((room) => !roomList.includes(room.public_key))
                          .map((room) => (
                            <option key={room.public_key} value={room.public_key}>
                              {room.name || `${room.public_key.slice(0, 8)}…`}
                            </option>
                          ))}
                      </select>
                    </div>
                  )}
                  {roomMode === 'only' && roomList.length === 0 && (
                    <p className="text-[0.6875rem] text-muted-foreground mb-2 leading-relaxed">
                      No rooms picked, so this bot stays silent in every one of them.
                    </p>
                  )}
                  {roomMode !== 'all' && knownRooms.length === 0 && (
                    <p className="text-[0.6875rem] text-muted-foreground mb-2 leading-relaxed">
                      This node knows no room servers yet. Log in to one from its contact first, and
                      it appears here.
                    </p>
                  )}
                  <p className="text-[0.6875rem] text-muted-foreground leading-relaxed">
                    Answers post back into the room, where everyone logged in sees them.
                  </p>
                </div>
                <label className="flex items-start gap-2.5 cursor-pointer mt-2">
                  <input
                    type="checkbox"
                    checked={adminOnly}
                    onChange={(e) => {
                      setAdminOnly(e.target.checked);
                      markDirty();
                    }}
                    className="w-4 h-4 rounded border-input accent-primary mt-0.5"
                  />
                  <span className="text-[0.8125rem]">
                    Admins only{' '}
                    <span className="text-[0.6875rem] text-muted-foreground">
                      — answer only senders on the Admin users list (Bots › Engine)
                    </span>
                  </span>
                </label>
                <label className="flex items-start gap-2.5 cursor-pointer mt-2">
                  <input
                    type="checkbox"
                    checked={isPrivate}
                    onChange={(e) => {
                      setIsPrivate(e.target.checked);
                      markDirty();
                    }}
                    className="w-4 h-4 rounded border-input accent-primary mt-0.5"
                  />
                  <span className="text-[0.8125rem]">
                    Private{' '}
                    <span className="text-[0.6875rem] text-muted-foreground">
                      — still answers its commands, but help, bots and the tinyllm bot&apos;s notes
                      never list it
                    </span>
                  </span>
                </label>
              </div>

              <div className="border-t border-border pt-4">
                <SectionTitle
                  title="Limits"
                  hint="Engine-wide limits (global reply, per-user, TX spacing) stack on top."
                />
                <div className="flex gap-3">
                  <div className="flex-1">
                    <div className="text-xs text-muted-foreground mb-1">Cooldown (s)</div>
                    <Input
                      type="number"
                      value={cooldown}
                      min={0}
                      onChange={(e) => {
                        setCooldown(e.target.value);
                        markDirty();
                      }}
                      className="h-8 font-mono text-[0.8125rem]"
                    />
                  </div>
                  <div className="flex-1">
                    <div className="text-xs text-muted-foreground mb-1">Per-user (s)</div>
                    <Input
                      type="number"
                      value={perUserCooldown}
                      min={0}
                      onChange={(e) => {
                        setPerUserCooldown(e.target.value);
                        markDirty();
                      }}
                      className="h-8 font-mono text-[0.8125rem]"
                    />
                  </div>
                  <div className="flex-1">
                    <div className="text-xs text-muted-foreground mb-1">Queue threshold (s)</div>
                    <Input
                      type="number"
                      value={queueThreshold}
                      min={0}
                      onChange={(e) => {
                        setQueueThreshold(e.target.value);
                        markDirty();
                      }}
                      className="h-8 font-mono text-[0.8125rem]"
                    />
                  </div>
                  <div className="flex-1">
                    <div className="text-xs text-muted-foreground mb-1">Time limit (s)</div>
                    <Input
                      type="number"
                      aria-label="Time limit (s)"
                      value={timeLimit}
                      min={1}
                      max={120}
                      onChange={(e) => {
                        setTimeLimit(e.target.value);
                        markDirty();
                      }}
                      className="h-8 font-mono text-[0.8125rem]"
                    />
                  </div>
                </div>
                <p className="text-[0.6875rem] text-muted-foreground mt-2">
                  A request arriving within the queue threshold of cooldown expiry is queued instead
                  of dropped. A run still going at the time limit (1 to 120 s) is stopped.
                </p>
              </div>
            </div>

            <div className="flex-1 max-w-md">
              <SectionTitle
                title="Bot settings"
                hint="Declared by the bot's settings schema — read in code via ctx.settings."
              />
              {bot.settings_schema.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  This bot declares no settings. Add a settings_schema to BOT_META in the code to
                  get typed fields here.
                </p>
              ) : (
                <div className="flex flex-col gap-3.5">
                  {bot.settings_schema.map((field) => {
                    if (
                      field.show_when &&
                      String(
                        settings[field.show_when.key] ??
                          bot.settings_schema.find((item) => item.key === field.show_when?.key)
                            ?.default ??
                          ''
                      ) !== field.show_when.value
                    ) {
                      return null;
                    }
                    return (
                      <SchemaField
                        key={field.key}
                        field={field}
                        value={settings[field.key]}
                        schema={bot.settings_schema}
                        settings={settings}
                        contacts={contacts}
                        onChange={(value) => {
                          setSettings((prev) => ({ ...prev, [field.key]: value }));
                          markDirty();
                        }}
                      />
                    );
                  })}
                </div>
              )}
              {bot.builtin_key === 'tinyllm' && <LlmModelFiles savedBot={bot} />}
            </div>
          </div>
        </div>
      )}

      {/* ── Triggers ── */}
      {tab === 'triggers' && (
        <div className="flex-1 min-h-0 overflow-y-auto p-4 flex flex-col gap-4 max-w-2xl">
          <div className="border border-border rounded-lg p-3.5">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-sm font-semibold">Declared in code</span>
              <span className="text-[0.6875rem] text-muted-foreground">
                edit the Code tab to change these
              </span>
            </div>
            <BotTriggerChips bot={bot} limit={16} />
            {bot.declared_keywords.length === 0 &&
              bot.declared_crons.length === 0 &&
              bot.declared_events.length === 0 &&
              bot.declared_webhooks.length === 0 &&
              !bot.is_legacy && (
                <p className="text-xs text-muted-foreground">No code-declared triggers.</p>
              )}
          </div>

          <div className="border border-border rounded-lg p-3.5">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-sm font-semibold">Extra keywords</span>
              <span className="text-[0.6875rem] text-muted-foreground">
                routed to the bot's generic @bot.on_keyword() handler
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5 mb-2.5">
              {uiTriggers
                .filter((t) => t.kind === 'keyword')
                .map((t) => (
                  <span
                    key={t.spec}
                    className="inline-flex items-center gap-1.5 font-mono text-xs bg-muted rounded-md px-2 py-1"
                  >
                    {t.spec}
                    <button
                      type="button"
                      onClick={() => {
                        setUiTriggers((prev) => prev.filter((x) => x !== t));
                        markDirty();
                      }}
                      aria-label={`Remove keyword ${t.spec}`}
                    >
                      <X className="h-3 w-3 opacity-70" />
                    </button>
                  </span>
                ))}
            </div>
            <div className="flex gap-2">
              <Input
                value={newKeyword}
                onChange={(e) => setNewKeyword(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') handleAddKeyword();
                }}
                placeholder="add keyword…"
                className="h-8 w-44 font-mono text-xs"
              />
              <Button variant="outline" size="sm" className="h-8" onClick={handleAddKeyword}>
                <Plus className="h-3.5 w-3.5 mr-1" /> Add
              </Button>
            </div>
          </div>

          <div className="border border-border rounded-lg p-3.5">
            <div className="flex items-center gap-2 mb-2">
              <span className="text-sm font-semibold">Cron schedules</span>
              <span className="text-[0.6875rem] text-muted-foreground">
                5-field crontab or @daily/@hourly/@weekly · day-of-week 0 = Monday
              </span>
            </div>
            {!genericCronHandler && bot.declared_crons.length === 0 && (
              <p className="text-xs text-warning mb-2">
                This bot has no @bot.on_cron() handler — UI schedules added here will not fire until
                the code declares one.
              </p>
            )}
            <div className="flex flex-col gap-1.5 mb-2.5">
              {uiTriggers
                .filter((t) => t.kind === 'cron')
                .map((t) => (
                  <div
                    key={t.spec}
                    className="flex items-center gap-2.5 bg-muted rounded-md px-2.5 py-1.5"
                  >
                    <span className="font-mono text-xs bg-info/15 text-info rounded px-1.5 py-0.5">
                      {t.spec}
                    </span>
                    <span className="text-xs text-muted-foreground">→ on_cron(ctx)</span>
                    <div className="flex-1" />
                    <button
                      type="button"
                      onClick={() => {
                        setUiTriggers((prev) => prev.filter((x) => x !== t));
                        markDirty();
                      }}
                      aria-label={`Remove schedule ${t.spec}`}
                    >
                      <X className="h-3.5 w-3.5 opacity-70" />
                    </button>
                  </div>
                ))}
            </div>
            <div className="flex gap-2 items-center">
              <Input
                value={newCron}
                onChange={(e) => setNewCron(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleAddCron();
                }}
                placeholder="0 7 * * *"
                className="h-8 w-44 font-mono text-xs"
              />
              <Button
                variant="outline"
                size="sm"
                className="h-8"
                onClick={() => void handleAddCron()}
              >
                <Plus className="h-3.5 w-3.5 mr-1" /> Add schedule
              </Button>
              {cronPreview && (
                <span
                  className={cn(
                    'text-[0.6875rem]',
                    cronPreview.startsWith('invalid') ? 'text-destructive' : 'text-muted-foreground'
                  )}
                >
                  {cronPreview}
                </span>
              )}
            </div>
          </div>

          <p className="text-[0.6875rem] text-muted-foreground">
            Mesh events (@bot.on_event) and webhooks (@bot.on_webhook) are declared in code —
            webhook endpoints listen on POST /api/hooks/&lt;slug&gt; and require the bot's
            webhook_token setting.
          </p>
        </div>
      )}

      {/* ── Code ── */}
      {tab === 'code' && (
        <div className="flex-1 min-h-0 overflow-y-auto p-4 flex flex-col gap-2">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[0.6875rem] text-muted-foreground">
            <span className="font-mono">{bot.name}.py</span>
            <span>Python 3 · validated on save (syntax + at least one trigger)</span>
            <div className="flex-1" />
            {bot.is_legacy && (
              <span className="text-warning">legacy def bot(**kwargs) — auto-wrapped</span>
            )}
          </div>
          <Suspense
            fallback={<div className="text-sm text-muted-foreground py-8">Loading editor…</div>}
          >
            <BotCodeEditor
              value={code}
              onChange={(value) => {
                setCode(value);
                markDirty();
              }}
              height="52vh"
            />
          </Suspense>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-[0.6875rem] text-muted-foreground">
            <span>
              <span className="font-mono text-foreground">ctx.reply(text)</span> answer where
              triggered
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.reply_split(text)</span> long text as
              (i/n) parts
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.send("#any", text)</span>{' '}
              cross-channel
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.send_dm(key, text)</span> direct
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.send_room(name, text)</span> room
              server
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.state</span> persistent dict
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.settings</span> typed settings
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.http.get_json(url)</span> HTTP
            </span>
            <span>
              <span className="font-mono text-foreground">ctx.t("rt.key")</span> i18n
            </span>
          </div>
        </div>
      )}

      {/* ── Test ── */}
      {tab === 'test' && (
        <div className="flex-1 min-h-0 flex flex-col md:flex-row">
          <div className="md:w-80 md:flex-shrink-0 md:border-r border-border p-4 flex flex-col gap-3.5">
            <div>
              <SectionTitle
                title="Simulate a message"
                hint="Runs the saved code with live settings and state — nothing is transmitted."
              />
            </div>
            <div>
              <div className="text-xs text-muted-foreground mb-1">Message</div>
              <Input
                value={testText}
                onChange={(e) => setTestText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void handleRunTest();
                }}
                placeholder="wx 98101"
                className="h-8 font-mono text-[0.8125rem]"
              />
              <div className="flex gap-1.5 mt-2 flex-wrap">
                {bot.declared_keywords.slice(0, 3).map((kw) => (
                  <button
                    key={kw}
                    type="button"
                    onClick={() => setTestText(kw)}
                    className="font-mono text-[0.6875rem] border border-input text-muted-foreground rounded-md px-2 py-1 hover:text-foreground"
                  >
                    {kw}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex gap-3">
              <div className="flex-1">
                <div className="text-xs text-muted-foreground mb-1">From</div>
                <Input
                  value={testSender}
                  onChange={(e) => setTestSender(e.target.value)}
                  className="h-8 text-[0.8125rem]"
                />
              </div>
              <div className="flex flex-col justify-end pb-0.5">
                <div className="text-xs text-muted-foreground mb-1">Where</div>
                <div className="inline-flex gap-0.5 bg-muted rounded-lg p-[3px]">
                  {(['channel', 'dm', 'room'] as const).map((where) => (
                    <button
                      key={where}
                      type="button"
                      onClick={() => setTestWhere(where)}
                      className={cn(
                        'px-2 py-1 rounded-md text-[0.6875rem] transition-colors',
                        testWhere === where
                          ? 'bg-background text-foreground shadow-sm'
                          : 'text-muted-foreground hover:text-foreground'
                      )}
                    >
                      {where === 'channel' ? '#test' : where === 'dm' ? 'DM' : 'Room'}
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <Button size="sm" onClick={() => void handleRunTest()} disabled={testRunning}>
              <Play className="h-3.5 w-3.5 mr-1.5" aria-hidden="true" />
              {testRunning ? 'Running…' : 'Run test'}
            </Button>
            <p className="text-[0.6875rem] text-muted-foreground">
              Rate limits and cooldowns are bypassed in test runs. Unsaved code changes are NOT used
              — save first.
            </p>
          </div>
          <div className="flex-1 min-w-0 p-4 overflow-y-auto flex flex-col gap-2.5">
            <div className="flex items-center justify-between">
              <div className="text-[0.625rem] uppercase tracking-wider text-muted-foreground font-medium">
                Transcript
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-6 px-2 text-[0.6875rem]"
                onClick={() => setTranscript([])}
                disabled={transcript.length === 0}
                title="Clear the transcript; a DM test conversation starts over"
              >
                <Trash2 className="h-3 w-3 mr-1" aria-hidden="true" />
                Clear
              </Button>
            </div>
            {transcript.length === 0 && (
              <div className="border border-dashed border-input rounded-lg px-4 py-6 text-center text-xs text-muted-foreground">
                No test runs yet — enter a message and press Run test.
              </div>
            )}
            {transcript.map((entry, index) => (
              <div key={index} className="flex flex-col gap-1.5">
                <div className="self-end max-w-[75%] bg-msg-outgoing rounded-lg px-3 py-2 text-[0.8125rem]">
                  <span className="font-mono">{entry.input}</span>
                  <span className="text-[0.625rem] text-muted-foreground ml-2">
                    as {testSender || 'TestUser'}{' '}
                    {entry.where === 'dm'
                      ? '(DM)'
                      : entry.where === 'room'
                        ? 'in a room'
                        : 'in #test'}
                  </span>
                </div>
                {entry.response.error ? (
                  <div className="self-start max-w-[75%] border border-destructive/35 bg-destructive/10 rounded-lg px-3 py-2 text-xs font-mono">
                    {entry.response.error}
                  </div>
                ) : entry.response.replies.length === 0 ? (
                  <div className="self-start text-[0.6875rem] text-muted-foreground">
                    {entry.response.matched ? 'no reply' : 'no trigger matched'}
                  </div>
                ) : (
                  entry.response.replies.map((reply, replyIndex) => (
                    <div
                      key={replyIndex}
                      className="self-start max-w-[75%] bg-msg-incoming rounded-lg px-3 py-2 text-[0.8125rem] leading-relaxed"
                    >
                      {reply.text}
                      {reply.is_dm === false && reply.channel_key && (
                        <span className="text-[0.625rem] text-muted-foreground ml-2">
                          → channel
                        </span>
                      )}
                    </div>
                  ))
                )}
                <div className="self-start font-mono text-[0.6875rem] text-muted-foreground">
                  {entry.response.trigger ?? 'no trigger'} · {entry.response.duration_ms}ms ·{' '}
                  {entry.response.replies.length} repl
                  {entry.response.replies.length === 1 ? 'y' : 'ies'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Activity ── */}
      {tab === 'activity' && (
        <div className="flex-1 min-h-0 overflow-y-auto p-4 flex flex-col gap-3">
          {bot.last_error && (
            <div className="border border-destructive/35 bg-destructive/10 rounded-lg px-3 py-2.5 max-w-3xl">
              <div className="text-[0.625rem] uppercase tracking-wider text-destructive font-semibold mb-1">
                Latest error
              </div>
              <div className="font-mono text-[0.6875rem] leading-relaxed">{bot.last_error}</div>
            </div>
          )}
          {/* Fixed-width columns; the table scrolls horizontally on narrow screens */}
          <div className="border border-border rounded-lg overflow-x-auto max-w-4xl">
            <div className="min-w-[44rem]">
              <div className="flex items-center gap-2.5 px-3 py-2 bg-muted text-[0.625rem] uppercase tracking-wider text-muted-foreground font-medium">
                <span className="w-32">Time</span>
                <span className="w-28">Trigger</span>
                <span className="w-28">From</span>
                <span className="w-24">Where</span>
                <span className="w-16">Exec</span>
                <span className="flex-1">Result</span>
              </div>
              {runs.length === 0 && (
                <div className="px-3 py-4 text-xs text-muted-foreground">No runs recorded yet.</div>
              )}
              {runs.map((run) => (
                <div
                  key={run.id}
                  className="flex items-center gap-2.5 px-3 py-1.5 border-t border-border/50 text-xs"
                >
                  <span className="w-32 font-mono text-muted-foreground">
                    {new Date(run.started_at * 1000).toLocaleString([], {
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </span>
                  <span className="w-28 truncate">
                    <span className="font-mono text-[0.6875rem] bg-muted rounded px-1.5 py-0.5">
                      {run.trigger}
                    </span>
                  </span>
                  <span className="w-28 truncate">{run.sender_name ?? '—'}</span>
                  <span className="w-24 truncate text-muted-foreground">
                    {run.is_dm ? 'DM' : (run.channel_name ?? run.channel_key?.slice(0, 8) ?? '—')}
                  </span>
                  <span className="w-16 font-mono text-muted-foreground">
                    {run.duration_ms != null ? `${(run.duration_ms / 1000).toFixed(1)}s` : '—'}
                  </span>
                  <span
                    className={cn(
                      'flex-1 truncate',
                      (run.result === 'error' || run.result === 'timeout') && 'text-destructive'
                    )}
                  >
                    {run.error ?? `${run.result}${run.replies ? ` (${run.replies})` : ''}`}
                    {run.test_run ? ' · test' : ''}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

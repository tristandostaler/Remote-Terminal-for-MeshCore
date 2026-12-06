import { useCallback, useEffect, useState } from 'react';
import { Bot, CalendarClock, MessageSquare, Pencil, Play, Plus, Send, Trash2 } from 'lucide-react';

import { api } from '../../api';
import type { AssistantTask, AssistantTaskCreate, Channel, Contact } from '../../types';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Label } from '../ui/label';
import { Switch } from '../ui/switch';
import { toast } from '../ui/sonner';
import { cn } from '@/lib/utils';

// 16px text on phones: iOS zooms the page into any smaller field it focuses.
export const selectClass =
  'h-10 w-full rounded-md border border-input bg-background px-2.5 text-base focus:outline-none focus:ring-1 focus:ring-ring md:h-9 md:text-sm';
export const textareaClass =
  'w-full rounded-md border border-input bg-background px-3 py-2 text-base focus:outline-none focus:ring-1 focus:ring-ring md:text-sm';

// The scheduler's cron counts weekdays from Monday = 0 (app/bots/cron.py).
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

type Repeat = 'daily' | 'weekdays' | 'weekends' | 'days' | 'hourly' | 'custom';

/** Build a cron expression from the friendly repeat picker. */
export function buildCron(repeat: Repeat, time: string, days: number[], custom: string): string {
  const [h, m] = (time || '08:00').split(':').map((v) => parseInt(v, 10) || 0);
  switch (repeat) {
    case 'daily':
      return `${m} ${h} * * *`;
    case 'weekdays':
      return `${m} ${h} * * 0-4`;
    case 'weekends':
      return `${m} ${h} * * 5,6`;
    case 'days':
      return `${m} ${h} * * ${[...days].sort((a, b) => a - b).join(',') || '0'}`;
    case 'hourly':
      return `${m} * * * *`;
    default:
      return custom.trim();
  }
}

/** The repeat picker's state for a stored cron, or 'custom' when it is not one of its shapes. */
export function parseCron(cron: string): { repeat: Repeat; time: string; days: number[] } {
  const parts = cron.trim().split(/\s+/);
  const fallback = { repeat: 'custom' as Repeat, time: '08:00', days: [0] };
  if (parts.length !== 5 || !/^\d+$/.test(parts[0])) return fallback;
  const [min, hour, dom, month, dow] = parts;
  const pad = (n: string) => n.padStart(2, '0');
  if (hour === '*' && dom === '*' && month === '*' && dow === '*') {
    return { repeat: 'hourly', time: `00:${pad(min)}`, days: [0] };
  }
  if (!/^\d+$/.test(hour) || dom !== '*' || month !== '*') return fallback;
  const time = `${pad(hour)}:${pad(min)}`;
  if (dow === '*') return { repeat: 'daily', time, days: [0] };
  if (dow === '0-4') return { repeat: 'weekdays', time, days: [0] };
  if (dow === '5,6' || dow === '5-6') return { repeat: 'weekends', time, days: [0] };
  if (/^[0-6](,[0-6])*$/.test(dow)) {
    return { repeat: 'days', time, days: dow.split(',').map((d) => parseInt(d, 10)) };
  }
  return fallback;
}

/** A unix time as the value a datetime-local input expects, in the browser's zone. */
function toLocalInput(ts: number | null): string {
  if (!ts) return '';
  const d = new Date(ts * 1000);
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function clock(h: number, m: number): string {
  return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  });
}

/** A plain-language reading of the cron shapes this UI and the assistant create. */
export function describeCron(cron: string): string {
  const parts = cron.trim().split(/\s+/);
  if (parts.length !== 5) return cron;
  const [min, hour, dom, month, dow] = parts;
  if (!/^\d+$/.test(min)) return cron;
  const m = parseInt(min, 10);
  if (hour === '*' && dom === '*' && month === '*' && dow === '*') {
    return `Every hour at :${String(m).padStart(2, '0')}`;
  }
  const every = /^\*\/(\d+)$/.exec(hour);
  if (every && dom === '*' && month === '*' && dow === '*') {
    return `Every ${every[1]} hours at :${String(m).padStart(2, '0')}`;
  }
  if (!/^\d+$/.test(hour) || month !== '*') return cron;
  const at = clock(parseInt(hour, 10), m);
  if (dom === '*') {
    if (dow === '*') return `Every day at ${at}`;
    if (dow === '0-4') return `Weekdays at ${at}`;
    if (dow === '5,6' || dow === '5-6') return `Weekends at ${at}`;
    if (/^[0-6](,[0-6])*$/.test(dow)) {
      return `${dow
        .split(',')
        .map((d) => DAYS[parseInt(d, 10)])
        .join(', ')} at ${at}`;
    }
    return cron;
  }
  if (/^\d+$/.test(dom) && dow === '*') return `Monthly on day ${dom} at ${at}`;
  return cron;
}

/** "Sat 8:00 AM · in 9 h" for the coming week, a date beyond it. */
function formatNext(ts: number | null): string {
  if (!ts) return '—';
  const date = new Date(ts * 1000);
  const diff = ts * 1000 - Date.now();
  const soon = diff > 0 && diff < 6 * 86_400_000;
  const when = soon
    ? date.toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' })
    : date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  if (diff <= 0) return when;
  const minutes = Math.round(diff / 60_000);
  const rel =
    minutes < 60
      ? `in ${minutes} min`
      : minutes < 48 * 60
        ? `in ${Math.round(minutes / 60)} h`
        : `in ${Math.round(minutes / 1440)} days`;
  return `${when} · ${rel}`;
}

export function browserTimeZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
}

function formatTs(ts: number | null): string {
  if (!ts) return '—';
  return new Date(ts * 1000).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  });
}

function TaskForm({
  channels,
  contacts,
  task,
  onCreated,
  onCancel,
}: {
  channels: Channel[];
  contacts: Contact[];
  /** The task being edited; a new task when absent. */
  task?: AssistantTask;
  onCreated: () => void;
  onCancel: () => void;
}) {
  const parsed = task?.cron ? parseCron(task.cron) : null;
  const [name, setName] = useState(task?.name ?? '');
  const [kind, setKind] = useState<'message' | 'prompt'>(task?.kind ?? 'message');
  const [schedule, setSchedule] = useState<'once' | 'cron'>(task?.cron ? 'cron' : 'once');
  const [runAt, setRunAt] = useState(toLocalInput(task?.run_at ?? null));
  const [repeat, setRepeat] = useState<Repeat>(parsed?.repeat ?? 'daily');
  const [time, setTime] = useState(parsed?.time ?? '08:00');
  const [days, setDays] = useState<number[]>(parsed?.days ?? [0]);
  const [cron, setCron] = useState(task?.cron ?? '0 8 * * *');
  const [targetType, setTargetType] = useState<'channel' | 'contact'>(
    task?.target_type ?? 'channel'
  );
  const [targetKey, setTargetKey] = useState(task?.target_key ?? channels[0]?.key ?? '');
  const [text, setText] = useState(task?.text ?? '');
  const [prompt, setPrompt] = useState(task?.prompt ?? '');
  const [saving, setSaving] = useState(false);

  const people = contacts
    .filter((c) => c.public_key.length === 64 && c.name)
    .sort((a, b) => (a.name ?? '').localeCompare(b.name ?? ''));

  const submit = async () => {
    const body: AssistantTaskCreate = {
      name: name.trim() || (kind === 'message' ? 'Scheduled message' : 'Scheduled prompt'),
      kind,
      timezone: browserTimeZone(),
      cron: schedule === 'cron' ? buildCron(repeat, time, days, cron) : null,
      run_at: schedule === 'once' && runAt ? Math.floor(new Date(runAt).getTime() / 1000) : null,
      target_type: kind === 'message' ? targetType : null,
      target_key: kind === 'message' ? targetKey : null,
      text: kind === 'message' ? text : null,
      prompt: kind === 'prompt' ? prompt : null,
    };
    setSaving(true);
    try {
      if (task) {
        const { kind: _kind, ...changes } = body;
        await api.updateAssistantTask(task.id, changes);
        toast.success('Task updated');
      } else {
        await api.createAssistantTask(body);
        toast.success('Task scheduled');
      }
      onCreated();
    } catch (err) {
      toast.error(task ? 'Could not update task' : 'Could not create task', {
        description: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 rounded-xl border border-border bg-card p-4 shadow-sm">
      <h3 className="text-sm font-semibold">{task ? 'Edit task' : 'New scheduled task'}</h3>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="task-name">Name</Label>
          <Input id="task-name" value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-kind">What</Label>
          <select
            id="task-kind"
            className={selectClass}
            value={kind}
            disabled={task !== undefined}
            onChange={(e) => setKind(e.target.value as 'message' | 'prompt')}
          >
            <option value="message">Send a message</option>
            <option value="prompt">Run an assistant prompt</option>
          </select>
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-schedule">When</Label>
          <select
            id="task-schedule"
            className={selectClass}
            value={schedule}
            onChange={(e) => setSchedule(e.target.value as 'once' | 'cron')}
          >
            <option value="once">Once</option>
            <option value="cron">Repeating</option>
          </select>
        </div>
        {schedule === 'once' ? (
          <div className="space-y-1.5">
            <Label htmlFor="task-run-at">Date and time</Label>
            <Input
              id="task-run-at"
              type="datetime-local"
              value={runAt}
              onChange={(e) => setRunAt(e.target.value)}
            />
          </div>
        ) : (
          <div className="space-y-1.5">
            <Label htmlFor="task-repeat">Repeats</Label>
            <select
              id="task-repeat"
              className={selectClass}
              value={repeat}
              onChange={(e) => setRepeat(e.target.value as Repeat)}
            >
              <option value="daily">Every day</option>
              <option value="weekdays">Weekdays (Mon–Fri)</option>
              <option value="weekends">Weekends (Sat–Sun)</option>
              <option value="days">On certain days</option>
              <option value="hourly">Every hour</option>
              <option value="custom">Custom (cron)</option>
            </select>
          </div>
        )}
        {schedule === 'cron' && repeat !== 'custom' && (
          <div className="space-y-1.5">
            <Label htmlFor="task-time">
              {repeat === 'hourly' ? 'Minute past the hour' : 'Time'}
            </Label>
            <Input
              id="task-time"
              type="time"
              value={time}
              onChange={(e) => setTime(e.target.value)}
            />
          </div>
        )}
        {schedule === 'cron' && repeat === 'custom' && (
          <div className="space-y-1.5">
            <Label htmlFor="task-cron">Cron (min hour day month weekday, 0 = Monday)</Label>
            <Input
              id="task-cron"
              className="font-mono"
              value={cron}
              onChange={(e) => setCron(e.target.value)}
            />
          </div>
        )}
        {schedule === 'cron' && repeat === 'days' && (
          <fieldset className="space-y-1.5 sm:col-span-2">
            <legend className="text-sm font-medium">Days</legend>
            <div className="flex flex-wrap gap-1.5">
              {DAYS.map((label, index) => {
                const on = days.includes(index);
                return (
                  <button
                    key={label}
                    type="button"
                    aria-pressed={on}
                    onClick={() =>
                      setDays((current) =>
                        on ? current.filter((d) => d !== index) : [...current, index]
                      )
                    }
                    className={cn(
                      'h-9 min-w-[3rem] rounded-md border px-2 text-sm transition-colors',
                      on
                        ? 'border-primary bg-primary text-primary-foreground'
                        : 'border-input hover:bg-accent'
                    )}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          </fieldset>
        )}
      </div>

      {schedule === 'cron' && (
        <p className="text-xs text-muted-foreground">
          {describeCron(buildCron(repeat, time, days, cron))}, {browserTimeZone()} time.
        </p>
      )}

      {kind === 'message' ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="task-target-type">To</Label>
              <select
                id="task-target-type"
                className={selectClass}
                value={targetType}
                onChange={(e) => {
                  const next = e.target.value as 'channel' | 'contact';
                  setTargetType(next);
                  setTargetKey(
                    next === 'channel' ? (channels[0]?.key ?? '') : (people[0]?.public_key ?? '')
                  );
                }}
              >
                <option value="channel">Channel</option>
                <option value="contact">Contact (DM)</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="task-target">
                {targetType === 'channel' ? 'Channel' : 'Contact'}
              </Label>
              <select
                id="task-target"
                className={selectClass}
                value={targetKey}
                onChange={(e) => setTargetKey(e.target.value)}
              >
                {(targetType === 'channel' ? channels : people).map((item) =>
                  'key' in item ? (
                    <option key={item.key} value={item.key}>
                      {item.name}
                    </option>
                  ) : (
                    <option key={item.public_key} value={item.public_key}>
                      {item.name}
                    </option>
                  )
                )}
              </select>
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="task-text">Message</Label>
            <Input
              id="task-text"
              value={text}
              maxLength={300}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
        </>
      ) : (
        <div className="space-y-1.5">
          <Label htmlFor="task-prompt">Prompt</Label>
          <textarea
            id="task-prompt"
            rows={4}
            className={textareaClass}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Summarise the last 24 hours of Public in two short messages and post them on #daily."
          />
          <p className="text-xs text-muted-foreground">
            Runs unattended: the assistant may send and change things without asking. Each run uses
            the API key and shows up as a conversation.
          </p>
        </div>
      )}

      <div className="flex justify-end gap-2">
        <Button variant="outline" className="flex-1 sm:flex-none" onClick={onCancel}>
          Cancel
        </Button>
        <Button className="flex-1 sm:flex-none" onClick={() => void submit()} disabled={saving}>
          {saving ? 'Saving…' : task ? 'Save' : 'Schedule'}
        </Button>
      </div>
    </div>
  );
}

export function AssistantTasksPanel({
  channels,
  contacts,
  onOpenConversation,
}: {
  channels: Channel[];
  contacts: Contact[];
  onOpenConversation: (id: string) => void;
}) {
  const [tasks, setTasks] = useState<AssistantTask[] | null>(null);
  const [creating, setCreating] = useState(false);
  const [editingTask, setEditingTask] = useState<string | null>(null);
  const [running, setRunning] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setTasks(await api.getAssistantTasks());
    } catch (err) {
      toast.error('Could not load tasks', {
        description: err instanceof Error ? err.message : String(err),
      });
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 30_000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  const toggle = async (task: AssistantTask, enabled: boolean) => {
    try {
      await api.updateAssistantTask(task.id, { enabled });
      await refresh();
    } catch (err) {
      toast.error('Could not update task', {
        description: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const remove = async (task: AssistantTask) => {
    if (!window.confirm(`Delete the task "${task.name}"?`)) return;
    try {
      await api.deleteAssistantTask(task.id);
      await refresh();
    } catch (err) {
      toast.error('Could not delete task', {
        description: err instanceof Error ? err.message : String(err),
      });
    }
  };

  const runNow = async (task: AssistantTask) => {
    setRunning(task.id);
    try {
      const updated = await api.runAssistantTask(task.id);
      toast.success(updated.last_result ?? 'Task ran');
      await refresh();
    } catch (err) {
      toast.error('Task failed', {
        description: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setRunning(null);
    }
  };

  return (
    <div className="flex-1 overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-3 p-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <p className="text-sm text-muted-foreground">
            Timed sends and recurring assistant prompts. You can also just ask in the chat, e.g.
            "every weekday at 7:30 post the weather on #local".
          </p>
          {!creating && (
            <Button className="flex-shrink-0" onClick={() => setCreating(true)}>
              <Plus className="mr-1 h-4 w-4" aria-hidden="true" />
              New task
            </Button>
          )}
        </div>

        {creating && (
          <TaskForm
            channels={channels}
            contacts={contacts}
            onCancel={() => setCreating(false)}
            onCreated={() => {
              setCreating(false);
              void refresh();
            }}
          />
        )}

        {tasks === null ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : tasks.length === 0 && !creating ? (
          <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-border p-8 text-center">
            <CalendarClock className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
            <p className="text-sm font-medium">No scheduled tasks yet</p>
            <p className="max-w-sm text-xs text-muted-foreground">
              Schedule a message, or a prompt the assistant runs on its own — like a morning summary
              of last night's traffic.
            </p>
          </div>
        ) : (
          <ul className="space-y-2">
            {tasks.map((task) => {
              const KindIcon = task.kind === 'message' ? Send : Bot;
              if (task.id === editingTask) {
                return (
                  <li key={task.id}>
                    <TaskForm
                      channels={channels}
                      contacts={contacts}
                      task={task}
                      onCancel={() => setEditingTask(null)}
                      onCreated={() => {
                        setEditingTask(null);
                        void refresh();
                      }}
                    />
                  </li>
                );
              }
              return (
                <li
                  key={task.id}
                  className={cn(
                    'rounded-xl border border-border bg-card p-3 shadow-sm sm:p-4',
                    !task.enabled && 'opacity-60'
                  )}
                >
                  <div className="flex items-start gap-3">
                    <div className="mt-0.5 flex h-8 w-8 flex-shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
                      <KindIcon className="h-4 w-4" aria-hidden="true" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate font-medium">{task.name}</p>
                          <p
                            className="text-xs text-muted-foreground"
                            title={task.cron ? `cron ${task.cron} (${task.timezone})` : undefined}
                          >
                            {task.cron
                              ? `${describeCron(task.cron)} · ${task.timezone}`
                              : `Once · ${formatTs(task.run_at)}`}
                          </p>
                        </div>
                        <Switch
                          checked={task.enabled}
                          onCheckedChange={(v) => void toggle(task, v)}
                          aria-label={task.enabled ? 'Disable task' : 'Enable task'}
                        />
                      </div>
                      <p className="mt-2 break-words text-sm">
                        {task.kind === 'message' ? (
                          <>
                            <span className="text-muted-foreground">
                              To {task.target_name ?? task.target_key}:
                            </span>{' '}
                            “{task.text}”
                          </>
                        ) : (
                          task.prompt
                        )}
                      </p>
                      <div className="mt-2 flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                        <p className="text-xs text-muted-foreground">
                          {task.enabled ? `Next: ${formatNext(task.next_run_at)}` : 'Paused'}
                          {task.last_run_at ? ` · Last: ${formatTs(task.last_run_at)}` : ''}
                          {task.last_result ? ` — ${task.last_result}` : ''}
                        </p>
                        <div className="-mr-2 flex items-center">
                          {task.last_conversation_id && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label="Open last run"
                              title="Open last run"
                              onClick={() =>
                                onOpenConversation(task.last_conversation_id as string)
                              }
                            >
                              <MessageSquare className="h-4 w-4" />
                            </Button>
                          )}
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label="Edit task"
                            title="Edit"
                            onClick={() => setEditingTask(task.id)}
                          >
                            <Pencil className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label="Run now"
                            title="Run now"
                            disabled={running === task.id}
                            onClick={() => void runNow(task)}
                          >
                            <Play className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-label="Delete task"
                            title="Delete"
                            className="hover:text-destructive"
                            onClick={() => void remove(task)}
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </div>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
}

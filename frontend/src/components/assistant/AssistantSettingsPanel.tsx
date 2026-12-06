import { useCallback, useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert } from 'lucide-react';

import { api } from '../../api';
import type {
  AssistantDeepSeekAuth,
  AssistantDeepSeekLoginStatus,
  AssistantEffort,
  AssistantProvider,
  AssistantSettings,
} from '../../types';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Label } from '../ui/label';
import { Switch } from '../ui/switch';
import { toast } from '../ui/sonner';
import { cn } from '@/lib/utils';
import { selectClass, textareaClass } from './AssistantTasksPanel';

const PROVIDERS: { id: AssistantProvider; name: string; detail: string }[] = [
  { id: 'claude', name: 'Claude', detail: 'Anthropic · API key, pay as you go' },
  { id: 'deepseek', name: 'DeepSeek', detail: 'Your account credits or an API key' },
  { id: 'gemini', name: 'Gemini', detail: 'Google · free tier available' },
];

const MODEL_SUGGESTIONS = [
  { id: 'claude-opus-5-5', label: 'Claude Opus 5.5 (default)' },
  { id: 'claude-sonnet-5-5', label: 'Claude Sonnet 5.5 (faster, cheaper)' },
  { id: 'claude-haiku-5-5', label: 'Claude Haiku 5.5 (fastest, cheapest)' },
  { id: 'claude-fable-5-2', label: 'Claude Fable 5.2 (most capable, priciest)' },
];

const DEEPSEEK_MODEL_SUGGESTIONS = [
  { id: 'deepseek-v4-pro', label: 'DeepSeek V4 Pro (default)' },
  { id: 'deepseek-flash', label: 'DeepSeek Flash (faster, cheaper)' },
];

const GEMINI_MODEL_SUGGESTIONS = [
  { id: 'gemini-3.8-flash', label: 'Gemini 3.8 Flash (default, free tier)' },
  { id: 'gemini-4-hydrogen', label: 'Gemini 4 Hydrogen' },
  { id: 'gemini-flash-lite-latest', label: 'Gemini Flash-Lite (fastest, highest free quota)' },
  { id: 'gemini-pro-latest', label: 'Gemini Pro (paid tier)' },
];

const EFFORTS: { id: AssistantEffort; label: string }[] = [
  { id: 'low', label: 'Low — quick answers' },
  { id: 'medium', label: 'Medium (default)' },
  { id: 'high', label: 'High — more thorough' },
  { id: 'xhigh', label: 'Extra high' },
  { id: 'max', label: 'Max — slowest, most tokens' },
];

const sectionClass = 'space-y-3 rounded-xl border border-border bg-card p-4 shadow-sm';
const radioClass = 'h-4 w-4 accent-primary';

export function AssistantSettingsPanel({
  settings,
  onSaved,
}: {
  settings: AssistantSettings | null;
  onSaved: (settings: AssistantSettings) => void;
}) {
  const [provider, setProvider] = useState<AssistantProvider>('claude');
  const [model, setModel] = useState('');
  const [deepseekModel, setDeepseekModel] = useState('');
  const [deepseekAuth, setDeepseekAuth] = useState<AssistantDeepSeekAuth>('account');
  const [deepseekKey, setDeepseekKey] = useState('');
  const [geminiModel, setGeminiModel] = useState('');
  const [geminiKey, setGeminiKey] = useState('');
  const [effort, setEffort] = useState<AssistantEffort>('medium');
  const [requireApproval, setRequireApproval] = useState(true);
  const [maxRounds, setMaxRounds] = useState('25');
  const [instructions, setInstructions] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!settings) return;
    setProvider(settings.provider);
    setModel(settings.model);
    setDeepseekModel(settings.deepseek_model);
    setDeepseekAuth(settings.deepseek_auth);
    setGeminiModel(settings.gemini_model);
    setEffort(settings.effort);
    setRequireApproval(settings.require_approval);
    setMaxRounds(String(settings.max_tool_rounds));
    setInstructions(settings.custom_instructions);
  }, [settings]);

  if (!settings) {
    return <div className="p-4 text-sm text-muted-foreground">Loading settings…</div>;
  }

  const save = async (
    extra: { api_key?: string; deepseek_api_key?: string; gemini_api_key?: string } = {}
  ) => {
    setSaving(true);
    try {
      const rounds = Math.max(1, Math.min(100, parseInt(maxRounds, 10) || 25));
      const updated = await api.updateAssistantSettings({
        provider,
        model: model.trim() || 'claude-opus-5-5',
        deepseek_model: deepseekModel.trim() || 'deepseek-v4-pro',
        deepseek_auth: deepseekAuth,
        gemini_model: geminiModel.trim() || 'gemini-3.8-flash',
        effort,
        require_approval: requireApproval,
        max_tool_rounds: rounds,
        custom_instructions: instructions,
        ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
        ...(deepseekKey.trim() ? { deepseek_api_key: deepseekKey.trim() } : {}),
        ...(geminiKey.trim() ? { gemini_api_key: geminiKey.trim() } : {}),
        ...extra,
      });
      setApiKey('');
      setDeepseekKey('');
      setGeminiKey('');
      onSaved(updated);
      toast.success('Assistant settings saved');
    } catch (err) {
      toast.error('Could not save settings', {
        description: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setSaving(false);
    }
  };

  const dirty =
    provider !== settings.provider ||
    model !== settings.model ||
    deepseekModel !== settings.deepseek_model ||
    deepseekAuth !== settings.deepseek_auth ||
    geminiModel !== settings.gemini_model ||
    effort !== settings.effort ||
    requireApproval !== settings.require_approval ||
    maxRounds !== String(settings.max_tool_rounds) ||
    instructions !== settings.custom_instructions ||
    apiKey.trim() !== '' ||
    deepseekKey.trim() !== '' ||
    geminiKey.trim() !== '';
  // Readiness as saved; once the choice changes, it is only known after saving.
  const showReady = provider === settings.provider;

  const keyStatus = settings.api_key_set
    ? 'A key is stored on this server.'
    : settings.api_key_from_env
      ? 'Using ANTHROPIC_API_KEY from the server environment.'
      : 'No key yet — the assistant cannot answer until one is set.';

  const effortField = (
    <div className="space-y-1.5">
      <Label htmlFor="assistant-effort">Effort</Label>
      <select
        id="assistant-effort"
        className={selectClass}
        value={effort}
        onChange={(e) => setEffort(e.target.value as AssistantEffort)}
      >
        {EFFORTS.map((e) => (
          <option key={e.id} value={e.id}>
            {e.label}
          </option>
        ))}
      </select>
      <p className="text-xs text-muted-foreground">
        How hard the model thinks. Higher effort is slower and uses more tokens.
      </p>
    </div>
  );

  const geminiKeyStatus = settings.gemini_api_key_set
    ? 'A key is stored on this server.'
    : settings.gemini_api_key_from_env
      ? 'Using GEMINI_API_KEY from the server environment.'
      : 'No key yet.';

  const deepseekKeyStatus = settings.deepseek_api_key_set
    ? 'A key is stored on this server.'
    : settings.deepseek_api_key_from_env
      ? 'Using DEEPSEEK_API_KEY from the server environment.'
      : 'No key yet.';

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
      <div className="mx-auto w-full max-w-2xl flex-1 space-y-4 p-3 sm:p-4">
        <section className={sectionClass}>
          <div className="flex items-center justify-between gap-2">
            <h3 id="assistant-provider-label" className="text-sm font-semibold">
              AI provider
            </h3>
            {showReady &&
              (settings.ready ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-success/15 px-2 py-0.5 text-xs font-medium text-success">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                  Ready
                </span>
              ) : (
                <span className="inline-flex items-center gap-1 rounded-full bg-warning/15 px-2 py-0.5 text-xs font-medium text-warning">
                  <CircleAlert className="h-3.5 w-3.5" aria-hidden="true" />
                  Needs sign-in
                </span>
              ))}
          </div>
          <div
            role="radiogroup"
            aria-labelledby="assistant-provider-label"
            className="grid gap-2 sm:grid-cols-3"
          >
            {PROVIDERS.map((p) => (
              <label
                key={p.id}
                className={cn(
                  'flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition-colors',
                  provider === p.id
                    ? 'border-primary bg-primary/5 ring-1 ring-primary'
                    : 'border-border hover:bg-accent/50'
                )}
              >
                <input
                  type="radio"
                  name="assistant-provider"
                  value={p.id}
                  className={cn(radioClass, 'mt-0.5')}
                  checked={provider === p.id}
                  onChange={() => setProvider(p.id)}
                />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{p.name}</span>
                  <span className="block text-xs text-muted-foreground">{p.detail}</span>
                </span>
              </label>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">
            Each provider keeps its own sign-in and model, so you can switch back and forth. Saving
            applies the choice to new messages, including in existing chats.
          </p>

          {provider === 'claude' ? (
            <div className="space-y-1.5">
              <Label htmlFor="assistant-api-key">Claude API key</Label>
              <div className="flex gap-2">
                <Input
                  id="assistant-api-key"
                  type="password"
                  autoComplete="off"
                  placeholder={settings.api_key_set ? '•••••••• (stored)' : 'sk-ant-…'}
                  value={apiKey}
                  onChange={(e) => setApiKey(e.target.value)}
                />
                {settings.api_key_set && (
                  <Button
                    variant="outline"
                    onClick={() => void save({ api_key: '' })}
                    disabled={saving}
                  >
                    Clear
                  </Button>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                {keyStatus} Create a key in the Claude Console (platform.claude.com). The key is
                stored in this server's database and never sent back to the browser. Usage is billed
                to that Console account.
              </p>
            </div>
          ) : provider === 'gemini' ? (
            <div className="space-y-1.5">
              <Label htmlFor="assistant-gemini-key">Gemini API key</Label>
              <div className="flex gap-2">
                <Input
                  id="assistant-gemini-key"
                  type="password"
                  autoComplete="off"
                  placeholder={settings.gemini_api_key_set ? '•••••••• (stored)' : 'AIza…'}
                  value={geminiKey}
                  onChange={(e) => setGeminiKey(e.target.value)}
                />
                {settings.gemini_api_key_set && (
                  <Button
                    variant="outline"
                    onClick={() => void save({ gemini_api_key: '' })}
                    disabled={saving}
                  >
                    Clear
                  </Button>
                )}
              </div>
              <p className="text-xs text-muted-foreground">
                {geminiKeyStatus} Get a free key in Google AI Studio (aistudio.google.com → Get API
                key; no credit card). The free tier allows a limited number of requests per minute
                and per day, and Google may use free-tier prompts and answers — here, your mesh
                messages — to improve its products. The key is stored in this server's database and
                never sent back to the browser.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <fieldset className="space-y-1.5">
                <legend className="text-sm font-medium">Sign in to DeepSeek with</legend>
                <label className="flex min-h-[2rem] cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="radio"
                    className={radioClass}
                    name="deepseek-auth"
                    checked={deepseekAuth === 'account'}
                    onChange={() => setDeepseekAuth('account')}
                  />
                  My DeepSeek account (uses its balance and credits)
                </label>
                <label className="flex min-h-[2rem] cursor-pointer items-center gap-2 text-sm">
                  <input
                    type="radio"
                    className={radioClass}
                    name="deepseek-auth"
                    checked={deepseekAuth === 'api_key'}
                    onChange={() => setDeepseekAuth('api_key')}
                  />
                  An API key
                </label>
              </fieldset>
              {deepseekAuth === 'account' ? (
                <DeepSeekAccountSignIn settings={settings} onSettings={onSaved} />
              ) : (
                <div className="space-y-1.5">
                  <Label htmlFor="assistant-deepseek-key">DeepSeek API key</Label>
                  <div className="flex gap-2">
                    <Input
                      id="assistant-deepseek-key"
                      type="password"
                      autoComplete="off"
                      placeholder={settings.deepseek_api_key_set ? '•••••••• (stored)' : 'sk-…'}
                      value={deepseekKey}
                      onChange={(e) => setDeepseekKey(e.target.value)}
                    />
                    {settings.deepseek_api_key_set && (
                      <Button
                        variant="outline"
                        onClick={() => void save({ deepseek_api_key: '' })}
                        disabled={saving}
                      >
                        Clear
                      </Button>
                    )}
                  </div>
                  <p className="text-xs text-muted-foreground">
                    {deepseekKeyStatus} Create a key on platform.deepseek.com under API keys. It is
                    stored in this server's database and never sent back to the browser.
                  </p>
                </div>
              )}
            </div>
          )}
        </section>

        <section className={sectionClass}>
          <h3 className="text-sm font-semibold">Model</h3>
          {provider === 'claude' ? (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="assistant-model">Model</Label>
                <Input
                  id="assistant-model"
                  list="assistant-model-suggestions"
                  value={model}
                  onChange={(e) => setModel(e.target.value)}
                />
                <datalist id="assistant-model-suggestions">
                  {MODEL_SUGGESTIONS.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </datalist>
              </div>
              {effortField}
            </>
          ) : provider === 'gemini' ? (
            <>
              <div className="space-y-1.5">
                <Label htmlFor="assistant-gemini-model">Model</Label>
                <Input
                  id="assistant-gemini-model"
                  list="assistant-gemini-model-suggestions"
                  value={geminiModel}
                  onChange={(e) => setGeminiModel(e.target.value)}
                />
                <datalist id="assistant-gemini-model-suggestions">
                  {GEMINI_MODEL_SUGGESTIONS.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </datalist>
                <p className="text-xs text-muted-foreground">
                  Which models are free changes over time; Google AI Studio shows the current list
                  and your quota. On Gemini, Extra high and Max effort act as High.
                </p>
              </div>
              {effortField}
            </>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="assistant-deepseek-model">Model</Label>
              <Input
                id="assistant-deepseek-model"
                list="assistant-deepseek-model-suggestions"
                value={deepseekModel}
                onChange={(e) => setDeepseekModel(e.target.value)}
              />
              <datalist id="assistant-deepseek-model-suggestions">
                {DEEPSEEK_MODEL_SUGGESTIONS.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.label}
                  </option>
                ))}
              </datalist>
              <p className="text-xs text-muted-foreground">
                DeepSeek models think before answering on their own; there is no effort setting.
              </p>
            </div>
          )}
        </section>

        <section className={sectionClass}>
          <h3 className="text-sm font-semibold">Safety</h3>
          <div className="flex items-start justify-between gap-4">
            <div>
              <Label htmlFor="assistant-approval">Ask before acting</Label>
              <p className="text-xs text-muted-foreground">
                Sends, setting changes, new bots and schedules wait for your approval in the chat.
                Reading data never asks. Scheduled prompt tasks run unattended either way.
              </p>
            </div>
            <Switch
              id="assistant-approval"
              checked={requireApproval}
              onCheckedChange={setRequireApproval}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="assistant-rounds">Max tool calls per answer</Label>
            <Input
              id="assistant-rounds"
              type="number"
              min={1}
              max={100}
              className="w-28"
              value={maxRounds}
              onChange={(e) => setMaxRounds(e.target.value)}
            />
          </div>
        </section>

        <section className={cn(sectionClass, 'space-y-1.5')}>
          <Label htmlFor="assistant-instructions" className="text-sm font-semibold">
            Standing instructions
          </Label>
          <textarea
            id="assistant-instructions"
            rows={5}
            value={instructions}
            onChange={(e) => setInstructions(e.target.value)}
            placeholder="E.g. Answer in French. Our club net is on #net every Tuesday at 20:00."
            className={textareaClass}
          />
          <p className="text-xs text-muted-foreground">Added to every conversation.</p>
        </section>
      </div>
      <div className="sticky bottom-0 border-t border-border bg-background/95 px-3 py-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))] backdrop-blur sm:px-4">
        <div className="mx-auto flex max-w-2xl items-center justify-between gap-3">
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {dirty ? 'Unsaved changes' : 'All changes saved'}
          </span>
          <Button onClick={() => void save()} disabled={saving || !dirty}>
            {saving ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </div>
    </div>
  );
}

function DeepSeekAccountSignIn({
  settings,
  onSettings,
}: {
  settings: AssistantSettings;
  onSettings: (settings: AssistantSettings) => void;
}) {
  const [login, setLogin] = useState<AssistantDeepSeekLoginStatus | null>(null);
  const [pasted, setPasted] = useState('');
  const [busy, setBusy] = useState(false);

  const finished = useCallback(async () => {
    setLogin(null);
    setPasted('');
    onSettings(await api.getAssistantSettings());
    toast.success('Signed in to DeepSeek');
  }, [onSettings]);

  // Pick up a sign-in already in progress (e.g. after switching tabs).
  useEffect(() => {
    let cancelled = false;
    api
      .getDeepSeekLogin()
      .then((status) => {
        if (!cancelled && status.status === 'pending') setLogin(status);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // While waiting, poll: the sign-in finishes by itself when the browser runs on the server.
  const pending = login?.status === 'pending';
  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => {
      api
        .getDeepSeekLogin()
        .then((status) => {
          if (status.status === 'signed_in') void finished();
          else setLogin(status);
        })
        .catch(() => {});
    }, 2000);
    return () => window.clearInterval(timer);
  }, [pending, finished]);

  const start = async () => {
    // Open the tab synchronously so popup blockers allow it, then point it at the link.
    const tab = window.open('', '_blank');
    setBusy(true);
    try {
      const status = await api.startDeepSeekLogin(navigator.language || 'en');
      setLogin(status);
      if (tab && status.authorize_url) {
        tab.opener = null;
        tab.location.href = status.authorize_url;
      } else {
        tab?.close();
      }
    } catch (err) {
      tab?.close();
      toast.error('Could not start the DeepSeek sign-in', {
        description: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setBusy(false);
    }
  };

  const complete = async () => {
    setBusy(true);
    try {
      const status = await api.completeDeepSeekLogin(pasted.trim());
      if (status.status === 'signed_in') await finished();
      else setLogin(status);
    } catch (err) {
      toast.error('Sign-in not finished', {
        description: err instanceof Error ? err.message : String(err),
      });
    } finally {
      setBusy(false);
    }
  };

  const cancel = async () => {
    setLogin(await api.cancelDeepSeekLogin().catch(() => null));
    setPasted('');
  };

  const signOut = async () => {
    setBusy(true);
    try {
      onSettings(await api.deepSeekLogout());
      toast.success('Signed out of DeepSeek');
    } finally {
      setBusy(false);
    }
  };

  if (settings.deepseek_account_signed_in && !pending) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-md border border-border p-3">
        <div className="text-sm">
          Signed in as{' '}
          <span className="font-medium">
            {settings.deepseek_account_label || 'your DeepSeek account'}
          </span>
          <p className="text-xs text-muted-foreground">
            Requests spend this account&apos;s DeepSeek balance.
          </p>
        </div>
        <Button variant="outline" onClick={() => void signOut()} disabled={busy}>
          Sign out
        </Button>
      </div>
    );
  }

  if (pending && login) {
    return (
      <div className="space-y-2 rounded-md border border-border p-3 text-sm">
        <p>
          Approve the sign-in in the DeepSeek tab
          {login.authorize_url && (
            <>
              {' '}
              (
              <a
                href={login.authorize_url}
                target="_blank"
                rel="noreferrer"
                className="text-primary underline underline-offset-2"
              >
                open it again
              </a>
              )
            </>
          )}
          . If this browser runs on the same machine as the server, this finishes by itself.
        </p>
        <p className="text-xs text-muted-foreground">
          Otherwise the tab ends on a page that cannot load, at an address starting with{' '}
          <code className="rounded bg-muted px-1">http://127.0.0.1</code>. Copy that whole address
          from the address bar and paste it here:
        </p>
        <div className="flex gap-2">
          <Input
            aria-label="Address the DeepSeek tab ended on"
            placeholder="http://127.0.0.1:…/oauth/callback?code=…&state=…"
            value={pasted}
            onChange={(e) => setPasted(e.target.value)}
          />
          <Button onClick={() => void complete()} disabled={busy || !pasted.trim()}>
            Finish
          </Button>
        </div>
        <button
          type="button"
          className="text-xs text-muted-foreground underline"
          onClick={() => void cancel()}
        >
          Cancel sign-in
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      {login?.error && <p className="text-sm text-destructive">{login.error}</p>}
      <Button onClick={() => void start()} disabled={busy}>
        {busy ? 'Starting…' : 'Sign in with DeepSeek'}
      </Button>
      <p className="text-xs text-muted-foreground">
        Uses the same browser sign-in as DeepSeek&apos;s own coding agent, so the assistant spends
        your DeepSeek account balance — no API key needed. This sign-in is not a documented public
        DeepSeek API and may stop working if DeepSeek changes it; an API key is the fallback.
      </p>
    </div>
  );
}

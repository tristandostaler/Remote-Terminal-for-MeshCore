import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AssistantView } from '../components/assistant/AssistantView';
import { AssistantMarkdown } from '../components/assistant/AssistantMarkdown';
import { AssistantSettingsPanel } from '../components/assistant/AssistantSettingsPanel';
import type { AssistantConversation, AssistantSettings } from '../types';

function settings(overrides: Partial<AssistantSettings> = {}): AssistantSettings {
  return {
    provider: 'claude',
    model: 'claude-opus-5-5',
    effort: 'medium',
    require_approval: true,
    max_tool_rounds: 25,
    custom_instructions: '',
    api_key_set: true,
    api_key_from_env: false,
    deepseek_model: 'deepseek-v4-pro',
    deepseek_auth: 'account',
    deepseek_api_key_set: false,
    deepseek_api_key_from_env: false,
    deepseek_account_signed_in: false,
    deepseek_account_label: '',
    gemini_model: 'gemini-3.8-flash',
    gemini_api_key_set: false,
    gemini_api_key_from_env: false,
    ready: true,
    ...overrides,
  };
}

function conversation(overrides: Partial<AssistantConversation> = {}): AssistantConversation {
  return {
    id: 'c1',
    title: 'say hi',
    origin: 'chat',
    task_id: null,
    created_at: 1,
    updated_at: 1,
    messages: [],
    pending_tool_calls: [],
    busy: false,
    can_continue: false,
    ...overrides,
  };
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

type Handler = (init?: RequestInit) => unknown;

function mockFetch(routes: [string, Handler][]) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method ?? 'GET').toUpperCase();
    for (const [key, handler] of routes) {
      const [routeMethod, fragment] = key.split(' ');
      if (method === routeMethod && url.endsWith(fragment)) {
        return jsonResponse(handler(init));
      }
    }
    return jsonResponse({ detail: `unmocked ${method} ${url}` }, 404);
  });
}

const PAUSED = conversation({
  messages: [
    {
      id: 1,
      role: 'user',
      content: [
        { type: 'text', text: '<context>Operator time: now</context>' },
        { type: 'text', text: 'say hi on Public' },
      ],
      created_at: 1,
    },
    {
      id: 2,
      role: 'assistant',
      content: [
        { type: 'text', text: 'I will **send** it.' },
        {
          type: 'tool_use',
          id: 't1',
          name: 'send_channel_message',
          input: { channel: 'Public', text: 'hi' },
        },
      ],
      created_at: 2,
    },
  ],
  pending_tool_calls: [
    {
      id: 't1',
      name: 'send_channel_message',
      input: { channel: 'Public', text: 'hi' },
      summary: 'Send on Public: “hi”',
      needs_approval: true,
    },
  ],
});

describe('AssistantView', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('asks for approval and sends the decision', async () => {
    const approvals: unknown[] = [];
    mockFetch([
      ['GET /assistant/settings', () => settings()],
      ['GET /assistant/conversations', () => []],
      ['POST /assistant/conversations', () => conversation({ title: '' })],
      ['GET /assistant/conversations/c1', () => PAUSED],
      ['POST /assistant/conversations/c1/messages', () => PAUSED],
      [
        'POST /assistant/conversations/c1/approval',
        (init) => {
          approvals.push(JSON.parse(String(init?.body)));
          return conversation({ messages: PAUSED.messages });
        },
      ],
    ]);
    const user = userEvent.setup();
    render(<AssistantView channels={[]} contacts={[]} />);

    await user.type(screen.getByPlaceholderText('Ask the assistant…'), 'say hi on Public{Enter}');

    expect(await screen.findByText('Send on Public: “hi”')).toBeInTheDocument();
    expect(screen.getByText('say hi on Public')).toBeInTheDocument();
    expect(screen.queryByText(/Operator time/)).not.toBeInTheDocument();
    expect(screen.getByText('send').tagName).toBe('STRONG');

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(approvals).toHaveLength(1));
    expect(approvals[0]).toMatchObject({ approve: true });
  });

  it('points to settings when no API key is configured', async () => {
    mockFetch([
      ['GET /assistant/settings', () => settings({ api_key_set: false, ready: false })],
      ['GET /assistant/conversations', () => []],
    ]);
    render(<AssistantView channels={[]} contacts={[]} />);
    expect(await screen.findByText(/to start using the assistant/)).toBeInTheDocument();
  });

  it('shows the error from a failed send', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/assistant/settings')) return jsonResponse(settings());
      if (url.endsWith('/assistant/conversations') && method === 'GET') return jsonResponse([]);
      if (url.endsWith('/assistant/conversations')) return jsonResponse(conversation());
      if (url.endsWith('/messages'))
        return jsonResponse({ detail: 'Claude rejected the API key' }, 502);
      return jsonResponse(conversation());
    });
    const user = userEvent.setup();
    render(<AssistantView channels={[]} contacts={[]} />);
    await user.type(screen.getByPlaceholderText('Ask the assistant…'), 'hello{Enter}');
    expect(await screen.findByText('Claude rejected the API key')).toBeInTheDocument();
  });
});

const USER_TURN = {
  id: 1,
  role: 'user' as const,
  content: [
    { type: 'text', text: '<context>Operator time: now</context>' },
    { type: 'text', text: 'how is the mesh?' },
  ],
  created_at: 1,
};

const ANSWERED = conversation({
  title: 'how is the mesh?',
  messages: [
    USER_TURN,
    {
      id: 2,
      role: 'assistant',
      provider: 'claude',
      content: [{ type: 'text', text: 'All quiet.' }],
      created_at: 2,
    },
  ],
});

describe('AssistantView chat actions', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('retries a failed answer without sending the message again', async () => {
    let failed = false;
    const calls: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      calls.push(`${method} ${url.replace(/^.*\/api/, '')}`);
      if (url.endsWith('/assistant/settings')) return jsonResponse(settings());
      if (url.endsWith('/assistant/conversations') && method === 'GET') return jsonResponse([]);
      if (url.endsWith('/assistant/conversations')) return jsonResponse(conversation());
      if (url.endsWith('/messages')) {
        failed = true;
        return jsonResponse({ detail: 'Overloaded, try again' }, 502);
      }
      if (url.endsWith('/retry')) return jsonResponse(ANSWERED);
      return jsonResponse(
        failed ? conversation({ messages: [USER_TURN], can_continue: true }) : conversation()
      );
    });
    const user = userEvent.setup();
    render(<AssistantView channels={[]} contacts={[]} />);
    await user.type(screen.getByPlaceholderText('Ask the assistant…'), 'how is the mesh?{Enter}');
    expect(await screen.findByText('Overloaded, try again')).toBeInTheDocument();

    await user.click(await screen.findByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('All quiet.')).toBeInTheDocument();
    expect(calls.filter((c) => c.endsWith('/messages'))).toHaveLength(1);
    expect(calls).toContain('POST /assistant/conversations/c1/retry');
  });

  it('edits a sent message and regenerates an answer', async () => {
    const edits: unknown[] = [];
    let regenerated = 0;
    mockFetch([
      ['GET /assistant/settings', () => settings()],
      ['GET /assistant/conversations', () => []],
      ['POST /assistant/conversations', () => conversation({ title: '' })],
      ['POST /assistant/conversations/c1/messages', () => ANSWERED],
      ['GET /assistant/conversations/c1', () => ANSWERED],
      [
        'PATCH /assistant/conversations/c1/messages/1',
        (init) => {
          edits.push(JSON.parse(String(init?.body)));
          return ANSWERED;
        },
      ],
      [
        'POST /assistant/conversations/c1/regenerate',
        () => {
          regenerated += 1;
          return ANSWERED;
        },
      ],
    ]);
    const user = userEvent.setup();
    render(<AssistantView channels={[]} contacts={[]} />);
    await user.type(screen.getByPlaceholderText('Ask the assistant…'), 'how is the mesh?{Enter}');
    expect(await screen.findByText('All quiet.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Regenerate answer' }));
    await waitFor(() => expect(regenerated).toBe(1));

    await user.click(await screen.findByRole('button', { name: 'Edit message' }));
    const box = screen.getByLabelText('Edit message');
    await user.clear(box);
    await user.type(box, 'any outages?');
    await user.click(screen.getByRole('button', { name: 'Save & send' }));
    await waitFor(() => expect(edits).toHaveLength(1));
    expect(edits[0]).toMatchObject({ text: 'any outages?' });
  });

  it('stops the answer being written', async () => {
    let finish: (value: Response) => void = () => {};
    const stops: string[] = [];
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
      const url = String(input);
      const method = (init?.method ?? 'GET').toUpperCase();
      if (url.endsWith('/assistant/settings')) return jsonResponse(settings());
      if (url.endsWith('/assistant/conversations') && method === 'GET') return jsonResponse([]);
      if (url.endsWith('/assistant/conversations')) return jsonResponse(conversation());
      if (url.endsWith('/messages')) {
        return new Promise<Response>((resolve) => {
          finish = resolve;
        });
      }
      if (url.endsWith('/stop')) {
        stops.push(url);
        finish(jsonResponse(conversation({ messages: [USER_TURN] })));
        return jsonResponse(conversation({ busy: true }));
      }
      return jsonResponse(conversation({ busy: true, messages: [USER_TURN] }));
    });
    const user = userEvent.setup();
    render(<AssistantView channels={[]} contacts={[]} />);
    await user.type(screen.getByPlaceholderText('Ask the assistant…'), 'long job{Enter}');

    await user.click(await screen.findByRole('button', { name: 'Stop answer' }));
    await waitFor(() => expect(stops).toHaveLength(1));
    expect(await screen.findByRole('button', { name: 'Send' })).toBeInTheDocument();
  });
});

describe('DeepSeek settings', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('labels the chat with the DeepSeek model and asks to sign in', async () => {
    mockFetch([
      ['GET /assistant/settings', () => settings({ provider: 'deepseek', ready: false })],
      ['GET /assistant/conversations', () => []],
    ]);
    render(<AssistantView channels={[]} contacts={[]} />);
    expect(await screen.findByText('DeepSeek · deepseek-v4-pro')).toBeInTheDocument();
    expect(screen.getByText(/Sign in with your DeepSeek account/)).toBeInTheDocument();
  });

  it('labels a Gemini chat and saves a Gemini key', async () => {
    const saved: unknown[] = [];
    mockFetch([
      [
        'PATCH /assistant/settings',
        (init) => {
          saved.push(JSON.parse(String(init?.body)));
          return settings({ provider: 'gemini', gemini_api_key_set: true });
        },
      ],
    ]);
    const user = userEvent.setup();
    render(
      <AssistantSettingsPanel
        settings={settings({ provider: 'gemini', ready: false })}
        onSaved={() => {}}
      />
    );
    await user.type(screen.getByLabelText('Gemini API key'), 'AIza-test');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(saved).toHaveLength(1));
    expect(saved[0]).toMatchObject({
      provider: 'gemini',
      gemini_model: 'gemini-3.8-flash',
      gemini_api_key: 'AIza-test',
    });
  });

  it('finishes an account sign-in from a pasted address', async () => {
    const completed: unknown[] = [];
    const pending = {
      status: 'pending',
      authorize_url: 'https://platform.deepseek.com/dsh/authorize?id=a1',
      redirect_uri: 'http://127.0.0.1:5555/oauth/callback',
      expires_at: 9999999999,
      error: null,
      account_label: '',
    };
    mockFetch([
      ['GET /assistant/deepseek/login', () => ({ ...pending, status: 'idle' })],
      ['POST /assistant/deepseek/login', () => pending],
      [
        'POST /assistant/deepseek/login/complete',
        (init) => {
          completed.push(JSON.parse(String(init?.body)));
          return { ...pending, status: 'signed_in', account_label: 'Operator' };
        },
      ],
      [
        'GET /assistant/settings',
        () =>
          settings({
            provider: 'deepseek',
            deepseek_account_signed_in: true,
            deepseek_account_label: 'Operator',
          }),
      ],
    ]);
    const tab = { opener: {}, location: { href: '' }, close: vi.fn() };
    vi.spyOn(window, 'open').mockReturnValue(tab as unknown as Window);
    const onSaved = vi.fn();
    const user = userEvent.setup();
    render(
      <AssistantSettingsPanel settings={settings({ provider: 'deepseek' })} onSaved={onSaved} />
    );

    await user.click(screen.getByRole('button', { name: 'Sign in with DeepSeek' }));
    await waitFor(() => expect(tab.location.href).toBe(pending.authorize_url));
    const pasteBox = await screen.findByLabelText('Address the DeepSeek tab ended on');
    await user.type(pasteBox, 'http://127.0.0.1:5555/oauth/callback?code=c&state=s');
    await user.click(screen.getByRole('button', { name: 'Finish' }));

    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(completed[0]).toEqual({
      callback_url: 'http://127.0.0.1:5555/oauth/callback?code=c&state=s',
    });
    expect(onSaved.mock.calls[0][0].deepseek_account_signed_in).toBe(true);
  });
});

describe('AssistantMarkdown', () => {
  it('renders lists, code and refuses unsafe links', () => {
    render(
      <AssistantMarkdown
        text={'## Summary\n- one `x`\n- two\n\n[bad](javascript:alert(1)) [ok](https://a.b)'}
      />
    );
    expect(screen.getAllByRole('listitem')).toHaveLength(2);
    expect(screen.getByText('x').tagName).toBe('CODE');
    expect(screen.queryByRole('link', { name: 'bad' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'ok' })).toHaveAttribute('href', 'https://a.b');
  });
});

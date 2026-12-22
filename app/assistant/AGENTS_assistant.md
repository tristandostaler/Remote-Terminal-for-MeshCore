# AI Assistant Architecture

A chat assistant (Claude, DeepSeek or Google Gemini) that can read and operate this server:
summarise and search messages, send, schedule work, write bots, and reach every
other feature through the server's own REST API. Frontend: `#assistant`
(`frontend/src/components/assistant/`). Tertiary feature: best-effort, never on
the message path.

## The pieces

- `provider.py` — the provider seam. `ClaudeProvider` calls the Messages API
  through the official `anthropic` SDK (`client.beta.messages.create`) with a
  manual tool loop (the engine owns the loop because it must pause for operator
  approval). Defaults: `claude-opus-5-5`, effort `medium`, adaptive thinking
  (left implicit), `max_tokens` 16000, prompt caching (system breakpoint +
  top-level automatic breakpoint), and the server-side refusal fallback
  (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`) for the models
  in `_FALLBACK_MODELS`. Effort is omitted for models that reject it. SDK errors
  become `AssistantProviderError` with operator-readable text (502 from the
  router). A future provider implements `AssistantProvider.complete` and
  translates to/from the Anthropic block format at its edge, because that format
  is also the storage format.
- DeepSeek (`DeepSeekProvider`) uses the same SDK against DeepSeek's
  Anthropic-compatible endpoint `https://api.deepseek.com/anthropic`, sending only
  standard Messages fields (no betas, effort, fallback or cache_control). Two
  credentials: an API key (`Authorization: Bearer`, falling back to
  `DEEPSEEK_API_KEY` — never to `ANTHROPIC_API_KEY`, which is why the key is
  always passed explicitly), or a DeepSeek **account token** sent as
  `x-dsh-auth-token` with the SDK's Authorization header omitted; that spends the
  account's balance. `config_from_settings` / `provider_ready` pick the active
  provider's model and credential from the settings row.
- Gemini (`GeminiProvider`) calls Google's native REST API
  (`…/v1beta/models/{model}:generateContent`, key in `x-goog-api-key`, from the
  settings or `GEMINI_API_KEY` / `GOOGLE_API_KEY`) with plain `httpx`; the free
  tier needs only an AI Studio key. `gemini.py` translates: text ↔ text parts,
  tool_use ↔ `functionCall`, tool_result → `functionResponse` (named from the
  matching tool_use, Gemini's call id echoed when it gave one), other parts kept
  as `gemini_part` blocks and replayed untouched. Gemini's `thoughtSignature`s
  must return on the same part or current models answer 400, so stored blocks
  carry them under a `gemini` key. Effort maps to `thinkingLevel`
  (xhigh/max → HIGH). A 429 (`RESOURCE_EXHAUSTED`) reads as "free-tier quota used
  up".
- `deepseek_account.py` — "Sign in with DeepSeek" (`deepseek_login`). It mirrors
  the browser sign-in of DeepSeek's own coding agent (DeepSeek Harness), as
  implemented by the open-source cc-haha client: PKCE S256, `auth_init` /
  `auth_exchange` on `platform.deepseek.com/auth-api/v0/dsh/…`, a
  `http://127.0.0.1:<ephemeral>/oauth/callback` redirect, Harness client headers
  (`CLIENT_VERSION`), and an opaque token with no expiry or refresh. **Not a
  documented public API** — when DeepSeek changes it, the API key is the
  fallback. The redirect lands on 127.0.0.1 of the *browser's* machine: a
  temporary loopback listener finishes the sign-in when that is this server;
  otherwise the operator pastes the dead page's address into Settings
  (`/deepseek/login/complete`). The PKCE verifier never leaves the server and
  `state` is compared in constant time. Sign-out calls `users/logout` (best
  effort) and clears the token. The token and device id live in
  `assistant_settings` and are never returned by the API; `/api/assistant` is
  also off-limits to `call_api`.
- `engine.py` — the conversation loop (`assistant_engine`): send stored history,
  store the model's turn verbatim, run tools, store results, repeat up to
  `max_tool_rounds`. One `asyncio.Lock` per conversation; `is_busy` drives the
  UI's polling and the router's 409.
- `tools.py` — the tool registry. Curated tools (overview, channels, contacts,
  `read_messages`, sends, statistics, scheduled tasks, bots) plus three generic
  ones: `list_api_endpoints`, `describe_api_endpoint` (from `app.openapi()`) and
  `call_api`, which calls the REST API **in-process** through
  `httpx.ASGITransport` (Basic Auth header added when configured). Each `Tool`
  declares `writes` (bool, or a function of the input — `call_api` is a write for
  any non-GET) and a `summarize` used on the approval card. After a write
  succeeds, `execute_tool` broadcasts a `data_changed` WebSocket event, because
  many endpoints (mark-all-read, favorites, mute, settings) broadcast nothing and
  rely on the calling browser to update itself; open browsers refetch on it.
  Tool output should answer the question in one call and say what it covers:
  the window and filters it resolved, and whether the data is partial
  (`get_bot_stats` says so when the capped `bot_runs` table no longer reaches
  the window start). Bot usage is split by what started each run
  (`BotRunRepository.per_bot`): **commands** (a keyword, or a DM answered by
  default), **passive** (an `on_message` or legacy bot running on every
  in-scope message), **scheduled** and **other**. Usage is ranked by commands,
  since a passive listener fires on nearly every message. `list_api_endpoints`
  groups endpoints by OpenAPI tag, and its filter matches the tag too.
- `tasks.py` — scheduled tasks and their ticker (`task_scheduler`, 20 s, started
  in `main.py` lifespan). `message` tasks send fixed text (no AI call at fire
  time); `prompt` tasks run `assistant_engine.run_prompt_task` in a fresh
  conversation (`origin = "task"`).
- `app/repository/assistant.py`, `app/routers/assistant.py`, migration 095.

## Invariants worth keeping

- **History is append-only and replayed verbatim.** Content blocks are stored as
  the SDK returned them (`model_dump(by_alias=True, exclude_none=True)`) and sent
  back unchanged — thinking blocks included. Current Claude models bind thinking
  blocks to the conversation that produced them; editing, reordering or dropping
  a stored block breaks that. Never "clean up" stored turns; append instead.
- **Edit and regenerate supersede a tail, never rewrite it.** Editing an operator
  message (`PATCH …/messages/{id}`) or regenerating the last answer stamps that
  turn and every later one with `superseded_at` (migration 096);
  `get_messages` leaves them out of the view and the replay. The live prefix
  stays byte-identical, nothing is deleted, and an edit of a message whose turn
  answered pending calls re-answers them ("superseded") in the new turn. Effects
  of tools that already ran (a message sent on the mesh) are not undone.
- **Stop is cooperative.** `stop` cancels the provider call in flight
  (`_inflight`) and the loop raises `AssistantStopped` at its next step; a tool
  that is already running finishes. `_close_stopped` answers calls that never
  ran with `STOPPED_RESULT` and appends an assistant note (`provider = "stop"`,
  replayed in portable form) so the history keeps alternating.
- **Retry needs no new turn.** A failed answer leaves the history ending on a
  user turn (`can_continue`); `retry` runs the loop again from there, so the
  operator's message is never stored twice.
- **Provider-specific content belongs to the provider that wrote it.** Each
  assistant turn stores its `provider`; `replay_messages` sends turns written by
  another provider in a portable form — only text and tool calls, without
  thinking blocks, Gemini signatures or `gemini_part` blocks — so an operator can
  switch provider mid-chat. The stored rows are never modified.
- **Pending approval is derived, not stored.** The `tool_use` blocks of a
  trailing assistant turn are the calls still waiting (`pending_tool_uses`).
  Approve runs them all; decline answers write-calls with an error result
  (reads still run). A new user message while calls are pending answers them
  ("superseded") *in the same user turn*, before the text, since the API needs
  every `tool_use` answered. A restart loses nothing.
- **Stable prefix for caching.** The system prompt and tool list must stay
  byte-identical between requests: no timestamps, node names or per-request data
  in them. The operator's clock and time zone, and this node's name and key
  (from the radio's `self_info`), ride in a `<context>…</context>` text block
  at the start of each user turn (the frontend hides those blocks).
  Operator "standing instructions" are appended to the system prompt; changing
  them invalidates the cache, which is expected.
- **Approval covers everything that changes state.** New tools that send,
  configure, create or delete must set `writes=True` (or a predicate). Reads never
  ask. Unattended prompt tasks (`ToolContext.unattended`) skip approval: creating
  the task is the approval, and when the assistant created it, that call was
  itself approved (unless the operator turned approval off).
- **The assistant cannot reach its own endpoints.** `_BLOCKED_API_PREFIXES`
  keeps `call_api` off `/api/assistant` (recursion, its own API key),
  `/api/radio/private-key`, `/api/ws` and `/api/hooks`.
- **The API key is write-only.** Stored in `assistant_settings.api_key`; the
  settings response only carries `api_key_set` / `api_key_from_env`. An empty
  stored key falls back to `ANTHROPIC_API_KEY` (SDK default resolution).
- **Cron day-of-week is 0 = Monday** (shared `app/bots/cron.py`), evaluated in
  the task's own IANA time zone. `next_run_at` is computed before a task fires so
  a slow prompt run never double-fires; one-shot tasks disable themselves; a
  one-shot more than 6 h overdue (server was down) is marked missed, not fired.

## Tests

`tests/test_assistant.py` (scripted fake provider — never calls Claude),
`tests/test_assistant_gemini.py` (Gemini translation, signature round trip
through the engine, errors), `tests/test_assistant_deepseek.py` (DeepSeek request shape over a mock transport,
provider switching, the sign-in flow against a fake platform, loopback included),
`tests/test_assistant_actions.py` (retry, regenerate, edit, stop, rename),
`tests/test_migrations/test_migration_095.py`, `test_migration_096.py`,
`frontend/src/test/assistantView.test.tsx`, `frontend/src/test/assistantCron.test.ts`,
`frontend/src/test/assistantMarkdown.test.tsx`.

Replies render through `AssistantMarkdown.tsx` (react-markdown + remark-gfm):
never raw HTML (`skipHtml`), links only for http(s)/mailto/`#`, images shown
as links and never fetched, a bare-JSON reply pretty-printed.

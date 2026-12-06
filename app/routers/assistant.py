"""AI assistant endpoints: settings, conversations, approvals, scheduled tasks."""

from __future__ import annotations

import time

from fastapi import APIRouter, HTTPException

from app.assistant.deepseek_account import DeepSeekAccountError, deepseek_login
from app.assistant.engine import assistant_engine
from app.assistant.provider import (
    AssistantProviderError,
    api_key_in_environment,
    deepseek_key_in_environment,
    gemini_env_key,
    provider_ready,
)
from app.assistant.tasks import (
    TaskValidationError,
    create_task,
    run_task,
    update_task,
    with_target_name,
)
from app.models import (
    AssistantApprovalRequest,
    AssistantConversation,
    AssistantConversationSummary,
    AssistantCreateConversationRequest,
    AssistantDeepSeekLoginComplete,
    AssistantDeepSeekLoginStart,
    AssistantDeepSeekLoginStatus,
    AssistantEditMessageRequest,
    AssistantRenameConversationRequest,
    AssistantRunRequest,
    AssistantSendRequest,
    AssistantSettings,
    AssistantSettingsUpdate,
    AssistantTask,
    AssistantTaskCreateRequest,
    AssistantTaskUpdateRequest,
)
from app.repository.assistant import (
    AssistantConversationRepository,
    AssistantSettingsRepository,
    AssistantTaskRepository,
)

router = APIRouter(prefix="/assistant", tags=["assistant"])


async def _settings_response() -> AssistantSettings:
    raw = await AssistantSettingsRepository.get_raw()
    return AssistantSettings(
        provider=raw["provider"],
        model=raw["model"],
        effort=raw["effort"],
        require_approval=raw["require_approval"],
        max_tool_rounds=raw["max_tool_rounds"],
        custom_instructions=raw["custom_instructions"],
        api_key_set=bool(raw["api_key"]),
        api_key_from_env=api_key_in_environment(),
        deepseek_model=raw["deepseek_model"],
        deepseek_auth=raw["deepseek_auth"],
        deepseek_api_key_set=bool(raw["deepseek_api_key"]),
        deepseek_api_key_from_env=deepseek_key_in_environment(),
        deepseek_account_signed_in=bool(raw["deepseek_account_token"]),
        deepseek_account_label=raw["deepseek_account_label"],
        gemini_model=raw["gemini_model"],
        gemini_api_key_set=bool(raw["gemini_api_key"]),
        gemini_api_key_from_env=bool(gemini_env_key()),
        ready=provider_ready(raw),
    )


@router.get("/settings", response_model=AssistantSettings)
async def get_settings() -> AssistantSettings:
    """Assistant settings. The API key is never returned, only whether one is set."""
    return await _settings_response()


@router.patch("/settings", response_model=AssistantSettings)
async def update_settings(body: AssistantSettingsUpdate) -> AssistantSettings:
    """Update assistant settings; `api_key: ""` / `deepseek_api_key: ""` clear a stored key."""
    fields = body.model_dump(exclude_none=True)
    for key in ("api_key", "deepseek_api_key", "gemini_api_key"):
        if key in fields:
            fields[key] = fields[key].strip()
    await AssistantSettingsRepository.update(**fields)
    return await _settings_response()


async def _login_status() -> AssistantDeepSeekLoginStatus:
    raw = await AssistantSettingsRepository.get_raw()
    return AssistantDeepSeekLoginStatus(
        **deepseek_login.status(
            raw["deepseek_account_label"] if raw["deepseek_account_token"] else ""
        )
    )


@router.post("/deepseek/login", response_model=AssistantDeepSeekLoginStatus)
async def start_deepseek_login(body: AssistantDeepSeekLoginStart) -> AssistantDeepSeekLoginStatus:
    """Start signing in with a DeepSeek account; open the returned `authorize_url`.

    If the browser runs on this server's machine the sign-in completes on its own
    (poll `GET /deepseek/login`). Otherwise the browser ends on an unreachable
    127.0.0.1 page: post that page's address to `/deepseek/login/complete`.
    """
    try:
        await deepseek_login.start(body.locale)
    except DeepSeekAccountError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return await _login_status()


@router.get("/deepseek/login", response_model=AssistantDeepSeekLoginStatus)
async def deepseek_login_status() -> AssistantDeepSeekLoginStatus:
    """Where the current DeepSeek sign-in attempt stands."""
    return await _login_status()


@router.post("/deepseek/login/complete", response_model=AssistantDeepSeekLoginStatus)
async def complete_deepseek_login(
    body: AssistantDeepSeekLoginComplete,
) -> AssistantDeepSeekLoginStatus:
    """Finish a DeepSeek sign-in from the address the browser ended on."""
    try:
        await deepseek_login.complete(body.callback_url)
    except DeepSeekAccountError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await _login_status()


@router.delete("/deepseek/login", response_model=AssistantDeepSeekLoginStatus)
async def cancel_deepseek_login() -> AssistantDeepSeekLoginStatus:
    """Abandon the sign-in attempt in progress."""
    await deepseek_login.cancel()
    return await _login_status()


@router.post("/deepseek/logout", response_model=AssistantSettings)
async def deepseek_logout() -> AssistantSettings:
    """Sign out of the DeepSeek account (revoked on DeepSeek when reachable) and forget it."""
    await deepseek_login.sign_out()
    return await _settings_response()


async def _conversation_or_404(conversation_id: str) -> AssistantConversation:
    conversation = await assistant_engine.get_conversation(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@router.get("/conversations", response_model=list[AssistantConversationSummary])
async def list_conversations() -> list[AssistantConversationSummary]:
    """Conversations, most recently active first (chats and scheduled-task runs)."""
    return await AssistantConversationRepository.get_all()


@router.post("/conversations", response_model=AssistantConversation)
async def create_conversation(body: AssistantCreateConversationRequest) -> AssistantConversation:
    """Start an empty conversation."""
    summary = await AssistantConversationRepository.create(body.title or "")
    return await _conversation_or_404(summary.id)


@router.get("/conversations/{conversation_id}", response_model=AssistantConversation)
async def get_conversation(conversation_id: str) -> AssistantConversation:
    """One conversation with its messages and any tool calls awaiting approval."""
    return await _conversation_or_404(conversation_id)


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str) -> dict[str, str]:
    """Delete a conversation and its messages."""
    if assistant_engine.is_busy(conversation_id):
        raise HTTPException(status_code=409, detail="The assistant is still working here")
    if not await AssistantConversationRepository.delete(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"status": "deleted"}


@router.post("/conversations/{conversation_id}/messages", response_model=AssistantConversation)
async def send_message(conversation_id: str, body: AssistantSendRequest) -> AssistantConversation:
    """Send the operator's message and run the assistant until it answers or needs approval."""
    await _conversation_or_404(conversation_id)
    if assistant_engine.is_busy(conversation_id):
        raise HTTPException(status_code=409, detail="The assistant is still working here")
    try:
        await assistant_engine.send_user_message(conversation_id, body.text, body.timezone)
    except AssistantProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return await _conversation_or_404(conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=AssistantConversation)
async def rename_conversation(
    conversation_id: str, body: AssistantRenameConversationRequest
) -> AssistantConversation:
    """Rename a conversation."""
    await _conversation_or_404(conversation_id)
    await AssistantConversationRepository.rename(conversation_id, " ".join(body.title.split()))
    return await _conversation_or_404(conversation_id)


@router.post("/conversations/{conversation_id}/stop", response_model=AssistantConversation)
async def stop_answer(conversation_id: str) -> AssistantConversation:
    """Stop the answer being written. A tool already running finishes first."""
    await _conversation_or_404(conversation_id)
    if not assistant_engine.stop(conversation_id):
        raise HTTPException(status_code=409, detail="Nothing is running in this conversation")
    return await _conversation_or_404(conversation_id)


async def _run(conversation_id: str, action) -> AssistantConversation:
    await _conversation_or_404(conversation_id)
    if assistant_engine.is_busy(conversation_id):
        raise HTTPException(status_code=409, detail="The assistant is still working here")
    try:
        await action()
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AssistantProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return await _conversation_or_404(conversation_id)


@router.post("/conversations/{conversation_id}/retry", response_model=AssistantConversation)
async def retry_answer(conversation_id: str, body: AssistantRunRequest) -> AssistantConversation:
    """Try again after an answer failed or was stopped (nothing is replaced)."""
    return await _run(
        conversation_id, lambda: assistant_engine.retry(conversation_id, body.timezone)
    )


@router.post("/conversations/{conversation_id}/regenerate", response_model=AssistantConversation)
async def regenerate_answer(
    conversation_id: str, body: AssistantRunRequest
) -> AssistantConversation:
    """Answer the operator's last message again; the previous answer is replaced."""
    return await _run(
        conversation_id, lambda: assistant_engine.regenerate(conversation_id, body.timezone)
    )


@router.patch(
    "/conversations/{conversation_id}/messages/{message_id}",
    response_model=AssistantConversation,
)
async def edit_message(
    conversation_id: str, message_id: int, body: AssistantEditMessageRequest
) -> AssistantConversation:
    """Edit one of the operator's messages: it and everything after it are replaced."""
    return await _run(
        conversation_id,
        lambda: assistant_engine.edit_message(
            conversation_id, message_id, body.text, body.timezone
        ),
    )


@router.post("/conversations/{conversation_id}/approval", response_model=AssistantConversation)
async def resolve_approval(
    conversation_id: str, body: AssistantApprovalRequest
) -> AssistantConversation:
    """Approve (run) or decline the tool calls waiting in a conversation, then continue."""
    await _conversation_or_404(conversation_id)
    if assistant_engine.is_busy(conversation_id):
        raise HTTPException(status_code=409, detail="The assistant is still working here")
    try:
        await assistant_engine.resolve_pending(conversation_id, body.approve, body.timezone)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AssistantProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return await _conversation_or_404(conversation_id)


@router.get("/tasks", response_model=list[AssistantTask])
async def list_tasks() -> list[AssistantTask]:
    """Scheduled assistant tasks."""
    return [await with_target_name(task) for task in await AssistantTaskRepository.get_all()]


@router.post("/tasks", response_model=AssistantTask)
async def create_task_route(body: AssistantTaskCreateRequest) -> AssistantTask:
    """Create a one-shot (`run_at`) or recurring (`cron`) task."""
    try:
        task = await create_task(**body.model_dump())
    except TaskValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await with_target_name(task)


@router.patch("/tasks/{task_id}", response_model=AssistantTask)
async def update_task_route(task_id: str, body: AssistantTaskUpdateRequest) -> AssistantTask:
    """Edit a task; the next run time is recomputed."""
    try:
        task = await update_task(task_id, **body.model_dump(exclude_none=True))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Task not found") from exc
    except TaskValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return await with_target_name(task)


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str) -> dict[str, str]:
    """Delete a task."""
    if not await AssistantTaskRepository.delete(task_id):
        raise HTTPException(status_code=404, detail="Task not found")
    return {"status": "deleted"}


@router.post("/tasks/{task_id}/run", response_model=AssistantTask)
async def run_task_now(task_id: str) -> AssistantTask:
    """Run a task immediately (its schedule is unchanged)."""
    task = await AssistantTaskRepository.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        result = await run_task(task)
    except Exception as exc:
        result = f"Failed: {exc}"
    updated = await AssistantTaskRepository.update(
        task_id, last_run_at=int(time.time()), last_result=result[:500]
    )
    assert updated is not None
    return await with_target_name(updated)

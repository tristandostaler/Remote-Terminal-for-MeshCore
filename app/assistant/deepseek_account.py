"""Sign in with a DeepSeek account, so the assistant spends that account's balance.

This follows the browser sign-in that DeepSeek's own coding agent (DeepSeek
Harness, ``dsh``) uses. It is not a documented public API: the endpoints,
request fields and client headers below are those of the DeepSeek Harness
release named in ``CLIENT_VERSION``, as implemented by the open-source cc-haha
client. DeepSeek can change them at any time; when it does, the operator falls
back to a DeepSeek API key.

The flow (OAuth-style authorization code with PKCE):

1. ``POST {PLATFORM}/auth-api/v0/dsh/auth_init`` with the PKCE challenge, a
   random ``state`` and ``redirect_uri = http://127.0.0.1:<port>/oauth/callback``.
   The answer carries the ``authorize_url`` the operator opens in a browser.
2. After the operator approves on platform.deepseek.com, the browser is sent to
   ``redirect_uri?code=…&state=…``.
3. ``POST {PLATFORM}/auth-api/v0/dsh/auth_exchange`` with that code and the
   PKCE verifier returns an opaque ``token`` (no expiry, no refresh). Inference
   requests send it as ``x-dsh-auth-token`` to ``api.deepseek.com/anthropic``.

Step 2 lands on 127.0.0.1 *of the machine running the browser*. When that is
this server, a short-lived loopback listener catches the redirect and the
sign-in finishes on its own. When the browser runs elsewhere (a phone, a laptop
talking to a Raspberry Pi, Docker), the page fails to load; the operator copies
that page's address and pastes it into the settings, and :meth:`complete`
finishes the exchange from it. Either way the code is useless without the PKCE
verifier, which never leaves this server.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import logging
import platform
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from app.repository.assistant import AssistantSettingsRepository

logger = logging.getLogger(__name__)

PLATFORM_ORIGIN = "https://platform.deepseek.com"
CLIENT_VERSION = "0.2.1-alpha.2"  # DeepSeek Harness release this protocol follows
CALLBACK_PATH = "/oauth/callback"
AUTH_HEADER = "x-dsh-auth-token"
MAX_ATTEMPT_SECONDS = 600
_MAX_BODY_BYTES = 65536


class DeepSeekAccountError(Exception):
    """A sign-in step failed; the text is safe to show the operator."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pkce_pair() -> tuple[str, str]:
    """(verifier, S256 challenge), both base64url without padding."""
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def _locale(value: str | None) -> str:
    return "zh_CN" if (value or "").lower().startswith("zh") else "en_US"


def _utc_offset_seconds() -> int:
    offset = datetime.now().astimezone().utcoffset()
    return int(offset.total_seconds()) if offset else 0


def client_headers(locale: str | None = None) -> dict[str, str]:
    system = platform.system()
    return {
        "x-client-bundle-id": "",
        "x-client-platform": {"Darwin": "desktop-mac", "Windows": "desktop-win"}.get(system, "web"),
        "x-client-version": CLIENT_VERSION,
        "x-client-locale": _locale(locale),
        "x-client-timezone-offset": str(_utc_offset_seconds()),
    }


@dataclass
class LoginAttempt:
    state: str
    verifier: str
    redirect_uri: str
    authorize_id: str
    authorize_url: str
    expires_at: int
    locale: str
    status: str = "pending"  # pending | signed_in | failed | expired
    error: str | None = None
    authorized_url: str | None = None
    server: asyncio.Server | None = None


class DeepSeekAccountLogin:
    """One sign-in attempt at a time, plus sign-out."""

    def __init__(self, http_client: httpx.AsyncClient | None = None) -> None:
        self._attempt: LoginAttempt | None = None
        self._lock = asyncio.Lock()
        self._http_client = http_client  # tests inject a mock transport
        self._expiry_task: asyncio.Task | None = None

    # -- platform calls -------------------------------------------------------

    async def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        token: str | None = None,
        locale: str | None = None,
    ) -> dict[str, Any]:
        headers = client_headers(locale)
        if token:
            headers[AUTH_HEADER] = token
        client = self._http_client or httpx.AsyncClient(timeout=20.0, follow_redirects=False)
        try:
            response = await client.request(
                method, f"{PLATFORM_ORIGIN}{path}", json=body, headers=headers
            )
        except httpx.HTTPError as exc:
            raise DeepSeekAccountError(
                "Could not reach platform.deepseek.com. Check this server's internet connection."
            ) from exc
        finally:
            if self._http_client is None:
                await client.aclose()
        if response.status_code == 401:
            raise DeepSeekAccountError("DeepSeek no longer accepts this sign-in.")
        if response.status_code >= 400:
            raise DeepSeekAccountError(
                f"DeepSeek's sign-in service returned HTTP {response.status_code}."
            )
        if len(response.content) > _MAX_BODY_BYTES:
            raise DeepSeekAccountError("DeepSeek's sign-in service sent an unexpected answer.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise DeepSeekAccountError(
                "DeepSeek's sign-in service sent an unexpected answer."
            ) from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(payload, dict) or payload.get("code") != 0 or not isinstance(data, dict):
            if isinstance(payload, dict) and payload.get("code") == 40003:
                raise DeepSeekAccountError("DeepSeek no longer accepts this sign-in.")
            message = payload.get("msg") if isinstance(payload, dict) else None
            raise DeepSeekAccountError(
                f"DeepSeek refused the sign-in step{f': {message}' if message else '.'}"
            )
        if data.get("biz_code") != 0:
            message = data.get("biz_msg") or payload.get("msg")
            raise DeepSeekAccountError(
                f"DeepSeek refused the sign-in step{f': {message}' if message else '.'}"
            )
        biz = data.get("biz_data")
        return biz if isinstance(biz, dict) else {}

    # -- attempt lifecycle ----------------------------------------------------

    def status(self, account_label: str = "") -> dict[str, Any]:
        attempt = self._attempt
        if attempt is None:
            return {"status": "idle", "account_label": account_label}
        if attempt.status == "pending" and time.time() >= attempt.expires_at:
            attempt.status = "expired"
            attempt.error = "The sign-in link expired. Start again."
        return {
            "status": attempt.status,
            "authorize_url": attempt.authorize_url if attempt.status == "pending" else None,
            "redirect_uri": attempt.redirect_uri,
            "expires_at": attempt.expires_at,
            "error": attempt.error,
            "account_label": account_label,
        }

    async def start(self, locale: str | None = None) -> LoginAttempt:
        async with self._lock:
            await self._close_attempt(cancel_remote=True)
            server = await asyncio.start_server(self._handle_loopback, "127.0.0.1", 0)
            port = server.sockets[0].getsockname()[1]
            redirect_uri = f"http://127.0.0.1:{port}{CALLBACK_PATH}"
            verifier, challenge = pkce_pair()
            state = _b64url(secrets.token_bytes(32))
            try:
                biz = await self._request(
                    "POST",
                    "/auth-api/v0/dsh/auth_init",
                    body={
                        "code_challenge": challenge,
                        "code_challenge_method": "S256",
                        "state": state,
                        "redirect_uri": redirect_uri,
                        "locale": _locale(locale),
                        "login_source": "web",
                    },
                    locale=locale,
                )
            except BaseException:
                server.close()
                raise
            authorize_url = str(biz.get("authorize_url") or "")
            parts = urlsplit(authorize_url)
            if f"{parts.scheme}://{parts.netloc}" != PLATFORM_ORIGIN:
                server.close()
                raise DeepSeekAccountError("DeepSeek sent a sign-in link to an unexpected site.")
            try:
                ttl = int(biz.get("expires_in") or MAX_ATTEMPT_SECONDS)
            except (TypeError, ValueError):
                ttl = MAX_ATTEMPT_SECONDS
            ttl = max(30, min(ttl, MAX_ATTEMPT_SECONDS))
            self._attempt = LoginAttempt(
                state=state,
                verifier=verifier,
                redirect_uri=redirect_uri,
                authorize_id=str(biz.get("authorize_id") or ""),
                authorize_url=authorize_url,
                expires_at=int(time.time()) + ttl,
                locale=_locale(locale),
                server=server,
            )
            self._expiry_task = asyncio.create_task(self._expire_later(self._attempt, ttl))
            return self._attempt

    async def _expire_later(self, attempt: LoginAttempt, ttl: int) -> None:
        await asyncio.sleep(ttl)
        if self._attempt is attempt and attempt.status == "pending":
            attempt.status = "expired"
            attempt.error = "The sign-in link expired. Start again."
            await self._close_listener(attempt)

    async def _close_listener(self, attempt: LoginAttempt) -> None:
        if attempt.server is not None:
            attempt.server.close()
            attempt.server = None

    async def _close_attempt(self, *, cancel_remote: bool) -> None:
        attempt = self._attempt
        if attempt is None:
            return
        if self._expiry_task is not None and self._expiry_task is not asyncio.current_task():
            self._expiry_task.cancel()
        self._expiry_task = None
        await self._close_listener(attempt)
        if cancel_remote and attempt.status == "pending" and attempt.authorize_id:
            with contextlib.suppress(DeepSeekAccountError):
                await self._request(
                    "POST",
                    "/auth-api/v0/dsh/auth_cancel",
                    body={"authorize_id": attempt.authorize_id},
                    locale=attempt.locale,
                )
        self._attempt = None

    async def cancel(self) -> None:
        async with self._lock:
            await self._close_attempt(cancel_remote=True)

    # -- finishing the sign-in ------------------------------------------------

    async def complete(self, callback_url: str) -> str:
        """Finish from the address the browser ended on. Returns the account label."""
        code, state = _parse_callback(callback_url)
        return await self._exchange(code, state)

    async def _exchange(self, code: str, state: str) -> str:
        async with self._lock:
            attempt = self._attempt
            if attempt is None or attempt.status != "pending":
                raise DeepSeekAccountError("No sign-in is in progress. Start again.")
            if time.time() >= attempt.expires_at:
                attempt.status = "expired"
                attempt.error = "The sign-in link expired. Start again."
                raise DeepSeekAccountError(attempt.error)
            if not secrets.compare_digest(state, attempt.state):
                raise DeepSeekAccountError(
                    "That address belongs to a different sign-in attempt. Use the newest link."
                )
            raw = await AssistantSettingsRepository.get_raw()
            device_id = raw.get("deepseek_device_id") or str(uuid.uuid4())
            try:
                biz = await self._request(
                    "POST",
                    "/auth-api/v0/dsh/auth_exchange",
                    body={
                        "code": code,
                        "code_verifier": attempt.verifier,
                        "redirect_uri": attempt.redirect_uri,
                        "device_id": device_id,
                        "device_model": f"{platform.system().lower()}-{platform.machine()}",
                        "os_version": f"{platform.system().lower()} {platform.release()}",
                    },
                    locale=attempt.locale,
                )
            except DeepSeekAccountError as exc:
                attempt.status = "failed"
                attempt.error = str(exc)
                await self._close_listener(attempt)
                raise
            token = str(biz.get("token") or "")
            if not token or not token.isascii() or not token.isprintable():
                attempt.status = "failed"
                attempt.error = "DeepSeek did not return a usable sign-in token."
                await self._close_listener(attempt)
                raise DeepSeekAccountError(attempt.error)
            label = _account_label(biz.get("user"))
            await AssistantSettingsRepository.update(
                deepseek_account_token=token,
                deepseek_account_label=label,
                deepseek_device_id=device_id,
                deepseek_auth="account",
            )
            authorized = str(biz.get("authorized_url") or "")
            parts = urlsplit(authorized)
            if f"{parts.scheme}://{parts.netloc}" == PLATFORM_ORIGIN:
                sep = "&" if parts.query else "?"
                attempt.authorized_url = f"{authorized}{sep}login_source=web"
            attempt.status = "signed_in"
            attempt.error = None
            if self._expiry_task is not None:
                self._expiry_task.cancel()
                self._expiry_task = None
            logger.info("Assistant: signed in to DeepSeek account %s", label or "(unnamed)")
            return label

    async def sign_out(self) -> None:
        """Revoke the token on DeepSeek (best effort) and forget it here."""
        raw = await AssistantSettingsRepository.get_raw()
        token = raw.get("deepseek_account_token") or ""
        if token:
            try:
                await self._request("POST", "/auth-api/v0/users/logout", token=token)
            except DeepSeekAccountError as exc:
                logger.info("DeepSeek sign-out could not revoke the token remotely: %s", exc)
        await AssistantSettingsRepository.update(
            deepseek_account_token="", deepseek_account_label=""
        )
        async with self._lock:
            await self._close_attempt(cancel_remote=False)

    # -- loopback listener ----------------------------------------------------

    async def _handle_loopback(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=10)
            # Drain headers; nothing in them matters.
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=10)
                if line in (b"\r\n", b"\n", b""):
                    break
            parts = request_line.decode("latin-1").split()
            target = parts[1] if len(parts) >= 2 else "/"
            if parts[:1] != ["GET"] or urlsplit(target).path != CALLBACK_PATH:
                await _respond(writer, 404, _page("Not found", "Nothing here."))
                return
            try:
                await self.complete(f"http://127.0.0.1{target}")
            except DeepSeekAccountError as exc:
                await _respond(writer, 400, _page("DeepSeek sign-in failed", str(exc)))
                return
            attempt = self._attempt
            if attempt is not None and attempt.authorized_url:
                await _respond(writer, 302, b"", location=attempt.authorized_url)
            else:
                await _respond(
                    writer,
                    200,
                    _page("Signed in to DeepSeek", "You can close this tab and go back."),
                )
            if attempt is not None:
                await self._close_listener(attempt)
        except (TimeoutError, ConnectionError, UnicodeError) as exc:
            logger.debug("DeepSeek loopback callback ignored: %s", exc)
        finally:
            with contextlib.suppress(Exception):
                writer.close()


def _parse_callback(value: str) -> tuple[str, str]:
    text = value.strip()
    query = urlsplit(text).query if "://" in text or text.startswith("/") else text.lstrip("?")
    params = parse_qs(query)
    if params.get("error"):
        raise DeepSeekAccountError(f"DeepSeek reported: {params['error'][0]}")
    code = (params.get("code") or [""])[0]
    state = (params.get("state") or [""])[0]
    if not code or not state:
        raise DeepSeekAccountError(
            "Paste the whole address from the browser bar: it contains code=… and state=…"
        )
    return code, state


def _account_label(user: Any) -> str:
    if not isinstance(user, dict):
        return ""
    profile = user.get("id_profile")
    if not isinstance(profile, dict):
        profile = {}
    for value in (
        profile.get("name"),
        user.get("email"),
        user.get("mobile_number"),
        user.get("mobile"),
    ):
        if isinstance(value, str) and value.strip():
            return value.strip()[:100]
    return ""


def _page(title: str, message: str) -> bytes:
    return (
        f"<!doctype html><meta charset='utf-8'><title>{escape(title)}</title>"
        "<body style='font-family:sans-serif;max-width:32rem;margin:4rem auto'>"
        f"<h1>{escape(title)}</h1><p>{escape(message)}</p></body>"
    ).encode()


async def _respond(
    writer: asyncio.StreamWriter, status: int, body: bytes, *, location: str | None = None
) -> None:
    reason = {200: "OK", 302: "Found", 400: "Bad Request", 404: "Not Found"}[status]
    head = [
        f"HTTP/1.1 {status} {reason}",
        "Content-Type: text/html; charset=utf-8",
        f"Content-Length: {len(body)}",
        "Cache-Control: no-store",
        "Connection: close",
    ]
    if location:
        head.append(f"Location: {location}")
    writer.write(("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + body)
    await writer.drain()


deepseek_login = DeepSeekAccountLogin()

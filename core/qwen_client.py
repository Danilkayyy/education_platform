"""Server-side client for the OpenAI-compatible Qwen endpoint."""

import asyncio
import atexit
import logging
import os
import time
import threading
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from django.core.cache import cache

logger = logging.getLogger(__name__)

QWEN_API_BASE = os.environ.get(
    "QWEN_API_BASE", "https://lab.vr-pro.ru:8530/v1"
).strip().rstrip("/")
QWEN_MODEL = os.environ.get("QWEN_MODEL", "Qwen3.8-27B-Multimodal").strip()
QWEN_CA_BUNDLE = os.environ.get("QWEN_CA_BUNDLE", "").strip()


def _read_api_timeout() -> float:
    default = 40.0
    try:
        configured = float(os.environ.get("QWEN_API_TIMEOUT_SECONDS", default))
    except (TypeError, ValueError):
        logger.warning("Invalid Qwen API timeout; using %.0f seconds", default)
        return default
    return min(45.0, max(5.0, configured))


QWEN_API_TIMEOUT_SECONDS = _read_api_timeout()
QWEN_REQUESTS_PER_MINUTE = 5
QWEN_RATE_WINDOW_SECONDS = 60
_QWEN_RATE_KEY = "qwen-api:requests:v1"
_QWEN_RATE_LOCK_KEY = "qwen-api:requests-lock:v1"
_QWEN_CIRCUIT_KEY = "qwen-api:circuit-open:v1"
QWEN_CIRCUIT_COOLDOWN_SECONDS = 60
_http_client = None
_http_client_lock = threading.Lock()


def _validate_api_key(value: str) -> str:
    if not value:
        return ""
    if len(value) > 4096 or any(not 33 <= ord(char) <= 126 for char in value):
        logger.error("Qwen API key must be a single printable ASCII token")
        return ""
    return value


def _load_api_key() -> str:
    key_file = os.environ.get("QWEN_API_KEY_FILE", "").strip()
    if key_file:
        path = Path(key_file)
        try:
            metadata = path.stat()
            if os.name != "nt" and metadata.st_mode & 0o077:
                logger.error("Qwen API key file permissions expose it to group or other users")
                return ""
            if metadata.st_size > 4096:
                logger.error("Qwen API key file exceeds the supported size")
                return ""
            key = path.read_text(encoding="utf-8").strip()
        except OSError as exc:
            logger.warning("Qwen API key file unavailable (%s)", type(exc).__name__)
        else:
            return _validate_api_key(key)
    return _validate_api_key(os.environ.get("QWEN_API_KEY", "").strip())


QWEN_API_KEY = _load_api_key()


def _provider_circuit_is_open() -> bool:
    try:
        return cache.get(_QWEN_CIRCUIT_KEY) is not None
    except Exception as exc:
        logger.debug("Qwen circuit read failed (%s)", type(exc).__name__)
        return False


def _open_provider_circuit(reason: str) -> None:
    try:
        cache.set(
            _QWEN_CIRCUIT_KEY,
            reason[:64],
            timeout=QWEN_CIRCUIT_COOLDOWN_SECONDS,
        )
    except Exception as exc:
        logger.debug("Qwen circuit update failed (%s)", type(exc).__name__)


def _close_provider_circuit() -> None:
    try:
        cache.delete(_QWEN_CIRCUIT_KEY)
    except Exception as exc:
        logger.debug("Qwen circuit reset failed (%s)", type(exc).__name__)


def _reserve_request_slot(now: float | None = None) -> float:
    """Reserve one request from a Redis-backed rolling 60-second window."""
    current_time = time.time() if now is None else float(now)
    lock_factory = getattr(cache, "lock", None)
    if not callable(lock_factory):
        raise RuntimeError("Shared Redis cache is required for Qwen rate limiting")

    lock = lock_factory(_QWEN_RATE_LOCK_KEY, timeout=5, blocking_timeout=2)
    if not lock.acquire(blocking=True):
        raise RuntimeError("Could not acquire the Qwen rate-limit lock")

    try:
        stored = cache.get(_QWEN_RATE_KEY, [])
        timestamps = []
        if isinstance(stored, (list, tuple)):
            for value in stored:
                try:
                    timestamp = float(value)
                except (TypeError, ValueError):
                    continue
                if 0 <= current_time - timestamp < QWEN_RATE_WINDOW_SECONDS:
                    timestamps.append(timestamp)
        timestamps.sort()

        if len(timestamps) >= QWEN_REQUESTS_PER_MINUTE:
            wait_seconds = timestamps[0] + QWEN_RATE_WINDOW_SECONDS - current_time
            cache.set(_QWEN_RATE_KEY, timestamps, timeout=QWEN_RATE_WINDOW_SECONDS + 1)
            return max(0.01, wait_seconds)

        timestamps.append(current_time)
        cache.set(_QWEN_RATE_KEY, timestamps, timeout=QWEN_RATE_WINDOW_SECONDS + 1)
        return 0.0
    finally:
        lock.release()


async def _wait_for_request_slot() -> None:
    while True:
        wait_seconds = await asyncio.to_thread(_reserve_request_slot)
        if wait_seconds <= 0:
            return
        await asyncio.sleep(wait_seconds)


def _get_http_client() -> httpx.Client:
    """Reuse a process-local HTTP pool for provider keep-alive connections."""
    global _http_client
    if _http_client is None:
        with _http_client_lock:
            if _http_client is None:
                _http_client = httpx.Client(
                    verify=QWEN_CA_BUNDLE or True,
                    timeout=httpx.Timeout(QWEN_API_TIMEOUT_SECONDS, connect=5.0),
                    follow_redirects=False,
                    limits=httpx.Limits(
                        max_connections=10,
                        max_keepalive_connections=5,
                        keepalive_expiry=30.0,
                    ),
                )
                atexit.register(_http_client.close)
    return _http_client


def _post_completion(endpoint: str, prompt: str) -> httpx.Response:
    return _get_http_client().post(
        endpoint,
        headers={
            "Authorization": f"Bearer {QWEN_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": QWEN_MODEL,
            "temperature": 0.2,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": prompt}],
        },
    )


def _message_text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        text_parts = [
            part["text"].strip()
            for part in content
            if isinstance(part, dict)
            and isinstance(part.get("text"), str)
            and part["text"].strip()
        ]
        return "\n".join(text_parts)
    return ""


async def complete_chat(prompt: str) -> str:
    if not QWEN_API_KEY:
        logger.warning("Qwen API key is not configured")
        return ""
    if _provider_circuit_is_open():
        logger.info("Qwen API circuit is open; using the local answer fallback")
        return ""

    endpoint = f"{QWEN_API_BASE}/chat/completions"
    if urlsplit(QWEN_API_BASE).scheme != "https":
        logger.error("Qwen API base must use HTTPS")
        return ""

    try:
        await _wait_for_request_slot()
        response = await asyncio.to_thread(_post_completion, endpoint, prompt)

        if response.status_code != 200:
            if response.status_code == 429 or response.status_code >= 500:
                _open_provider_circuit(f"http_{response.status_code}")
            logger.warning("Qwen API returned HTTP %s", response.status_code)
            return ""

        _close_provider_circuit()
        payload = response.json()
        choices = payload.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        return _message_text(message.get("content"))
    except Exception as exc:
        _open_provider_circuit(type(exc).__name__)
        logger.warning("Qwen request failed (%s)", type(exc).__name__)
        return ""

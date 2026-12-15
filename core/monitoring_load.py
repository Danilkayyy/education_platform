"""Short-lived state helpers for the superuser-only load-test controls."""

from datetime import datetime, timezone
from contextlib import contextmanager
import re
import threading

from django.core.cache import cache


ACTIVE_RUN_KEY = 'monitoring:load-test:active:v1'
LAST_RUN_KEY = 'monitoring:load-test:last:v1'
_RUN_PREFIX = 'monitoring:load-test:run:v1:'
_INPUT_PREFIX = 'monitoring:load-test:input:v1:'
_STOP_PREFIX = 'monitoring:load-test:stop:v1:'
_CONTROL_LOCK_KEY = 'monitoring:load-test:control-lock:v1'
JOURNAL_KEY = 'monitoring:journal:events:v1'
JOURNAL_LIMIT = 200
JOURNAL_TTL_SECONDS = 7 * 24 * 60 * 60
_JOURNAL_LOCK_KEY = 'monitoring:journal:lock:v1'
_LOCAL_JOURNAL_LOCK = threading.Lock()

_SECRET_ASSIGNMENT = re.compile(
    r'(?i)\b(password|passwd|secret|token|api[_-]?key|authorization)\b'
    r'(\s*[:=]\s*)([^\s,;]+)'
)
_BEARER_VALUE = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*')
_URL_CREDENTIALS = re.compile(r'(?i)(://[^:/\s]+:)[^@/\s]+(@)')


def state_key(run_id):
    return f'{_RUN_PREFIX}{run_id}'


def input_key(run_id):
    return f'{_INPUT_PREFIX}{run_id}'


def stop_key(run_id):
    return f'{_STOP_PREFIX}{run_id}'


_STANDALONE_TOKEN = re.compile(r'\bsk-[A-Za-z0-9_-]{12,}\b')
_JWT = re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b')


def _redact(value):
    text = ' '.join(str(value).split())
    text = _BEARER_VALUE.sub('Bearer [скрыто]', text)
    text = _SECRET_ASSIGNMENT.sub(r'\1\2[скрыто]', text)
    text = _URL_CREDENTIALS.sub(r'\1[скрыто]\2', text)
    text = _STANDALONE_TOKEN.sub('[скрыто]', text)
    return _JWT.sub('[скрыто]', text)


@contextmanager
def _journal_lock():
    factory = getattr(cache, 'lock', None)
    if not callable(factory):
        with _LOCAL_JOURNAL_LOCK:
            yield
        return
    lock = factory(_JOURNAL_LOCK_KEY, timeout=5, blocking_timeout=2)
    if not lock.acquire(blocking=True):
        raise TimeoutError('Could not acquire journal lock')
    try:
        yield
    finally:
        lock.release()


def add_journal_event(level, source, message, run_id=None):
    entry = {
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'level': level if level in {'info', 'warning', 'error'} else 'info',
        'source': _redact(source)[:80],
        'message': _redact(message)[:500],
        'run_id': str(run_id)[-8:] if run_id else '',
    }
    try:
        with _journal_lock():
            entries = cache.get(JOURNAL_KEY, [])
            if not isinstance(entries, list):
                entries = []
            entries.insert(0, entry)
            cache.set(JOURNAL_KEY, entries[:JOURNAL_LIMIT], timeout=JOURNAL_TTL_SECONDS)
    except Exception:
        return False
    return True


def journal_events():
    try:
        entries = cache.get(JOURNAL_KEY, [])
    except Exception:
        return []
    if not isinstance(entries, list):
        return []
    return [
        dict(entry, source=_redact(entry.get('source', ''))[:80],
             message=_redact(entry.get('message', ''))[:500])
        for entry in entries[:JOURNAL_LIMIT] if isinstance(entry, dict)
    ]


def safe_exception_details(stage, exception):
    message = _redact(exception)
    details = f'{stage}: {type(exception).__name__}'
    if message:
        details += f' — {message}'
    return _redact(details)[:500]


@contextmanager
def _control_lock():
    lock_factory = getattr(cache, 'lock', None)
    if not callable(lock_factory):
        yield
        return
    lock = lock_factory(_CONTROL_LOCK_KEY, timeout=5, blocking_timeout=2)
    if not lock.acquire(blocking=True):
        raise TimeoutError('Could not acquire load-test control lock')
    try:
        yield
    finally:
        lock.release()


def claim_active_run(run_id):
    with _control_lock():
        if cache.get(ACTIVE_RUN_KEY):
            return False
        cache.set(ACTIVE_RUN_KEY, run_id, timeout=150)
        return True


def release_active_run(run_id):
    try:
        with _control_lock():
            if cache.get(ACTIVE_RUN_KEY) == run_id:
                cache.delete(ACTIVE_RUN_KEY)
    except Exception:
        # The short lock expiry releases the slot if Redis is unavailable.
        pass


def get_load_test_state():
    active_run_id = cache.get(ACTIVE_RUN_KEY)
    run_id = active_run_id or cache.get(LAST_RUN_KEY)
    if not run_id:
        return None

    state = cache.get(state_key(run_id))
    if not state:
        # The owner may still be publishing its state. Never release another
        # run's reservation from a read-only status request.
        return None

    if state.get('status') in {'queued', 'running', 'stopping'}:
        try:
            deadline = datetime.fromisoformat(state['started_at'])
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=timezone.utc)
            elapsed = (datetime.now(timezone.utc) - deadline).total_seconds()
        except (KeyError, TypeError, ValueError):
            elapsed = 0
        if elapsed > 90 and active_run_id != run_id:
            state.update({
                'status': 'interrupted',
                'active_users': 0,
                'updated_at': datetime.now(timezone.utc).isoformat(),
            })
            cache.set(state_key(run_id), state, timeout=600)
    return state

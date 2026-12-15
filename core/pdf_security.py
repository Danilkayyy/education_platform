"""Утилиты для защищённой раздачи страниц PDF."""

import hashlib
import io
import logging
import os
import tempfile
import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError
from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError


logger = logging.getLogger(__name__)

# PdfReader resolves objects lazily and shares mutable caches between pages.
_reader_lock = threading.RLock()


def get_textbook_pdf_path() -> str:
    return os.path.join(settings.MEDIA_ROOT, 'textbook', 'base.pdf')


@lru_cache(maxsize=1)
def _cached_pdf_reader(path: str, modified_ns: int, file_size: int, inode: int) -> PdfReader:
    """Reuse the parsed PDF index until the active textbook file changes."""
    return PdfReader(path)


def _get_pdf_reader(path: str) -> PdfReader:
    stat = os.stat(path)
    return _cached_pdf_reader(path, stat.st_mtime_ns, stat.st_size, stat.st_ino)


def get_pdf_page_count(pdf_path: Optional[str] = None) -> int:
    path = pdf_path or get_textbook_pdf_path()
    try:
        stat = os.stat(path)
    except OSError:
        return 0
    version = f'{stat.st_mtime_ns}:{stat.st_size}:{stat.st_ino}'
    cache_key = f'textbook:page-count:{hashlib.sha256(version.encode()).hexdigest()[:20]}'
    try:
        cached = cache.get(cache_key)
    except (RedisError, ConnectionInterrupted):
        cached = None
    if isinstance(cached, int) and cached > 0:
        return cached
    try:
        with _reader_lock:
            count = len(_get_pdf_reader(path).pages)
    except (OSError, PdfReadError, ValueError, EOFError) as exc:
        logger.warning('Cannot read textbook page count (%s)', type(exc).__name__)
        return 0
    if count > 0:
        try:
            cache.set(cache_key, count, timeout=3600)
        except (RedisError, ConnectionInterrupted):
            pass
    return count


def _write_page_pdf(page_number: int, pdf_path: str, output_file) -> None:
    """Записывает одну страницу PDF напрямую в файловый объект."""
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f'PDF not found: {pdf_path}')
    with _reader_lock:
        reader = _get_pdf_reader(pdf_path)
        total = len(reader.pages)
        page_number = int(page_number)
        if page_number < 1 or page_number > total:
            raise ValueError(f'Page {page_number} out of range (1-{total})')

        writer = PdfWriter()
        writer.add_page(reader.pages[page_number - 1])
        writer.write(output_file)


def extract_page_pdf(page_number: int, pdf_path: Optional[str] = None) -> bytes:
    """Извлекает одну страницу и возвращает одностраничный PDF."""
    path = pdf_path or get_textbook_pdf_path()
    buffer = io.BytesIO()
    _write_page_pdf(page_number, path, buffer)
    return buffer.getvalue()


class PageCacheBusyError(RuntimeError):
    """Raised when another request is still generating the same PDF page."""

def pdf_cache_version(path) -> str:
    """Identify the exact active PDF used to generate a cached page."""
    stat = os.stat(path)
    version_data = f'{stat.st_mtime_ns}:{stat.st_size}:{stat.st_ino}'.encode()
    return hashlib.sha256(version_data).hexdigest()[:20]


def get_cached_page_path(page_number: int, pdf_path: Optional[str] = None) -> tuple[Path, str]:
    """Generate a versioned private page file once; Nginx serves its bytes."""
    source = pdf_path or get_textbook_pdf_path()
    if not os.path.exists(source):
        raise FileNotFoundError(f'PDF not found: {source}')

    page_number = int(page_number)
    if page_number < 1:
        raise ValueError('Page number must be positive')
    version = pdf_cache_version(source)
    cache_dir = Path(settings.PRIVATE_CACHE_ROOT) / 'textbook-pages' / version
    cache_dir.mkdir(parents=True, exist_ok=True, mode=0o750)
    target = cache_dir / f'page-{int(page_number):05d}.pdf'
    if target.is_file() and target.stat().st_size:
        return target, version

    lock = None
    acquired = False
    # LocMemCache has no distributed lock. Atomic replacement still protects
    # readers during local development.
    lock_factory = getattr(cache, 'lock', None)
    if lock_factory is not None:
        try:
            lock = lock_factory(
                f'pdf-page:{version}:{int(page_number)}',
                timeout=300,
                blocking_timeout=1,
            )
            acquired = lock.acquire(blocking=True)
        except (RedisError, ConnectionInterrupted) as exc:
            logger.warning('PDF cache lock unavailable', exc_info=True)
            raise PageCacheBusyError("PDF cache lock unavailable") from exc

    if lock is not None and not acquired:
        if target.is_file() and target.stat().st_size:
            return target, version
        raise PageCacheBusyError("PDF page is still being generated")

    try:
        if target.is_file() and target.stat().st_size:
            return target, version

        descriptor, temporary_name = tempfile.mkstemp(prefix='.page-', suffix='.pdf', dir=cache_dir)
        try:
            with os.fdopen(descriptor, 'wb') as output_file:
                _write_page_pdf(page_number, source, output_file)
                output_file.flush()
                os.fsync(output_file.fileno())
            try:
                current_version = pdf_cache_version(source)
            except FileNotFoundError as exc:
                raise PageCacheBusyError('Active PDF changed during page generation') from exc
            if current_version != version:
                raise PageCacheBusyError('Active PDF changed during page generation')
            os.chmod(temporary_name, 0o640)
            os.replace(temporary_name, target)
        finally:
            if os.path.exists(temporary_name):
                os.remove(temporary_name)
        return target, version
    finally:
        if lock is not None and acquired:
            try:
                lock.release()
            except (RedisError, ConnectionInterrupted):
                # The lease may have expired or Redis may have disconnected.
                # A completed, atomically written page remains usable.
                logger.warning('PDF cache lock release failed', exc_info=True)


def check_request_origin(request) -> bool:
    """Разрешает запросы PDF только с текущего origin, если браузер это сообщает."""
    fetch_site = request.META.get('HTTP_SEC_FETCH_SITE', '').lower()
    if fetch_site and fetch_site != 'same-origin':
        return False

    expected_origin = f'{request.scheme}://{request.get_host()}'.lower().rstrip('/')
    origin = request.META.get('HTTP_ORIGIN', '').lower().rstrip('/')
    if origin:
        return origin == expected_origin

    referer = request.META.get('HTTP_REFERER', '').lower()
    if referer:
        return referer.startswith(expected_origin + '/')

    # Same-origin fetch metadata is present in modern browsers. Older clients
    # may omit both headers; the endpoint still independently requires login.
    return fetch_site == 'same-origin' or bool(
        getattr(request, 'user', None) and request.user.is_authenticated
    )

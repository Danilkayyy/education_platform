from contextlib import contextmanager
import logging

from django.db import connection

logger = logging.getLogger(__name__)
_INDEX_BUILD_LOCK = 0x52414742


class IndexBuildBusy(RuntimeError):
    pass


@contextmanager
def index_build_lock():
    # PostgreSQL session locks also cover builds started by another container.
    if connection.vendor != 'postgresql':
        yield
        return
    with connection.cursor() as cursor:
        cursor.execute('SELECT pg_try_advisory_lock(%s)', [_INDEX_BUILD_LOCK])
        acquired = cursor.fetchone()[0]
    if not acquired:
        raise IndexBuildBusy('Another textbook index build is already running.')
    try:
        yield
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT pg_advisory_unlock(%s)', [_INDEX_BUILD_LOCK])
        except Exception:
            logger.exception('Could not release textbook index build lock')
            connection.close()

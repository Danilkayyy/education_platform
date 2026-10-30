"""Atomic queue admission control shared by all Django processes."""

import logging
from functools import lru_cache

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

_RESERVATIONS_KEY = 'digital-textbook:ai:pending-jobs'
_RESERVE_SCRIPT = """
local job_id = ARGV[1]
if redis.call('SISMEMBER', KEYS[1], job_id) == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
    return 1
end
if redis.call('SCARD', KEYS[1]) >= tonumber(ARGV[2]) then
    return 0
end
redis.call('SADD', KEYS[1], job_id)
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
return 1
"""
_RELEASE_SCRIPT = """
redis.call('SREM', KEYS[1], ARGV[1])
if redis.call('SCARD', KEYS[1]) == 0 then
    redis.call('DEL', KEYS[1])
else
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]))
end
return 1
"""


@lru_cache(maxsize=1)
def _client():
    return redis.Redis.from_url(
        settings.CELERY_BROKER_URL,
        socket_connect_timeout=2,
        socket_timeout=2,
        max_connections=32,
    )


def reserve_ai_slot(job_id: str) -> bool:
    return bool(_client().eval(
        _RESERVE_SCRIPT,
        1,
        _RESERVATIONS_KEY,
        str(job_id),
        settings.AI_MAX_PENDING_JOBS,
        settings.AI_QUEUE_RESERVATION_TTL,
    ))


def release_ai_slot(job_id: str) -> None:
    try:
        _client().eval(
            _RELEASE_SCRIPT,
            1,
            _RESERVATIONS_KEY,
            str(job_id),
            settings.AI_QUEUE_RESERVATION_TTL,
        )
    except redis.RedisError:
        logger.exception('Could not release an AI queue slot')

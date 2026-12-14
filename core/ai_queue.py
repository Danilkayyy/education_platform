"""Atomic queue admission control shared by all Django processes."""

import logging
import time
from functools import lru_cache

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

# v2 uses per-job expiry scores; the previous key was a set with one shared TTL.
_RESERVATIONS_KEY = 'digital-textbook:ai:pending-jobs:v2'
_RESERVE_SCRIPT = """
local job_id = ARGV[1]
local capacity = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if redis.call('ZSCORE', KEYS[1], job_id) then
    redis.call('ZADD', KEYS[1], now + ttl, job_id)
    redis.call('EXPIRE', KEYS[1], ttl + 1)
    return 1
end
if redis.call('ZCARD', KEYS[1]) >= capacity then
    return 0
end
redis.call('ZADD', KEYS[1], now + ttl, job_id)
redis.call('EXPIRE', KEYS[1], ttl + 1)
return 1
"""
_RELEASE_SCRIPT = """
local now = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
redis.call('ZREM', KEYS[1], ARGV[1])
if redis.call('ZCARD', KEYS[1]) == 0 then
    redis.call('DEL', KEYS[1])
else
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[2]) + 1)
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
        time.time(),
    ))


def release_ai_slot(job_id: str) -> None:
    try:
        _client().eval(
            _RELEASE_SCRIPT,
            1,
            _RESERVATIONS_KEY,
            str(job_id),
            settings.AI_QUEUE_RESERVATION_TTL,
            time.time(),
        )
    except redis.RedisError:
        logger.exception('Could not release an AI queue slot')

"""Atomic queue admission control shared by all Django processes."""

import logging
import time
from functools import lru_cache

import redis
from django.conf import settings

logger = logging.getLogger(__name__)

# v2 uses per-job expiry scores; the previous key was a set with one shared TTL.
_RESERVATIONS_KEY = 'digital-textbook:ai:pending-jobs:v2'
_RESERVATION_USERS_KEY = 'digital-textbook:ai:pending-job-users:v1'
_USER_RESERVATIONS_PREFIX = 'digital-textbook:ai:user-pending:v1:'
_RESERVE_SCRIPT = """
local job_id = ARGV[1]
local user_id = ARGV[2]
local capacity = tonumber(ARGV[3])
local user_capacity = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
local now = tonumber(ARGV[6])
local user_key = ARGV[7] .. user_id
local expired_jobs = redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', now)
for _, expired_job in ipairs(expired_jobs) do
    local expired_user = redis.call('HGET', KEYS[2], expired_job)
    if expired_user then
        redis.call('ZREM', ARGV[7] .. expired_user, expired_job)
        redis.call('HDEL', KEYS[2], expired_job)
    end
end
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
if user_id ~= '' then redis.call('ZREMRANGEBYSCORE', user_key, '-inf', now) end
if redis.call('ZSCORE', KEYS[1], job_id) then
    redis.call('ZADD', KEYS[1], now + ttl, job_id)
    redis.call('EXPIRE', KEYS[1], ttl + 1)
    if user_id ~= '' then
        redis.call('ZADD', user_key, now + ttl, job_id)
        redis.call('HSET', KEYS[2], job_id, user_id)
        redis.call('EXPIRE', user_key, ttl + 1)
        redis.call('EXPIRE', KEYS[2], ttl + 1)
    end
    return 1
end
if redis.call('ZCARD', KEYS[1]) >= capacity then return 0 end
if user_id ~= '' and redis.call('ZCARD', user_key) >= user_capacity then return 0 end
redis.call('ZADD', KEYS[1], now + ttl, job_id)
redis.call('EXPIRE', KEYS[1], ttl + 1)
if user_id ~= '' then
    redis.call('ZADD', user_key, now + ttl, job_id)
    redis.call('HSET', KEYS[2], job_id, user_id)
    redis.call('EXPIRE', user_key, ttl + 1)
    redis.call('EXPIRE', KEYS[2], ttl + 1)
end
return 1
"""
_RELEASE_SCRIPT = """
local job_id = ARGV[1]
local ttl = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
redis.call('ZREM', KEYS[1], job_id)
local user_id = redis.call('HGET', KEYS[2], job_id)
if user_id then
    local user_key = ARGV[4] .. user_id
    redis.call('ZREMRANGEBYSCORE', user_key, '-inf', now)
    redis.call('ZREM', user_key, job_id)
    if redis.call('ZCARD', user_key) == 0 then redis.call('DEL', user_key)
    else redis.call('EXPIRE', user_key, ttl + 1) end
    redis.call('HDEL', KEYS[2], job_id)
end
if redis.call('ZCARD', KEYS[1]) == 0 then redis.call('DEL', KEYS[1])
else redis.call('EXPIRE', KEYS[1], ttl + 1) end
if redis.call('HLEN', KEYS[2]) == 0 then redis.call('DEL', KEYS[2])
else redis.call('EXPIRE', KEYS[2], ttl + 1) end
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


def reserve_ai_slot(job_id: str, user_id=None) -> bool:
    user_id = '' if user_id is None else str(user_id)
    user_capacity = getattr(settings, 'AI_MAX_PENDING_JOBS_PER_USER', settings.AI_MAX_PENDING_JOBS)
    return bool(_client().eval(
        _RESERVE_SCRIPT,
        2,
        _RESERVATIONS_KEY,
        _RESERVATION_USERS_KEY,
        str(job_id),
        user_id,
        settings.AI_MAX_PENDING_JOBS,
        user_capacity,
        settings.AI_QUEUE_RESERVATION_TTL,
        time.time(),
        _USER_RESERVATIONS_PREFIX,
    ))


def release_ai_slot(job_id: str) -> None:
    try:
        _client().eval(
            _RELEASE_SCRIPT,
            2,
            _RESERVATIONS_KEY,
            _RESERVATION_USERS_KEY,
            str(job_id),
            settings.AI_QUEUE_RESERVATION_TTL,
            time.time(),
            _USER_RESERVATIONS_PREFIX,
        )
    except redis.RedisError:
        logger.exception('Could not release an AI queue slot')

"""Run a bounded, read-only HTTP workload for the monitoring dashboard."""

import asyncio
import math
from importlib import import_module
import random
import time
from datetime import datetime, timezone

import httpx
from django.contrib.auth import get_user_model
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse

from .models import Equipment
from .monitoring_load import (
    add_journal_event,
    input_key,
    release_active_run,
    safe_exception_details,
    state_key,
    stop_key,
)
from .pdf_security import get_pdf_page_count


VIRTUAL_USERS = 1000
TEST_DURATION_SECONDS = 60
RAMP_SECONDS = 20
REQUEST_DELAY_MIN_SECONDS = 8
REQUEST_DELAY_MAX_SECONDS = 18
MAX_CONNECTIONS = 300
RANGE_BYTES = 64 * 1024


def _percentile_95(values):
    # Nearest-rank p95 over all completed requests.
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[math.ceil(0.95 * len(ordered)) - 1], 1)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _request_paths():
    pages = max(1, min(get_pdf_page_count() or 1, 5))
    paths = {
        'home': '/',
        'news': '/news/',
        'catalog': '/catalog/',
        'textbook': '/digital-textbook/?page={page}',
        'pdf': '/api/pdf/page/?page={page}',
        'ai_status': '/ai/status/',
    }
    equipment_ids = list(
        Equipment.objects.filter(is_active=True).values_list('id', flat=True)[:100]
    )
    equipment_paths = [reverse('equipment_detail', args=(equipment_id,)) for equipment_id in equipment_ids]
    model_paths = [
        f'{settings.MEDIA_URL}{model_path}'
        for model_path in Equipment.objects.filter(
            is_active=True,
            model_3d_file__isnull=False,
        ).exclude(model_3d_file='').values_list('model_3d_file', flat=True)[:20]
    ]
    return paths, equipment_paths, model_paths, pages


async def _run_users(run_id, run_data, state, session_keys, request_data):
    paths, equipment_paths, model_paths, page_count = request_data
    await asyncio.to_thread(
        add_journal_event, 'info', 'Нагрузочный тест',
        'Подготовка завершена, начинаются HTTP-запросы.', run_id,
    )
    stop_event = asyncio.Event()
    stats = {
        'requests_total': 0,
        'errors': 0,
        'active_users': 0,
        'started_users': 0,
        'latency_total_ms': 0.0,
        'latencies': [],
        'responses_per_second': 0,
    }
    started = time.monotonic()
    deadline = started + TEST_DURATION_SECONDS
    previous_count = 0
    cookie_name = settings.SESSION_COOKIE_NAME
    base_headers = {
        'Host': run_data['host'],
        'User-Agent': 'DigitalTextbook-MonitoringLoad/1.0',
    }
    limits = httpx.Limits(
        max_connections=MAX_CONNECTIONS,
        max_keepalive_connections=100,
        keepalive_expiry=10,
    )
    timeout = httpx.Timeout(connect=5, read=10, write=5, pool=10)

    def choose_request():
        choice = random.random()
        page = random.randint(1, page_count)
        if choice < 0.20:
            return paths['textbook'].format(page=page), None
        if choice < 0.70:
            return paths['pdf'].format(page=page), {'Range': f'bytes=0-{RANGE_BYTES - 1}'}
        if choice < 0.80:
            return paths['catalog'], None
        if choice < 0.88:
            return paths['news'], None
        if choice < 0.97 and equipment_paths:
            return random.choice(equipment_paths), None
        if choice < 0.99 and model_paths:
            return random.choice(model_paths), {'Range': f'bytes=0-{RANGE_BYTES - 1}'}
        return paths['ai_status'], None

    async def virtual_user(index, client):
        initial_delay = (index / max(1, VIRTUAL_USERS - 1)) * RAMP_SECONDS
        started_user = False
        try:
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=initial_delay)
                return
            except asyncio.TimeoutError:
                pass

            stats['started_users'] += 1
            stats['active_users'] += 1
            started_user = True
            while not stop_event.is_set() and time.monotonic() < deadline:
                path, request_headers = choose_request()
                headers = dict(request_headers or {})
                headers.update(base_headers)
                headers['Cookie'] = f'{cookie_name}={session_keys[index]}'
                request_started = time.monotonic()
                try:
                    async with client.stream(
                        'GET', path, headers=headers, follow_redirects=False
                    ) as response:
                        if request_headers and 'Range' in request_headers:
                            remaining = RANGE_BYTES
                            async for chunk in response.aiter_bytes():
                                remaining -= len(chunk)
                                if remaining <= 0:
                                    break
                        else:
                            await response.aread()
                        stats['requests_total'] += 1
                        if not 200 <= response.status_code < 300:
                            stats['errors'] += 1
                except (httpx.HTTPError, OSError):
                    stats['requests_total'] += 1
                    stats['errors'] += 1
                latency = (time.monotonic() - request_started) * 1000
                stats['latency_total_ms'] += latency
                stats['latencies'].append(latency)
                # The fixed duration and minimum think time bound the sample size.

                wait_seconds = random.uniform(
                    REQUEST_DELAY_MIN_SECONDS,
                    REQUEST_DELAY_MAX_SECONDS,
                )
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=wait_seconds)
                except asyncio.TimeoutError:
                    pass
        finally:
            if started_user:
                stats['active_users'] -= 1

    async with httpx.AsyncClient(
        base_url=run_data['base_url'],
        headers=base_headers,
        timeout=timeout,
        limits=limits,
        verify=True,
        trust_env=False,
    ) as client:
        users = [asyncio.create_task(virtual_user(index, client)) for index in range(VIRTUAL_USERS)]
        state.update({
            'status': 'running',
            'users': VIRTUAL_USERS,
            'duration_seconds': TEST_DURATION_SECONDS,
            'active_users': 0,
            'requests_total': 0,
            'requests_per_second': 0,
            'errors': 0,
            'started_at': _now(),
            'updated_at': _now(),
        })
        await asyncio.to_thread(cache.set, state_key(run_id), state.copy(), timeout=600)

        stopped_early = False
        while time.monotonic() < deadline:
            if await asyncio.to_thread(cache.get, stop_key(run_id)):
                state['status'] = 'stopping'
                stopped_early = True
                break
            current_count = stats['requests_total']
            stats['responses_per_second'] = current_count - previous_count
            previous_count = current_count
            state.update({
                'active_users': stats['active_users'],
                'requests_total': current_count,
                'requests_per_second': stats['responses_per_second'],
                'errors': stats['errors'],
                'p95_latency_ms': _percentile_95(stats['latencies']),
                'average_latency_ms': round(
                    stats['latency_total_ms'] / current_count, 1
                ) if current_count else 0,
                'updated_at': _now(),
            })
            await asyncio.to_thread(cache.set, state_key(run_id), state.copy(), timeout=600)
            await asyncio.sleep(1)

        stop_event.set()
        outcomes = await asyncio.gather(*users, return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise RuntimeError("A virtual user failed unexpectedly") from outcome

    state.update({
        'status': 'stopped' if stopped_early else 'complete',
        'active_users': 0,
        'requests_total': stats['requests_total'],
        'requests_per_second': 0,
        'errors': stats['errors'],
        'average_latency_ms': round(
            stats['latency_total_ms'] / stats['requests_total'], 1
        ) if stats['requests_total'] else 0,
        'p95_latency_ms': _percentile_95(stats['latencies']),
        'finished_at': _now(),
        'updated_at': _now(),
    })
    await asyncio.to_thread(cache.set, state_key(run_id), state.copy(), timeout=600)
    await asyncio.to_thread(
        add_journal_event, 'warning' if stopped_early else 'info',
        'Нагрузочный тест',
        f"Тест {'остановлен' if stopped_early else 'завершён'}: "
        f"запросов {stats['requests_total']}, ошибок {stats['errors']}.",
        run_id,
    )


def run_monitoring_load_test(run_id):
    run_data = cache.get(input_key(run_id))
    state = cache.get(state_key(run_id))
    if not run_data or not state:
        release_active_run(run_id)
        return
    if cache.get(stop_key(run_id)):
        state.update({
            'status': 'stopped',
            'active_users': 0,
            'finished_at': _now(),
            'updated_at': _now(),
        })
        cache.set(state_key(run_id), state, timeout=600)
        cache.delete(input_key(run_id))
        cache.delete(stop_key(run_id))
        release_active_run(run_id)
        return

    user = None
    session_keys = []
    session_store_class = None
    stage = 'инициализация хранилища сессий'
    try:
        session_store_class = import_module(settings.SESSION_ENGINE).SessionStore
        stage = 'создание временной учётной записи'
        username = f'dt_load_{run_id.replace("-", "")}'
        user = get_user_model().objects.create_user(username=username, password=None)
        auth_backend = (
            settings.AUTHENTICATION_BACKENDS[0]
            if settings.AUTHENTICATION_BACKENDS
            else 'django.contrib.auth.backends.ModelBackend'
        )
        session_data = {
            '_auth_user_id': str(user.pk),
            '_auth_user_backend': auth_backend,
            '_auth_user_hash': user.get_session_auth_hash(),
        }
        stage = 'создание тестовых сессий'
        for _ in range(VIRTUAL_USERS):
            session = session_store_class()
            session.update(session_data)
            session.set_expiry(300)
            session.create()
            session_keys.append(session.session_key)

        add_journal_event(
            'info', 'Нагрузочный тест',
            'Подготовлены временная учётная запись и 1000 сессий.', run_id,
        )
        stage = 'подготовка страниц, оборудования и 3D-моделей'
        request_data = _request_paths()
        stage = 'выполнение HTTP-запросов'
        asyncio.run(_run_users(run_id, run_data, state, session_keys, request_data))
    except Exception as exc:
        detail = safe_exception_details(stage, exc)
        add_journal_event('error', 'Нагрузочный тест', detail, run_id)
        state.update({
            'status': 'failed',
            'active_users': 0,
            'error': 'Во время теста произошла ошибка. Подробности доступны во вкладке «Журнал».',
            'updated_at': _now(),
        })
        cache.set(state_key(run_id), state, timeout=600)
        raise
    finally:
        if session_store_class is not None:
            for session_key in session_keys:
                try:
                    session_store_class(session_key=session_key).delete(session_key)
                except Exception as exc:
                    add_journal_event(
                        'warning', 'Нагрузочный тест',
                        safe_exception_details('удаление временной сессии', exc), run_id,
                    )
        if user is not None:
            try:
                get_user_model().objects.filter(pk=user.pk).delete()
            except Exception as exc:
                add_journal_event(
                    'warning', 'Нагрузочный тест',
                    safe_exception_details('удаление временной учётной записи', exc), run_id,
                )
        try:
            cache.delete(input_key(run_id))
            cache.delete(stop_key(run_id))
        finally:
            release_active_run(run_id)

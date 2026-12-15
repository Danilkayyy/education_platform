"""Superuser-only dashboard backed by the local Prometheus API."""

import json
import math
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen
from uuid import uuid4

from django.contrib import admin
from django.core.exceptions import DisallowedHost, PermissionDenied
from django.core.cache import cache
from django.db import DatabaseError
from django.db.models import Count
from redis.exceptions import RedisError
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.template.response import TemplateResponse
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.views.decorators.cache import never_cache

from .models import AIJob
from .monitoring_load import (
    LAST_RUN_KEY,
    claim_active_run,
    get_load_test_state,
    input_key as load_input_key,
    state_key as load_state_key,
    stop_key as load_stop_key,
    release_active_run,
    add_journal_event,
    journal_events,
)


PROMETHEUS_URL = os.environ.get(
    'PROMETHEUS_URL', 'http://127.0.0.1:9090'
).rstrip('/')
PROMETHEUS_TIMEOUT_SECONDS = 2
LIVE_METRICS_CACHE_KEY = 'monitoring:live-metrics:v1'
BACKUP_STATUS_FILE = Path(os.environ.get(
    'DIGITAL_TEXTBOOK_BACKUP_STATUS_FILE',
    '/var/lib/digital-textbook/backup-status.json',
))

RANGE_QUERIES = {
    'cpu': '100 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100',
    'memory': '100 * (1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)',
}
INSTANT_QUERIES = {
    'cpu_current': RANGE_QUERIES['cpu'],
    'memory_current': RANGE_QUERIES['memory'],
    'disk': (
        '100 * (1 - node_filesystem_avail_bytes{mountpoint="/",fstype!~"tmpfs|overlay"}'
        ' / node_filesystem_size_bytes{mountpoint="/",fstype!~"tmpfs|overlay"})'
    ),
    'postgres_connections': 'sum(pg_stat_database_numbackends)',
    'redis_memory': 'redis_memory_used_bytes',
    'redis_clients': 'redis_connected_clients',
    'load_1m': 'node_load1',
    'targets': 'up{job=~"node|postgres|redis"}',
}


def _prometheus_data(url):
    with urlopen(url, timeout=PROMETHEUS_TIMEOUT_SECONDS) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or payload.get('status') != 'success':
        raise ValueError('Prometheus query failed')
    data = payload.get('data')
    if not isinstance(data, dict):
        raise ValueError('Invalid Prometheus response')
    return data


def _prometheus_request(endpoint, params):
    url = f'{PROMETHEUS_URL}{endpoint}?{urlencode(params)}'
    result = _prometheus_data(url).get('result', [])
    if not isinstance(result, list) or not all(isinstance(item, dict) for item in result):
        raise ValueError('Invalid Prometheus result')
    return result


def _range_query(name, expression, end_timestamp):
    result = _prometheus_request('/api/v1/query_range', {
        'query': expression,
        'start': end_timestamp - 3600,
        'end': end_timestamp,
        'step': 15,
    })
    series = result[0].get('values', []) if result else []
    points = []
    for point in series if isinstance(series, list) else []:
        try:
            timestamp, raw_value = point
            value = float(raw_value)
            timestamp = float(timestamp)
            if not math.isfinite(value) or not math.isfinite(timestamp):
                continue
            points.append({'time': int(timestamp * 1000), 'value': round(value, 2)})
        except (TypeError, ValueError, OverflowError):
            continue
    return name, points


def _instant_query(name, expression):
    result = _prometheus_request('/api/v1/query', {'query': expression})
    if name == 'targets':
        targets = {}
        for item in result:
            labels = item.get('metric')
            value = item.get('value')
            if isinstance(labels, dict) and isinstance(value, list) and len(value) > 1:
                job = labels.get('job', 'unknown')
                if isinstance(job, str):
                    targets[job] = value[1] == '1'
        return name, targets
    if not result:
        return name, None
    try:
        value = float(result[0].get('value', [None, None])[1])
    except (TypeError, ValueError, IndexError, KeyError):
        return name, None
    # Prometheus may return NaN or infinity. JSON consumers cannot parse them.
    return name, value if math.isfinite(value) else None


def _alert_text(value, default='', limit=1000):
    return value[:limit] if isinstance(value, str) else default


def _prometheus_alerts():
    data = _prometheus_data(f'{PROMETHEUS_URL}/api/v1/alerts')
    raw_alerts = data.get('alerts', [])
    if not isinstance(raw_alerts, list) or not all(isinstance(item, dict) for item in raw_alerts):
        raise ValueError('Invalid Prometheus alerts')

    alerts = []
    for alert in raw_alerts:
        labels = alert.get('labels') if isinstance(alert.get('labels'), dict) else {}
        annotations = alert.get('annotations') if isinstance(alert.get('annotations'), dict) else {}
        alerts.append({
            'name': _alert_text(labels.get('alertname'), 'Alert', 200),
            'severity': _alert_text(labels.get('severity'), 'warning', 40),
            'state': _alert_text(alert.get('state'), 'pending', 40),
            'summary': _alert_text(annotations.get('summary')),
            'description': _alert_text(annotations.get('description')),
        })
    severity_order = {'critical': 0, 'warning': 1, 'info': 2}
    alerts.sort(key=lambda item: (severity_order.get(item['severity'], 3), item['name']))
    return 'alerts', alerts


def _backup_status():
    try:
        payload = json.loads(BACKUP_STATUS_FILE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {
            'backup_healthy': False,
            'backup_status_text': 'Ежедневная копия ещё не создана',
            'backup_last_success': None,
        }

    if not isinstance(payload, dict):
        return {
            'backup_healthy': False,
            'backup_status_text': 'Некорректный файл состояния резервного копирования',
            'backup_last_success': None,
        }

    raw_last_success = payload.get('last_success')
    last_success = None
    if raw_last_success:
        try:
            last_success = datetime.fromisoformat(raw_last_success.replace('Z', '+00:00'))
            if last_success.tzinfo is None:
                last_success = last_success.replace(tzinfo=timezone.utc)
        except (AttributeError, TypeError, ValueError):
            last_success = None

    age = datetime.now(timezone.utc) - last_success if last_success else None
    recent_success = bool(age is not None and timedelta(0) <= age <= timedelta(hours=26))
    state = payload.get('state')
    healthy = recent_success and state in {'ok', 'running'}
    if state == 'failed':
        status_text = 'Последний запуск резервного копирования завершился ошибкой'
    elif not last_success:
        status_text = 'Ежедневная копия ещё не создана'
    elif age is not None and age < timedelta(0):
        status_text = 'Время последней копии находится в будущем. Проверьте часы сервера.'
    elif not recent_success:
        status_text = 'Последняя резервная копия старше 26 часов'
    elif state == 'running':
        status_text = 'Создаётся новая копия; предыдущая ещё актуальна'
    else:
        status_text = 'Последняя копия создана менее 26 часов назад'

    return {
        'backup_healthy': healthy,
        'backup_status_text': status_text,
        'backup_last_success': raw_last_success,
    }


def _format_bytes(value):
    if value is None:
        return None
    units = ('Б', 'КиБ', 'МиБ', 'ГиБ', 'ТиБ')
    amount = value
    for unit in units:
        if amount < 1024 or unit == units[-1]:
            return f'{amount:.1f} {unit}'
        amount /= 1024
    return f'{amount:.1f} ТиБ'


def _load_live_metrics():
    metrics = {}
    monitoring_error = False
    with ThreadPoolExecutor(max_workers=len(INSTANT_QUERIES)) as pool:
        futures = {
            pool.submit(_instant_query, key, query): key
            for key, query in INSTANT_QUERIES.items()
        }
        for future, key in futures.items():
            try:
                result_key, value = future.result(timeout=PROMETHEUS_TIMEOUT_SECONDS + 1)
                metrics[result_key] = value
            except (URLError, TimeoutError, ValueError, OSError):
                monitoring_error = True

    try:
        metrics['alerts'] = cache.get_or_set(
            'monitoring:alerts:v1', lambda: _prometheus_alerts()[1], timeout=1
        )
        metrics['alerts_available'] = True
    except (URLError, TimeoutError, ValueError, OSError, RedisError):
        metrics['alerts'] = []
        metrics['alerts_available'] = False
        monitoring_error = True

    try:
        job_counts = dict(
            AIJob.objects.values('status').annotate(total=Count('id')).values_list('status', 'total')
        )
    except DatabaseError:
        job_counts = None
        monitoring_error = True

    try:
        load_test = get_load_test_state()
    except RedisError:
        load_test = None
        monitoring_error = True
    metrics.update({
        'cpu_current': metrics.get('cpu_current'),
        'memory_current': metrics.get('memory_current'),
        'disk': metrics.get('disk'),
        'postgres_connections': metrics.get('postgres_connections'),
        'redis_memory_display': _format_bytes(metrics.get('redis_memory')),
        'redis_clients': metrics.get('redis_clients'),
        'load_1m': metrics.get('load_1m'),
        'targets': metrics.get('targets') or {},
        'queued_ai_jobs': job_counts.get(AIJob.Status.QUEUED, 0) if job_counts is not None else None,
        'running_ai_jobs': job_counts.get(AIJob.Status.RUNNING, 0) if job_counts is not None else None,
        **_backup_status(),
        'monitoring_error': monitoring_error,
        'updated_at': datetime.now(timezone.utc).isoformat(),
        'load_test': load_test,
    })
    return metrics


def _live_metrics():
    try:
        cached = cache.get(LIVE_METRICS_CACHE_KEY)
        if cached is not None:
            return cached
        lock_factory = getattr(cache, 'lock', None)
        lock = lock_factory('monitoring:live-metrics:lock', timeout=20) if lock_factory else None
        acquired = lock.acquire(blocking=False) if lock else True
    except Exception:
        # Monitoring remains available if the cache service is down.
        lock, acquired = None, True

    if not acquired:
        try:
            stale = cache.get(LIVE_METRICS_CACHE_KEY + ':stale')
        except Exception:
            stale = None
        return dict(stale, metrics_stale=True) if isinstance(stale, dict) else {'monitoring_error': True}

    try:
        metrics = _load_live_metrics()
        try:
            cache.set(LIVE_METRICS_CACHE_KEY + ':stale', metrics, timeout=30)
            cache.set(LIVE_METRICS_CACHE_KEY, metrics, timeout=1)
        except Exception:
            pass
        return metrics
    finally:
        if lock:
            try:
                lock.release()
            except Exception:
                pass


def _require_superuser(request):
    if not request.user.is_superuser:
        raise PermissionDenied


@never_cache
@require_GET
def monitoring_metrics(request):
    _require_superuser(request)
    return JsonResponse(_live_metrics())


def _monitoring_load_target(request):
    """Use Django's validated Host for a certificate-verified HTTPS request."""
    if not request.is_secure():
        raise ValueError("The monitoring load test requires HTTPS.")
    host = request.get_host()
    return host, f"https://{host}"


@require_POST
def start_monitoring_load_test(request):
    _require_superuser(request)
    if not request.is_secure():
        return JsonResponse({'error': 'Запускайте тест через защищённое HTTPS-соединение.'}, status=400)
    try:
        load_host, load_base_url = _monitoring_load_target(request)
    except DisallowedHost:
        return JsonResponse({'error': 'Недопустимый адрес сайта.'}, status=400)

    run_id = str(uuid4())
    try:
        claimed = claim_active_run(run_id)
    except Exception:
        return JsonResponse({'error': 'Не удалось подключиться к хранилищу мониторинга.'}, status=503)
    if not claimed:
        try:
            state = get_load_test_state()
        except RedisError:
            return JsonResponse({'error': 'Хранилище мониторинга недоступно.'}, status=503)
        return JsonResponse({
            'error': 'Нагрузочный тест уже запущен.',
            'load_test': state,
        }, status=409)

    run_input = {
        'host': load_host,
        'base_url': load_base_url,
    }
    initial_state = {
        'run_id': run_id,
        'status': 'queued',
        'users': 1000,
        'duration_seconds': 60,
        'active_users': 0,
        'requests_total': 0,
        'requests_per_second': 0,
        'errors': 0,
        'started_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    try:
        cache.set(load_input_key(run_id), run_input, timeout=180)
        cache.set(load_state_key(run_id), initial_state, timeout=600)
        cache.set(LAST_RUN_KEY, run_id, timeout=600)
    except RedisError:
        release_active_run(run_id)
        return JsonResponse({'error': 'Не удалось сохранить параметры теста.'}, status=503)
    add_journal_event(
        'info', 'Нагрузочный тест',
        'Запуск принят: до 1000 виртуальных читателей на 60 секунд.', run_id,
    )

    command = [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / 'manage.py'),
        'run_monitoring_load_test',
        '--run-id',
        run_id,
    ]
    try:
        subprocess.Popen(
            command,
            cwd=str(Path(__file__).resolve().parents[1]),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except OSError:
        release_active_run(run_id)
        cache.delete(load_input_key(run_id))
        failure = {
            **initial_state,
            'status': 'failed',
            'error': 'Не удалось запустить процесс нагрузочного теста.',
        }
        cache.set(load_state_key(run_id), failure, timeout=600)
        add_journal_event(
            'error', 'Нагрузочный тест',
            'Не удалось запустить фоновый процесс теста (ошибка запуска процесса).',
            run_id,
        )
        return JsonResponse({'error': 'Не удалось запустить нагрузочный тест.'}, status=503)

    return JsonResponse({'load_test': initial_state}, status=202)


@require_POST
def stop_monitoring_load_test(request):
    _require_superuser(request)
    state = get_load_test_state()
    if not state or state.get('status') not in {'queued', 'running', 'stopping'}:
        return JsonResponse({'load_test': state})

    run_id = state.get('run_id')
    if run_id:
        cache.set(load_stop_key(run_id), True, timeout=150)
        state['status'] = 'stopping'
        state['updated_at'] = datetime.now(timezone.utc).isoformat()
        cache.set(load_state_key(run_id), state, timeout=600)
        add_journal_event('warning', 'Нагрузочный тест', 'Запрошена остановка теста.', run_id)
    return JsonResponse({'load_test': state})


@never_cache
@require_GET
def monitoring_csrf_token(request):
    _require_superuser(request)
    response = JsonResponse({'csrfToken': get_token(request)})
    response['Cache-Control'] = 'no-store, private'
    return response


@never_cache
@require_GET
def monitoring_journal(request):
    _require_superuser(request)
    entries = journal_events()
    state = get_load_test_state()
    if state and state.get('status') == 'failed' and state.get('run_id'):
        run_suffix = str(state['run_id'])[-8:]
        if not any(entry.get('run_id') == run_suffix for entry in entries):
            if state.get('requests_total', 0) == 0:
                message = (
                    'Предыдущий тест завершился до первого HTTP-запроса. '
                    'Старый процесс не сохранил причину ошибки.'
                )
            else:
                message = (
                    'Предыдущий тест завершился с ошибкой. '
                    'Старый процесс не сохранил подробности.'
                )
            entries.insert(0, {
                'timestamp': state.get('updated_at') or state.get('started_at'),
                'level': 'error',
                'source': 'Нагрузочный тест',
                'message': message,
                'run_id': run_suffix,
            })
    response = JsonResponse({'entries': entries[:200]})
    response['Cache-Control'] = 'no-store, private'
    return response


@never_cache
@require_GET
def monitoring_dashboard(request):
    _require_superuser(request)
    get_token(request)
    now = int(time.time())
    metrics = {}
    with ThreadPoolExecutor(max_workers=len(RANGE_QUERIES)) as pool:
        futures = [
            pool.submit(_range_query, key, query, now)
            for key, query in RANGE_QUERIES.items()
        ]
        for future in futures:
            try:
                key, value = future.result(timeout=PROMETHEUS_TIMEOUT_SECONDS + 1)
                metrics[key] = value
            except (URLError, TimeoutError, ValueError, OSError):
                metrics['monitoring_error'] = True

    live = _live_metrics()
    context = {
        **admin.site.each_context(request),
        **live,
        'monitoring_error': bool(live.get('monitoring_error') or metrics.get('monitoring_error')),
        'chart_data': {
            'cpu': metrics.get('cpu', []),
            'memory': metrics.get('memory', []),
        },
        'monitoring_data_url': reverse('admin_monitoring_data'),
        'csrf_token_url': reverse('admin_monitoring_csrf_token'),
        'journal_url': reverse('admin_monitoring_journal'),
        'load_test_start_url': reverse('admin_monitoring_load_start'),
        'load_test_stop_url': reverse('admin_monitoring_load_stop'),
    }
    return TemplateResponse(request, 'admin/monitoring_dashboard.html', context)

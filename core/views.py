from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.core.exceptions import RequestDataTooBig
from django.db import DatabaseError, connection, models, transaction
from django.conf import settings
from django.http import JsonResponse, HttpResponse, HttpResponseForbidden, FileResponse, Http404
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST, require_safe
from django.utils import timezone
from django.core.cache import cache
from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError
from pypdf.errors import PdfReadError
from .models import AIJob, News, Equipment, Textbook
from .pdf_security import (
    PageCacheBusyError,
    check_request_origin,
    extract_page_pdf,
    get_cached_page_path,
    get_pdf_page_count,
    get_textbook_pdf_path,
    pdf_cache_version,
)
import json
import hashlib
import hmac
import logging
import re
import os
import asyncio
import uuid
from functools import wraps
from django.views.decorators.cache import never_cache
from urllib.parse import quote

from .ai_queue import release_ai_slot, reserve_ai_slot
from .rag_navigation import requested_page_number
from .tasks import run_ai_job

logger = logging.getLogger(__name__)


def api_login_required(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({'error': 'Войдите в систему заново.'}, status=401)
        return view(request, *args, **kwargs)

    return never_cache(wrapped)


def _admit_ai_job(user_id, question, request_key, fingerprint):
    """Publish a job ID only after its queue reservation has succeeded."""
    reserved = False
    job = None
    try:
        with transaction.atomic():
            if request_key is None:
                job = AIJob.objects.create(user_id=user_id, question=question)
                created = True
            else:
                job, created = AIJob.objects.get_or_create(
                    user_id=user_id,
                    request_key=request_key,
                    defaults={'question': question, 'request_fingerprint': fingerprint},
                )
            if not created:
                return job, False
            if not reserve_ai_slot(str(job.pk), user_id=user_id):
                # Concurrent retries must never observe a rejected job.
                transaction.set_rollback(True)
                return None, False
            reserved = True
        return job, True
    except Exception:
        if reserved and job is not None:
            release_ai_slot(str(job.pk))
        raise


def _existing_ai_job_response(job, fingerprint):
    if job.request_fingerprint != fingerprint:
        return JsonResponse(
            {'error': 'Idempotency key was already used for another question'}, status=409,
        )
    return JsonResponse({'job_id': str(job.pk), 'status': job.status}, status=202)


def _validated_choice_values(values, choices):
    """Keep multi-select filters within the finite set of supported values."""
    allowed = {value for value, _label in choices}
    selected = []
    seen = set()
    for value in values:
        if value in allowed and value not in seen:
            selected.append(value)
            seen.add(value)
    return selected


def _catalog_multi_filter(queryset, values, field, legacy_field, choices):
    """Match complete values in comma-separated fields, with legacy fallback."""
    selected = _validated_choice_values(values, choices)
    if not selected:
        return queryset.none()
    pattern = r"(^|,)\s*(" + "|".join(re.escape(value) for value in selected) + r")\s*(,|$)"
    condition = models.Q(**{f"{field}__regex": pattern})
    if legacy_field:
        condition |= models.Q(**{field: "", f"{legacy_field}__in": selected})
    return queryset.filter(condition)


def _login_failure_key(kind, value):
    digest = hmac.new(
        settings.SECRET_KEY.encode('utf-8'),
        f'{kind}:{value}'.encode('utf-8'),
        hashlib.sha256,
    ).hexdigest()
    return f'auth:login-fail:{kind}:{digest}'


def _increment_login_failure(key, timeout):
    try:
        if cache.add(key, 1, timeout=timeout):
            return 1
        return cache.incr(key)
    except ValueError:
        cache.set(key, 1, timeout=timeout)
        return 1
    except Exception as exc:
        logger.warning('Login rate limiter unavailable (%s)', type(exc).__name__)
        return None


class RateLimitedLoginView(LoginView):
    """Limit failed logins by account and IP without throttling shared-NAT users."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['remember_me_checked'] = self.request.POST.get('remember_me') == '1'
        return context

    def _login_identity(self):
        username = (self.request.POST.get('username') or '').strip().casefold()[:254]
        ip_address = (
            self.request.META.get('HTTP_X_REAL_IP')
            or self.request.META.get('REMOTE_ADDR', '')
        )[:128]
        account_key = _login_failure_key('account', username) if username else None
        ip_key = _login_failure_key('ip', ip_address) if ip_address else None
        return username, account_key, ip_key

    def dispatch(self, request, *args, **kwargs):
        if request.method == 'POST':
            username = (request.POST.get('username') or '').strip().casefold()[:254]
            ip_address = (
                request.META.get('HTTP_X_REAL_IP')
                or request.META.get('REMOTE_ADDR', '')
            )[:128]
            try:
                account_blocked = bool(username) and (
                    cache.get(_login_failure_key('account', username), 0)
                    >= settings.AUTH_LOGIN_ACCOUNT_FAILURE_LIMIT
                )
                ip_blocked = bool(ip_address) and (
                    cache.get(_login_failure_key('ip', ip_address), 0)
                    >= settings.AUTH_LOGIN_IP_FAILURE_LIMIT
                )
            except Exception as exc:
                logger.warning('Login rate limiter unavailable (%s)', type(exc).__name__)
                account_blocked = ip_blocked = False

            if account_blocked or ip_blocked:
                form = self.get_form()
                form.add_error(None, 'Слишком много неудачных попыток. Повторите вход позже.')
                response = self.render_to_response(self.get_context_data(form=form))
                response.status_code = 429
                return response
        return super().dispatch(request, *args, **kwargs)

    def form_invalid(self, form):
        _, account_key, ip_key = self._login_identity()
        if account_key:
            _increment_login_failure(
                account_key,
                settings.AUTH_LOGIN_FAILURE_WINDOW,
            )
        if ip_key:
            _increment_login_failure(
                ip_key,
                settings.AUTH_LOGIN_IP_FAILURE_WINDOW,
            )
        return super().form_invalid(form)

    def form_valid(self, form):
        _, account_key, _ = self._login_identity()
        if account_key:
            try:
                cache.delete(account_key)
            except Exception as exc:
                logger.warning('Could not clear login failure counter (%s)', type(exc).__name__)
        response = super().form_valid(form)
        if self.request.POST.get('remember_me') == '1':
            # Keep this browser signed in for 30 days. The password itself is
            # never stored; only Django's per-browser session cookie persists.
            self.request.session.set_expiry(60 * 60 * 24 * 30)
        else:
            # Without the checkbox, end the login session when the browser closes.
            self.request.session.set_expiry(0)
        return response


@never_cache
@require_GET
def readiness(request):
    """Check the dependencies required to serve authenticated web requests."""
    try:
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        cache.get('health:readiness:v1')
    except (DatabaseError, RedisError, ConnectionInterrupted):
        return JsonResponse({'status': 'unavailable'}, status=503)
    return JsonResponse({'status': 'ok'})


# ========== АВТОРИЗАЦИЯ ==========
def register(request):
    if request.method == 'POST':
        ip_address = (
            request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR', '')
        )[:128]
        key = _login_failure_key('registration-ip', ip_address)
        try:
            if cache.add(key, 1, timeout=settings.AUTH_REGISTRATION_WINDOW):
                attempts = 1
            else:
                attempts = cache.incr(key)
        except Exception as exc:
            logger.warning('Registration limiter unavailable (%s)', type(exc).__name__)
            return HttpResponse('Регистрация временно недоступна.', status=503)
        if attempts > settings.AUTH_REGISTRATION_MAX_ATTEMPTS:
            return HttpResponse('Слишком много попыток регистрации. Повторите позже.', status=429)
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('home')
    else:
        form = UserCreationForm()
    return render(request, 'core/register.html', {'form': form})


# ========== ГЛАВНАЯ ==========
@login_required
def home(request):
    featured_equipment = Equipment.objects.filter(is_active=True).only(
        'id', 'name', 'short_description', 'description', 'image', 'industry'
    ).order_by('name')[:3]
    return render(request, 'core/index.html', {
        'featured_equipment': featured_equipment,
    })


# ========== НОВОСТИ ==========
def news_list(request):
    news = News.objects.filter(is_published=True).order_by('-created_at', '-pk')
    paginator = Paginator(news, 6)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    return render(request, 'core/news_list.html', {'page_obj': page_obj})


def news_detail(request, news_id):
    news = get_object_or_404(News, id=news_id, is_published=True)
    return render(request, 'core/news_detail.html', {'news': news})



@never_cache
@require_safe
def news_attachment(request, news_id):
    """Serve published attachments and permit authorized staff to preview drafts."""
    news = get_object_or_404(News, pk=news_id)
    if not news.is_published and not (
        request.user.has_perm('core.view_news') or request.user.has_perm('core.change_news')
    ):
        raise Http404
    if not news.attachment:
        raise Http404
    try:
        stream = news.attachment.open('rb')
    except (OSError, ValueError):
        raise Http404
    response = FileResponse(stream, as_attachment=True, filename=os.path.basename(news.attachment.name),
                            content_type='application/octet-stream')
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Security-Policy'] = 'sandbox'
    return response


# ========== КАТАЛОГ ОБОРУДОВАНИЯ ==========
def _catalog_query_params(params):
    """Keep only bounded parameters understood by the catalog."""
    from django.http import QueryDict

    allowed = (
        'q', 'feature', 'sort', 'process_level1', 'functional_type', 'industry',
        'stage', 'phase', 'dispersion', 'operation_mode', 'material',
        'sanitary_class', 'status', 'has_stirrer', 'has_jacket', 'has_coil', 'vacuum',
    )
    result = QueryDict(mutable=True)
    for name in allowed:
        values = list(dict.fromkeys(value[:200] for value in params.getlist(name)[:20] if value))
        if values:
            result.setlist(name, values)
    return result


def _catalog_filter_groups(params):
    definitions = (
        ('process_level1', 'Тип процесса', Equipment.PROCESS_LEVEL1_CHOICES, True),
        ('functional_type', 'Функциональный тип', Equipment.FUNCTIONAL_CHOICES, False),
        ('industry', 'Отрасль', Equipment.INDUSTRY_CHOICES, False),
        ('stage', 'Стадия процесса', Equipment.STAGE_CHOICES, False),
        ('phase', 'Фазовое состояние', Equipment.PHASE_CHOICES, True),
        ('dispersion', 'Дисперсная система', Equipment.DISPERSION_CHOICES, False),
        ('operation_mode', 'Режим работы', Equipment.OPERATION_MODE_CHOICES, False),
        ('material', 'Материал исполнения', Equipment.MATERIAL_CHOICES, False),
        ('sanitary_class', 'Санитарный класс', Equipment.SANITARY_CHOICES, False),
        ('status', 'Статус', Equipment.STATUS_CHOICES, False),
    )
    return [
        {'name': name, 'label': label, 'choices': choices, 'multiple': multiple,
         'selected': params.getlist(name)}
        for name, label, choices, multiple in definitions
    ]


def _catalog_sort_options(params):
    options = []
    for value, label in (('name', 'По названию (А-Я)'), ('-name', 'По названию (Я-А)')):
        query = params.copy()
        query.pop('page', None)
        query['sort'] = value
        options.append({'value': value, 'label': label, 'url': '?' + query.urlencode()})
    return options


def catalog(request):
    params = _catalog_query_params(request.GET)
    # Базовая выборка - только активное оборудование
    equipments = Equipment.objects.filter(is_active=True)

    # === ПОИСК ===
    search_query = (params.get('q') or '').strip()[:200]
    if search_query:
        fields = (
            'name', 'bookmark_name', 'short_description', 'full_description', 'description',
            'functional_type', 'process_level1', 'process_level2', 'construction_features',
        )
        terms = list(dict.fromkeys(search_query.split()))
        # Bound the number of OR clauses for unusually long input.
        if len(terms) > 8:
            terms = [search_query]
        for term in terms:
            term_filter = models.Q()
            normalized = term.replace('ё', 'е')
            last_e = normalized.rfind('е')
            yo_variant = normalized[:last_e] + 'ё' + normalized[last_e + 1:] if last_e >= 0 else normalized
            variants = dict.fromkeys((term, normalized, yo_variant))
            for field in fields:
                for variant in variants:
                    term_filter |= models.Q(**{f'{field}__icontains': variant})
            equipments = equipments.filter(term_filter)

    feature_filter = (params.get('feature') or '').strip().lower()
    feature_queries = {
        '3d': (
            models.Q(model_3d_file__iendswith='.glb')
            | models.Q(model_3d_file__iendswith='.gltf')
            | models.Q(model_3d_file__iendswith='.obj')
            | models.Q(model_3d_file__iendswith='.fbx')
            | models.Q(path_to_3d__iregex=r'\.(glb|gltf|obj|fbx)([?#].*)?$')
        ),
        'vr': models.Q(path_to_vr__gt=''),
        'trainer': models.Q(path_to_trainer__gt=''),
    }
    if feature_filter in feature_queries:
        equipments = equipments.filter(feature_queries[feature_filter])

    # === ФИЛЬТР ПО 1-му УРОВНЮ (характер процессов) ===
    process_level1_values = params.getlist('process_level1')
    if process_level1_values:
        process_level1 = _validated_choice_values(
            process_level1_values, Equipment.PROCESS_LEVEL1_CHOICES
        )
        equipments = (
            equipments.filter(process_level1__in=process_level1)
            if process_level1
            else equipments.none()
        )

    # === ФИЛЬТР ПО 3-му УРОВНЮ (функциональный тип) ===
    functional_type = params.get('functional_type')
    if functional_type:
        valid_types = dict(Equipment.FUNCTIONAL_CHOICES)
        equipments = (equipments.filter(functional_type=functional_type)
                      if functional_type in valid_types else equipments.none())

    # Multi-select fields are stored as comma-separated values. Older records
    # may still use the corresponding single-value field.
    multi_filters = (
        ('industry', 'industries', 'industry', Equipment.INDUSTRY_CHOICES),
        ('stage', 'stages', 'stage', Equipment.STAGE_CHOICES),
        ('phase', 'phases', 'phase', Equipment.PHASE_CHOICES),
        ('dispersion', 'dispersions', 'dispersion', Equipment.DISPERSION_CHOICES),
        ('operation_mode', 'operation_modes', 'operation_mode', Equipment.OPERATION_MODE_CHOICES),
        ('material', 'materials', 'material', Equipment.MATERIAL_CHOICES),
        ('sanitary_class', 'sanitary_classes', 'sanitary_class', Equipment.SANITARY_CHOICES),
        ('status', 'statuses', 'status', Equipment.STATUS_CHOICES),
    )
    for parameter, field, legacy_field, choices in multi_filters:
        values = params.getlist(parameter)
        if values and any(values):
            equipments = _catalog_multi_filter(equipments, values, field, legacy_field, choices)

    for parameter, feature in (
        ('has_stirrer', 'stirrer'), ('has_jacket', 'jacket'), ('has_coil', 'coil'),
    ):
        if params.get(parameter, '').lower() in {'true', '1', 'on'}:
            equipments = equipments.filter(
                models.Q(construction_features__regex=rf'(^|,)\s*{feature}\s*(,|$)')
                | models.Q(construction_features='', **{parameter: True})
            )
    if params.get('vacuum', '').lower() in {'true', '1', 'on'}:
        equipments = equipments.filter(conditions__regex=r'(^|,)\s*vacuum\s*(,|$)')

    # === СОРТИРОВКА ===
    sort = params.get('sort')
    equipments = equipments.order_by(sort if sort in {'name', '-name'} else 'name', 'pk')

    # === ПАГИНАЦИЯ ===
    paginator = Paginator(equipments, 12)
    page_number = request.GET.get('page')
    page_obj = paginator.get_page(page_number)
    query_params = params

    context = {
        'page_obj': page_obj,
        'feature_filter': feature_filter if feature_filter in feature_queries else '',
        'catalog_querystring': query_params.urlencode(),
        'catalog_preserved_params': [(key, value) for key, values in query_params.lists()
                                     if key != 'q' for value in values],
        'search_query': search_query,
        'catalog_filter_groups': _catalog_filter_groups(params),
        'catalog_sort_options': _catalog_sort_options(params),
        'catalog_sort': sort if sort in {'name', '-name'} else 'name',
        'feature_flags': (('has_stirrer', 'С мешалкой'), ('has_jacket', 'С рубашкой'),
                          ('has_coil', 'Со змеевиком'), ('vacuum', 'Вакуум')),
        'selected_flags': [name for name in ('has_stirrer', 'has_jacket', 'has_coil', 'vacuum')
                           if params.get(name, '').lower() in {'true', '1', 'on'}],
    }
    return render(request, 'core/catalog.html', context)


# ========== ДЕТАЛЬНАЯ СТРАНИЦА ОБОРУДОВАНИЯ ==========
def equipment_detail(request, equipment_id):
    equipment = get_object_or_404(Equipment, id=equipment_id, is_active=True)
    textbook_url = None
    textbook_login_url = None
    if equipment.bookmark_page:
        textbook_url = (
            f"{reverse('digital_textbook')}?page={equipment.bookmark_page}"
        )
        textbook_login_url = (
            f"{reverse('login')}?next={quote(textbook_url, safe='')}"
        )
    return render(request, 'core/equipment_detail.html', {
        'equipment': equipment,
        'textbook_url': textbook_url,
        'textbook_login_url': textbook_login_url,
    })


# ========== ЦИФРОВОЙ УЧЕБНИК ==========
@login_required
def digital_textbook(request):
    """Страница цифрового учебника с AI-чатом"""
    try:
        initial_page = max(1, int(request.GET.get('page', 1)))
    except (TypeError, ValueError):
        initial_page = 1

    total_pages = get_pdf_page_count()
    try:
        textbook_version = pdf_cache_version(get_textbook_pdf_path())
    except OSError:
        textbook_version = ''
    if total_pages > 0:
        initial_page = min(initial_page, total_pages)
    initial_question = (request.GET.get('question') or '').strip()[:2000]

    return render(request, 'core/digital_textbook.html', {
        'now': timezone.now(),
        'initial_page': initial_page,
        'total_pages': total_pages,
        'textbook_version': textbook_version,
        'initial_question': initial_question,
    })


# ========== AI ЧАТ API ==========
@never_cache
@api_login_required
@require_POST
def ai_ask(request):
    """Authenticated, CSRF-protected API endpoint for the AI assistant."""
    try:
        declared_size = int(request.META.get('CONTENT_LENGTH') or 0)
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Invalid content length'}, status=400)
    if declared_size > 16 * 1024:
        return JsonResponse({'error': 'Request is too large'}, status=413)
    try:
        body = request.body
    except RequestDataTooBig:
        return JsonResponse({'error': 'Request is too large'}, status=413)
    if len(body) > 16 * 1024:
        return JsonResponse({'error': 'Request is too large'}, status=413)

    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    if not isinstance(data, dict) or not isinstance(data.get('question'), str):
        return JsonResponse({'error': 'A question is required'}, status=400)

    question = data['question'].strip()
    if not question:
        return JsonResponse({'error': 'A question is required'}, status=400)
    if len(question) > 2000:
        return JsonResponse({'error': 'Question is too long'}, status=413)

    page = requested_page_number(question)
    if page is not None:
        page_count = get_pdf_page_count()
        if page_count < 1:
            return JsonResponse({'error': 'Учебник временно недоступен.'}, status=503)
        if not 1 <= page <= page_count:
            return JsonResponse(
                {'error': f'Укажите страницу от 1 до {page_count}.'}, status=400,
            )
        return JsonResponse({'answer': f'Открываю страницу {page}.'})

    # Keep an unconfigured local checkout usable; production always uses Celery.
    if settings.DEBUG and not settings.REDIS_URL:
        try:
            from .tasks import get_ai_chat_service

            answer = asyncio.run(get_ai_chat_service().ask(str(request.user.pk), question))
            return JsonResponse({'answer': answer})
        except Exception as exc:
            logger.error('Local AI request failed (%s)', type(exc).__name__)
            return JsonResponse({'error': 'AI service is temporarily unavailable'}, status=503)

    # A browser may lose the accepted response and retry the same POST. Reuse
    # its job instead of spending another model request.
    raw_request_key = request.headers.get('Idempotency-Key', '').strip()
    request_key = None
    request_fingerprint = ''
    if raw_request_key:
        try:
            request_key = uuid.UUID(raw_request_key)
        except (AttributeError, ValueError):
            return JsonResponse({'error': 'Invalid idempotency key'}, status=400)
        request_fingerprint = hashlib.sha256(question.encode('utf-8')).hexdigest()
        existing_job = AIJob.objects.filter(
            user=request.user,
            request_key=request_key,
        ).first()
        if existing_job:
            return _existing_ai_job_response(existing_job, request_fingerprint)

    minute = int(timezone.now().timestamp() // 60)
    cache_key = f'ai_ask_rate_{request.user.pk}_{minute}'
    try:
        if not cache.add(cache_key, 1, timeout=65):
            try:
                request_count = cache.incr(cache_key)
            except ValueError:
                cache.set(cache_key, 1, timeout=65)
                request_count = 1
            if request_count > 10:
                return JsonResponse({'error': 'Too many requests'}, status=429)
    except (RedisError, ConnectionInterrupted) as exc:
        logger.warning('AI rate limiter unavailable (%s)', type(exc).__name__)
        return JsonResponse({'error': 'AI service is temporarily unavailable'}, status=503)

    try:
        job, created = _admit_ai_job(
            request.user.pk, question, request_key, request_fingerprint,
        )
    except Exception as exc:
        logger.error('AI request could not be queued (%s)', type(exc).__name__)
        return JsonResponse({'error': 'AI service is temporarily unavailable'}, status=503)

    if job is None:
        return JsonResponse(
            {'error': 'AI очередь занята. Попробуйте отправить вопрос немного позже.'},
            status=429,
        )
    if not created:
        return _existing_ai_job_response(job, request_fingerprint)

    try:
        run_ai_job.delay(str(job.pk))
    except Exception:
        try:
            AIJob.objects.filter(pk=job.pk, status=AIJob.Status.QUEUED).update(
                status=AIJob.Status.FAILED,
                question='',
                answer='Сервис временно недоступен. Попробуйте позже.',
                updated_at=timezone.now(),
            )
        finally:
            release_ai_slot(str(job.pk))
        return JsonResponse({'error': 'AI service is temporarily unavailable'}, status=503)
    return JsonResponse({'job_id': str(job.pk), 'status': job.status}, status=202)


@never_cache
@api_login_required
@require_GET
def ai_status(request):
    """Cached worker health; the embedding model lives only in the AI worker."""
    if settings.DEBUG and not settings.REDIS_URL:
        try:
            from .tasks import get_ai_chat_service

            status = get_ai_chat_service().get_status()
            ready = bool(status.get('chroma_loaded') and status.get('provider_configured'))
            return JsonResponse({
                'status': 'ok' if ready else 'error',
                'vectors': status.get('vectors_count', 0),
            })
        except Exception as exc:
            logger.debug('Local AI status check failed (%s)', type(exc).__name__)
            return JsonResponse({'status': 'error', 'vectors': 0})

    try:
        model_status = cache.get('ai_worker_model_status_v1') or {}
        worker_online = bool(cache.get('ai_worker_heartbeat_v1'))
    except (RedisError, ConnectionInterrupted) as exc:
        logger.warning('AI status cache unavailable (%s)', type(exc).__name__)
        return JsonResponse({'status': 'error', 'vectors': 0}, status=503)
    ready = bool(
        worker_online
        and model_status.get('ready')
        and model_status.get('provider_configured')
    )
    return JsonResponse({
        'status': 'ok' if ready else 'error',
        'vectors': model_status.get('vectors', 0),
    })


@never_cache
@api_login_required
@require_GET
def ai_job_status(request, job_id):
    job = AIJob.objects.filter(pk=job_id, user=request.user).first()
    if job is None:
        return JsonResponse({'error': 'Запрос не найден.'}, status=404)
    response = {'status': job.status}
    if job.status in {AIJob.Status.SUCCEEDED, AIJob.Status.FAILED}:
        response['answer'] = job.answer
    return JsonResponse(response)


# ========== ЗАЩИЩЕННЫЙ PDF SERVING ==========
def _pdf_security_headers(response):
    response['X-Content-Type-Options'] = 'nosniff'
    response['X-Frame-Options'] = 'SAMEORIGIN'
    response['Referrer-Policy'] = 'same-origin'
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    return response


@login_required
@require_GET
def serve_protected_pdf_page(request):
    """Returns one page to a logged-in user through their session cookie."""
    if not check_request_origin(request):
        return HttpResponseForbidden('Cross-origin requests are not allowed')

    try:
        page_number = int(request.GET.get('page', 1))
    except (TypeError, ValueError):
        return HttpResponseForbidden('Invalid page number')

    requested_version = request.GET.get('version', '')
    try:
        if requested_version and requested_version != pdf_cache_version(get_textbook_pdf_path()):
            return _pdf_security_headers(HttpResponse(status=409))
        if settings.DEBUG:
            content = extract_page_pdf(page_number)
            if requested_version and requested_version != pdf_cache_version(get_textbook_pdf_path()):
                return _pdf_security_headers(HttpResponse(status=409))
            response = HttpResponse(content, content_type='application/pdf')
            response['X-PDF-Page'] = str(page_number)
            response['Content-Disposition'] = 'inline'
            return _pdf_security_headers(response)

        page_path, cache_version = get_cached_page_path(page_number)
        if requested_version and requested_version != cache_version:
            return _pdf_security_headers(HttpResponse(status=409))
    except PageCacheBusyError:
        response = HttpResponse(
            'Страница учебника формируется. Повторите запрос.',
            status=503,
        )
        response['Retry-After'] = '1'
        return _pdf_security_headers(response)
    except FileNotFoundError:
        return HttpResponseForbidden('PDF file not found')
    except (PdfReadError, OSError, EOFError):
        response = HttpResponse('Учебник временно недоступен.', status=503)
        response['Retry-After'] = '5'
        return _pdf_security_headers(response)
    except ValueError:
        return HttpResponseForbidden('Invalid page number')

    response = HttpResponse(content_type='application/pdf')
    response['X-Accel-Redirect'] = f'/_protected_textbook_pages/{cache_version}/{page_path.name}'
    response['X-PDF-Page'] = str(page_number)
    response['Content-Disposition'] = 'inline'
    return _pdf_security_headers(response)

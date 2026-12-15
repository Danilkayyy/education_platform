import asyncio
import logging
import threading
import time

from celery import shared_task
from celery.signals import heartbeat_sent, worker_ready, worker_shutting_down
from django.core.cache import cache
from django.utils import timezone

from .ai_queue import release_ai_slot
from .models import AIJob, Equipment
from .pdf_security import PageCacheBusyError, get_cached_page_path, get_pdf_page_count
from pypdf.errors import PdfReadError
from .rag_reranker import warm_reranker

logger = logging.getLogger(__name__)
_service = None
_service_lock = threading.Lock()


def get_ai_chat_service():
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                from .ai_chat import AIChatService

                _service = AIChatService()
    return _service


@worker_ready.connect
def initialize_ai_worker(sender=None, **kwargs):
    """Load the embedding model once in the dedicated worker, never in web workers."""
    try:
        service = get_ai_chat_service()
        status = service.get_status()
        ready = bool(status.get('chroma_loaded'))
        if ready:
            warm_reranker()
        provider_configured = bool(status.get('provider_configured'))
        cache.set('ai_worker_model_status_v1', {
            'ready': ready,
            'provider_configured': provider_configured,
            'provider': status.get('ai_provider', ''),
            'vectors': status.get('vectors_count', 0),
        }, timeout=None)
        cache.set('ai_worker_heartbeat_v1', True, timeout=30)
        if not ready:
            logger.error('AI worker started without a loaded textbook knowledge base')
        if not provider_configured:
            logger.error('AI worker started without a configured Qwen API key')
    except Exception as exc:
        cache.set('ai_worker_model_status_v1', {'ready': False, 'vectors': 0}, timeout=None)
        logger.exception('AI worker initialization failed (%s)', type(exc).__name__)


@heartbeat_sent.connect
def refresh_ai_worker_heartbeat(sender=None, **kwargs):
    try:
        cache.set('ai_worker_heartbeat_v1', True, timeout=30)
    except Exception as exc:
        logger.debug('AI worker heartbeat cache update failed (%s)', type(exc).__name__)


@worker_shutting_down.connect
def mark_ai_worker_stopping(sender=None, **kwargs):
    cache.delete('ai_worker_model_status_v1')
    cache.delete('ai_worker_heartbeat_v1')


@shared_task(bind=True, name='core.run_ai_job')
def run_ai_job(self, job_id: str):
    try:
        job = AIJob.objects.get(pk=job_id)
    except AIJob.DoesNotExist:
        release_ai_slot(job_id)
        return

    claimed_at = timezone.now()
    claimed = AIJob.objects.filter(pk=job_id, status=AIJob.Status.QUEUED).update(
        status=AIJob.Status.RUNNING,
        updated_at=claimed_at,
    )
    if not claimed:
        job.refresh_from_db()
        delivery_info = getattr(self.request, 'delivery_info', None) or {}
        if job.status == AIJob.Status.RUNNING and delivery_info.get('redelivered'):
            # A worker lost after claiming the job. A concurrently duplicated
            # delivery must not overwrite a request that is still running.
            updated = AIJob.objects.filter(
                pk=job_id,
                status=AIJob.Status.RUNNING,
            ).update(
                status=AIJob.Status.FAILED,
                question='',
                answer='Обработка прервалась. Отправьте вопрос ещё раз.',
                updated_at=timezone.now(),
            )
            if updated:
                release_ai_slot(job_id)
        elif job.status in {AIJob.Status.SUCCEEDED, AIJob.Status.FAILED}:
            release_ai_slot(job_id)
        return

    job.refresh_from_db()
    question = job.question
    timings = {}
    processing_started = time.perf_counter()
    try:
        service = get_ai_chat_service()
        answer = asyncio.run(service.ask(str(job.user_id), question, timings=timings))
        final_status = AIJob.Status.SUCCEEDED
        final_answer = answer or 'Не удалось получить ответ. Попробуйте позже.'
    except Exception as exc:
        logger.exception('AI job failed (%s)', type(exc).__name__)
        final_status = AIJob.Status.FAILED
        final_answer = 'Сервис временно недоступен. Попробуйте позже.'
    finally:
        persistence_started = time.perf_counter()
        try:
            AIJob.objects.filter(pk=job_id, status=AIJob.Status.RUNNING).update(
                answer=final_answer,
                status=final_status,
                question='',
                updated_at=timezone.now(),
            )
            logger.info(
                "AI timings job=%s queue_ms=%.1f search_ms=%.1f dense_ms=%.1f lexical_ms=%.1f rerank_ms=%.1f context_ms=%.1f "
                "generation_ms=%.1f persist_ms=%.1f worker_ms=%.1f",
                job_id,
                max(0.0, (claimed_at - job.created_at).total_seconds() * 1000),
                timings.get("search", 0.0),
                timings.get("dense", 0.0),
                timings.get("lexical", 0.0),
                timings.get("rerank", 0.0),
                timings.get("context", 0.0),
                timings.get("generation", 0.0),
                (time.perf_counter() - persistence_started) * 1000,
                (time.perf_counter() - processing_started) * 1000,
            )
        finally:
            release_ai_slot(job_id)


@shared_task(name='core.prewarm_textbook_cache')
def prewarm_textbook_cache(max_pages: int = 25):
    """Warm the first textbook pages and bookmarked pages after a book update."""
    total_pages = get_pdf_page_count()
    if total_pages <= 0:
        return 0

    page_limit = max(1, min(int(max_pages), 100))
    pages = list(range(1, min(5, total_pages, page_limit) + 1))
    remaining = page_limit - len(pages)
    if remaining:
        bookmarks = Equipment.objects.filter(
            is_active=True,
            bookmark_page__gt=pages[-1],
            bookmark_page__lte=total_pages,
        ).order_by('bookmark_page').values_list('bookmark_page', flat=True).distinct()
        pages.extend(bookmarks[:remaining])

    warmed = 0
    for page_number in pages:
        try:
            get_cached_page_path(page_number)
            warmed += 1
        except (PageCacheBusyError, OSError, PdfReadError, ValueError) as exc:
            # One unavailable page must not prevent the remaining pages warming.
            logger.warning('Could not warm textbook page %s (%s)', page_number, type(exc).__name__)
    logger.info('Warmed %s of %s textbook pages for the active PDF', warmed, len(pages))
    return warmed

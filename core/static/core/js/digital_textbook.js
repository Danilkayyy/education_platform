// digital_textbook.js — постраничный просмотр для авторизованной сессии

(function () {
    const pdfPageUrl = '/api/pdf/page/';
    let currentPage = parseInt(window.INITIAL_PAGE, 10) || 1;
    let totalPages = parseInt(window.TOTAL_PAGES, 10) || 0;
    let zoom = 1.0;
    let renderQueue = Promise.resolve();
    let pendingRenderPage = null;
    let renderRevision = 0;
    let activePdfRequest = null;
    let sendingQuestion = false;
    const pageCache = new Map();
    const MAX_CACHED_PAGES = 8;

    let canvas = null;
    let ctx = null;
    let chatMessages = null;
    let questionInput = null;
    let sendButton = null;
    let aiStatus = null;
    let aiStatusText = null;
    let pageInfoOverlay = null;
    let pdfViewer = null;
    let pageInput = null;
    let pdfErrorBanner = null;

    function showPdfError(message) {
        if (!pdfErrorBanner) return;
        pdfErrorBanner.textContent = message;
        pdfErrorBanner.style.display = 'block';
    }

    function hidePdfError() {
        if (pdfErrorBanner) {
            pdfErrorBanner.style.display = 'none';
        }
    }

    function getCsrfToken() {
        const tokenInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
        return tokenInput ? tokenInput.value : '';
    }

    function getCurrentTime() {
        const now = new Date();
        return `${String(now.getHours()).padStart(2, '0')}:${String(now.getMinutes()).padStart(2, '0')}`;
    }

    async function fetchPdfPage(pageNum, revision) {
        const params = new URLSearchParams({ page: String(pageNum) });
        if (window.TEXTBOOK_VERSION) params.set('version', window.TEXTBOOK_VERSION);
        const controller = new AbortController();
        activePdfRequest = controller;
        try {
            for (let attempt = 0; attempt < 3; attempt += 1) {
                if (revision !== renderRevision) throw new DOMException('Aborted', 'AbortError');
                const response = await fetch(`${pdfPageUrl}?${params}`, {
                    credentials: 'same-origin',
                    cache: 'no-store',
                    signal: controller.signal,
                });
                if (response.redirected || response.status === 401) throw new Error('session_expired');
                if (response.status === 409) {
                    pageCache.clear();
                    throw new Error('textbook_changed');
                }
                if (response.status === 503 && attempt < 2) {
                    const delay = Math.min(3000, Math.max(500, Number(response.headers.get('Retry-After')) * 1000 || 1000));
                    await sleep(delay);
                    continue;
                }
                if (!response.ok) throw new Error(`page_request_failed_${response.status}`);
                return new Uint8Array(await response.arrayBuffer());
            }
        } finally {
            if (activePdfRequest === controller) activePdfRequest = null;
        }
    }

    async function loadPageData(pageNum, revision) {
        const cacheKey = String(pageNum);
        if (pageCache.has(cacheKey)) {
            const cachedPage = pageCache.get(cacheKey);
            pageCache.delete(cacheKey);
            pageCache.set(cacheKey, cachedPage);
            return cachedPage;
        }

        const pdfData = await fetchPdfPage(pageNum, revision);

        pageCache.set(cacheKey, pdfData);
        while (pageCache.size > MAX_CACHED_PAGES) {
            pageCache.delete(pageCache.keys().next().value);
        }
        return pdfData;
    }

    function normalizePageNum(pageNum) {
        const page = parseInt(pageNum, 10);
        if (isNaN(page) || page < 1) return 1;
        if (totalPages > 0 && page > totalPages) return totalPages;
        return page;
    }

    function updatePageInfo() {
        const currentPageEl = document.getElementById('currentPage');
        const totalPagesEl = document.getElementById('totalPages');
        const pageZoomEl = document.getElementById('pageZoom');
        const percent = Math.round(zoom * 100);

        if (currentPageEl) {
            currentPageEl.textContent = String(currentPage);
        }
        if (totalPagesEl) {
            totalPagesEl.textContent = String(totalPages);
        }
        if (pageZoomEl) {
            pageZoomEl.textContent = `(${percent}%)`;
        }
        if (pageInput) {
            pageInput.value = currentPage;
            pageInput.max = totalPages;
        }

        const overlayPage = document.getElementById('overlayPage');
        if (overlayPage) {
            overlayPage.textContent = String(currentPage);
        }
        if (pageInfoOverlay) {
            pageInfoOverlay.textContent = `Страница ${currentPage} • ${percent}%`;
        }
    }

    function getPdfJs() {
        const pdfjs = window.pdfjsLib;
        if (!pdfjs || typeof pdfjs.getDocument !== 'function') {
            throw new Error('pdfjs_not_loaded');
        }
        if (pdfjs.GlobalWorkerOptions && window.PDFJS_WORKER_URL) {
            pdfjs.GlobalWorkerOptions.workerSrc = window.PDFJS_WORKER_URL;
        }
        return pdfjs;
    }

    function isBenignRenderError(error) {
        if (!error) return true;
        const name = String(error.name || '').toLowerCase();
        const message = String(error.message || '').toLowerCase();
        return (
            name.includes('cancel') ||
            message.includes('cancel') ||
            name === 'aborterror' ||
            message.includes('aborted')
        );
    }

    async function renderPageCore(pageNum, revision) {
        pageNum = normalizePageNum(pageNum);
        if (totalPages <= 0) {
            throw new Error('pdf_not_found');
        }

        const pdfData = await loadPageData(pageNum, revision);
        if (revision !== renderRevision) return;
        const loadingTask = getPdfJs().getDocument({ data: pdfData.slice() });
        try {
            const pdf = await loadingTask.promise;
            const page = await pdf.getPage(1);
            if (revision !== renderRevision) return;
            const containerWidth = Math.max(pdfViewer.clientWidth - 40, 100);
            const baseViewport = page.getViewport({ scale: 1.0 });
            const cssScale = containerWidth / baseViewport.width * zoom;
            const cssViewport = page.getViewport({ scale: cssScale });
            const quality = window.PdfRenderSizing.renderScale(
                cssViewport.width, cssViewport.height, window.devicePixelRatio
            );
            const viewport = page.getViewport({ scale: cssScale * quality });

            canvas.width = Math.max(1, Math.floor(viewport.width));
            canvas.height = Math.max(1, Math.floor(viewport.height));
            canvas.style.width = `${cssViewport.width}px`;
            canvas.style.height = `${cssViewport.height}px`;

            const renderTask = page.render({
                canvasContext: ctx,
                viewport: viewport,
                renderInteractiveForms: false,
            });
            await renderTask.promise;
            pdfViewer.scrollLeft = Math.max(0, (cssViewport.width - containerWidth) / 2);
            pdfViewer.scrollTop = 0;
        } finally {
            // Release PDF.js workers and decoded page resources on navigation or failure.
            await loadingTask.destroy().catch(() => {});
        }

        if (revision === renderRevision) {
            hidePdfError();
        }
    }

    function renderPage(pageNum) {
        pageNum = normalizePageNum(pageNum);
        currentPage = pageNum;
        updatePageInfo();
        renderRevision += 1;
        if (activePdfRequest) activePdfRequest.abort();
        pendingRenderPage = { page: pageNum, revision: renderRevision };

        renderQueue = renderQueue
            .then(async () => {
                while (pendingRenderPage !== null) {
                    const target = pendingRenderPage;
                    pendingRenderPage = null;
                    try {
                        await renderPageCore(target.page, target.revision);
                    } catch (error) {
                        if (target.revision !== renderRevision || isBenignRenderError(error)) continue;
                        console.error('Ошибка загрузки страницы:', error);
                        showPdfError(error.message === 'textbook_changed'
                            ? 'Учебник обновлён. Обновите страницу для просмотра новой версии.'
                            : error.message === 'session_expired'
                            ? 'Сеанс завершён. Войдите в систему заново.'
                            : 'Не удалось загрузить страницу. Попробуйте ещё раз или обновите страницу.');
                    }
                }
            });

        return renderQueue;
    }

    function previousPage() {
        const page = parseInt(currentPage, 10);
        if (page > 1) {
            renderPage(page - 1);
        }
    }

    function nextPage() {
        const page = parseInt(currentPage, 10);
        if (totalPages > 0 && page < totalPages) {
            renderPage(page + 1);
        }
    }

    function zoomIn() {
        zoom = Math.min(3.0, zoom + 0.1);
        renderPage(currentPage);
    }

    function zoomOut() {
        zoom = Math.max(0.5, zoom - 0.1);
        renderPage(currentPage);
    }

    function goToPage(pageNum) {
        if (totalPages <= 0) return false;
        renderPage(normalizePageNum(pageNum));
        return true;
    }

    function jumpToPage() {
        if (!pageInput) return;
        const pageNum = parseInt(pageInput.value, 10);
        if (isNaN(pageNum) || pageNum < 1 || pageNum > totalPages) {
            showPdfError(`Введите номер страницы от 1 до ${totalPages}`);
            return;
        }
        goToPage(pageNum);
    }

    async function checkAIStatus() {
        const controller = new AbortController();
        const timeout = window.setTimeout(() => controller.abort(), 8000);
        try {
            const response = await fetch('/ai/status/', { cache: 'no-store', signal: controller.signal });
            if (!response.ok) throw new Error('status_error');
            const data = await response.json();
            aiStatus.style.background = data.status === 'ok' ? '#4caf50' : '#f44336';
            aiStatusText.textContent = data.status === 'ok'
                ? `AI онлайн (${data.vectors || 0} фрагментов)`
                : 'AI офлайн';
        } catch (error) {
            aiStatus.style.background = '#f44336';
            aiStatusText.textContent = 'AI офлайн';
        } finally {
            window.clearTimeout(timeout);
        }
    }

    function scheduleAIStatusCheck(delay) {
        window.setTimeout(async function () {
            await checkAIStatus();
            scheduleAIStatusCheck(300000 + Math.random() * 60000);
        }, delay);
    }

    function escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }

    function linkifyAnswer(text) {
        let formatted = escapeHtml(text).replace(/\n/g, '<br>');
        const pagePattern = /(?:\(?\s*(?:стр\.?\s*|страниц[ауы]?\s*|page\s+|pg\.?\s+)(\d+)(?:[–-]\d+)?\s*\)?)/gi;
        formatted = formatted.replace(pagePattern, (match, pageNum) => {
            const page = parseInt(pageNum, 10);
            if (!isNaN(page) && page >= 1 && page <= totalPages) {
                return `<a href="#" class="page-link" data-page="${page}">${match}</a>`;
            }
            return match;
        });
        return formatted;
    }

    function addMessage(text, isUser = false) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${isUser ? 'user' : 'ai'}`;
        const contentHtml = isUser ? escapeHtml(text).replace(/\n/g, '<br>') : linkifyAnswer(text);
        messageDiv.innerHTML = `
            <div class="message-avatar">${isUser ? '👤' : 'AI'}</div>
            <div class="message-content">
                ${contentHtml}
                <div class="message-time">${getCurrentTime()}</div>
            </div>
        `;
        chatMessages.appendChild(messageDiv);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function showTypingIndicator() {
        const indicator = document.createElement('div');
        indicator.className = 'message ai';
        indicator.id = 'typingIndicator';
        indicator.innerHTML = `
            <div class="message-avatar">AI</div>
            <div class="typing-indicator"><span></span><span></span><span></span></div>
        `;
        chatMessages.appendChild(indicator);
        chatMessages.scrollTop = chatMessages.scrollHeight;
    }

    function removeTypingIndicator() {
        const indicator = document.getElementById('typingIndicator');
        if (indicator) indicator.remove();
    }

    function sleep(ms) {
        return new Promise(resolve => window.setTimeout(resolve, ms));
    }

    async function waitForAIJob(jobId) {
        let networkFailures = 0;
        for (let attempt = 0; attempt < 160; attempt += 1) {
            await sleep(1500);
            let response;
            try {
                response = await fetch(`/ai/jobs/${encodeURIComponent(jobId)}/`, {
                    headers: { 'Accept': 'application/json' },
                    cache: 'no-store',
                signal: controller.signal,
                });
                networkFailures = 0;
            } catch (error) {
                networkFailures += 1;
                if (networkFailures >= 5) {
                    throw new Error('Связь с сервером прервалась. Проверьте интернет и отправьте вопрос ещё раз.');
                }
                await sleep(Math.min(500 * (2 ** (networkFailures - 1)), 4000));
                continue;
            }

            if (response.status === 401) throw new Error('Войдите в систему заново.');
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Не удалось проверить статус запроса');
            if (data.status === 'succeeded' || data.status === 'failed') {
                return data.answer || 'Не удалось получить ответ. Попробуйте позже.';
            }
        }
        throw new Error('AI обрабатывает запрос дольше обычного. Проверьте ответ чуть позже.');
    }

    async function sendQuestion() {
        const question = questionInput.value.trim();
        if (!question || sendingQuestion) return;

        sendingQuestion = true;
        addMessage(question, true);
        questionInput.value = '';
        sendButton.disabled = true;
        showTypingIndicator();

        try {
            const requestKey = window.crypto && typeof window.crypto.randomUUID === 'function'
                ? window.crypto.randomUUID()
                : '';
            const requestHeaders = {
                'Content-Type': 'application/json',
                'X-CSRFToken': getCsrfToken(),
            };
            if (requestKey) requestHeaders['Idempotency-Key'] = requestKey;

            let response;
            for (let retry = 0; ; retry += 1) {
                try {
                    response = await fetch('/ai/ask/', {
                        method: 'POST',
                        headers: requestHeaders,
                        body: JSON.stringify({ question }),
                    });
                    break;
                } catch (requestError) {
                    if (!requestKey || retry > 0 || !(requestError instanceof TypeError)) {
                        throw requestError;
                    }
                    await sleep(500);
                }
            }
            if (response.status === 401 || response.status === 403) {
                throw new Error('Сеанс завершён. Войдите в систему заново.');
            }
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Не удалось отправить вопрос');
            const answer = data.job_id
                ? await waitForAIJob(data.job_id)
                : (data.answer || data.error || 'Извините, не удалось получить ответ');
            removeTypingIndicator();
            addMessage(answer);

            const pagePatterns = [
                /стр\.?\s*(\d+)/i,
                /страниц[ау]\s*(\d+)/i,
                /страница\s*(\d+)/i,
                /page\s*(\d+)/i,
                /pg\.?\s*(\d+)/i,
                /с\.\s*(\d+)/i,
            ];
            for (const pattern of pagePatterns) {
                const match = answer.match(pattern);
                if (match) {
                    const targetPage = parseInt(match[1], 10);
                    if (targetPage >= 1 && targetPage <= totalPages) {
                        setTimeout(() => goToPage(targetPage), 500);
                        break;
                    }
                }
            }
        } catch (error) {
            removeTypingIndicator();
            const isFetchError = error instanceof TypeError && /fetch/i.test(error.message || '');
            addMessage(isFetchError
                ? 'Не удалось связаться с сервером. Проверьте интернет и попробуйте ещё раз.'
                : (error.message || 'Ошибка связи с AI. Попробуйте позже.'));
        }

        finally {
            sendingQuestion = false;
            sendButton.disabled = false;
        }
    }

    window.previousPage = previousPage;
    window.nextPage = nextPage;
    window.zoomIn = zoomIn;
    window.zoomOut = zoomOut;
    window.jumpToPage = jumpToPage;
    window.goToPage = goToPage;

    document.addEventListener('DOMContentLoaded', function () {
        canvas = document.getElementById('pdf-canvas');
        ctx = canvas.getContext('2d');
        chatMessages = document.getElementById('chatMessages');
        questionInput = document.getElementById('questionInput');
        sendButton = document.getElementById('sendButton');
        aiStatus = document.getElementById('aiStatus');
        aiStatusText = document.getElementById('aiStatusText');
        pageInfoOverlay = document.getElementById('pageInfoOverlay');
        pdfViewer = document.querySelector('.pdf-viewer');
        pageInput = document.getElementById('pageInput');
        pdfErrorBanner = document.getElementById('pdfErrorBanner');

        const startTime = document.getElementById('startTime');
        if (startTime) startTime.textContent = getCurrentTime();

        scheduleAIStatusCheck(0);

        if (pdfViewer) {
            pdfViewer.addEventListener('wheel', function (e) {
                if (e.ctrlKey) {
                    e.preventDefault();
                    zoom = Math.max(0.5, Math.min(3.0, zoom + (e.deltaY > 0 ? -0.1 : 0.1)));
                    renderPage(currentPage);
                }
            });
        }

        if (sendButton) sendButton.addEventListener('click', sendQuestion);
        if (questionInput) questionInput.addEventListener('keydown', function (e) {
            if (e.key === 'Enter' && !e.isComposing) {
                e.preventDefault();
                sendQuestion();
            }
        });

        chatMessages.addEventListener('click', function (e) {
            if (e.target.classList.contains('page-link')) {
                e.preventDefault();
                const page = parseInt(e.target.dataset.page, 10);
                if (page) goToPage(page);
            }
        });

        document.addEventListener('keydown', function (e) {
            const active = document.activeElement;
            const tag = active && active.tagName;
            if (e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey ||
                (active && active.isContentEditable) ||
                ['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON', 'A'].includes(tag)) {
                return;
            }
            if (e.key === 'ArrowLeft') {
                e.preventDefault();
                previousPage();
            } else if (e.key === 'ArrowRight') {
                e.preventDefault();
                nextPage();
            }
        });

        (async function initViewer() {
            try {
                currentPage = normalizePageNum(currentPage);
                updatePageInfo();
                await renderPage(currentPage);
            } catch (error) {
                console.error('Ошибка инициализации учебника:', error);
                showPdfError('Не удалось открыть учебник. Обновите страницу.');
            }
        })();
    });
})();

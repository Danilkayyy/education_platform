const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../../core/static/core/js/digital_textbook.js'), 'utf8');
const flush = async () => { for (let i = 0; i < 12; i++) await new Promise(setImmediate); };

function browser() {
    const listeners = {};
    const elements = new Map();
    const rendered = [];
    const signals = [];
    let resolveFirst, rejectFirst;
    let firstUsed = false;
    const first = new Promise((resolve, reject) => { resolveFirst = resolve; rejectFirst = reject; });
    function element(id) {
        if (!elements.has(id)) elements.set(id, {
            style: {}, clientWidth: 500, addEventListener() {},
            getContext() { return {}; },
        });
        return elements.get(id);
    }
    const document = {
        getElementById: element,
        querySelector: () => element('viewer'),
        addEventListener: (name, handler) => { listeners[name] = handler; },
    };
    const window = {
        INITIAL_PAGE: 1, TOTAL_PAGES: 10,
        setTimeout(callback, delay) { if (delay > 0 && delay < 10000) queueMicrotask(callback); },
        PdfRenderSizing: { renderScale: () => 1 },
        pdfjsLib: {
            getDocument({ data }) {
                const number = data[0];
                const page = {
                    getViewport: ({ scale }) => ({ width: 100 * scale, height: 200 * scale }),
                    render() { rendered.push(number); return { promise: Promise.resolve() }; },
                };
                return { promise: Promise.resolve({ getPage: async () => page }), destroy: async () => {} };
            },
        },
    };
    const response = number => ({
        ok: true, arrayBuffer: async () => Uint8Array.of(number).buffer,
    });
    const fetch = async (url, options) => {
        signals.push(options.signal);
        const number = Number(new URLSearchParams(url.split('?')[1]).get('page'));
        if (number === 1 && !firstUsed) { firstUsed = true; return first; }
        return response(number);
    };
    vm.runInNewContext(source, {
        window, document, fetch, URLSearchParams, Uint8Array, AbortController,
        console: { error() {} },
    });
    listeners.DOMContentLoaded();
    return { window, document, listeners, signals, element, rendered, resolveFirst: () => resolveFirst(response(1)), resolveResponse: resolveFirst, rejectFirst };
}

test('rapid navigation renders the latest requested page', async () => {
    const app = browser();
    await flush();
    app.window.goToPage(2);
    app.window.goToPage(3);
    app.resolveFirst();
    await flush();
    assert.deepEqual(app.rendered, [3]);
    assert.equal(app.element('currentPage').textContent, '3');
});

test('a failed obsolete request does not block the next page', async () => {
    const app = browser();
    await flush();
    app.window.goToPage(2);
    app.rejectFirst(new Error('network failure'));
    await flush();
    assert.deepEqual(app.rendered, [2]);
    assert.equal(app.element('currentPage').textContent, '2');
});

test('a temporarily busy page is retried', async () => {
    const app = browser();
    await flush();
    app.resolveResponse({ status: 503, headers: { get: () => '1' } });
    await flush();
    assert.deepEqual(app.rendered, [1]);
});

test('expired sessions show a sign-in message', async () => {
    const app = browser();
    await flush();
    app.resolveResponse({ status: 200, redirected: true });
    await flush();
    assert.match(app.element('pdfErrorBanner').textContent, /Войдите/);
});

test('a replaced textbook asks the reader to reload', async () => {
    const app = browser();
    await flush();
    app.resolveResponse({ status: 409, ok: false });
    await flush();
    assert.match(app.element('pdfErrorBanner').textContent, /Обновите страницу/);
    assert.deepEqual(app.rendered, []);
});

test('arrow shortcuts do not hijack interactive controls or modifier keys', async () => {
    const app = browser();
    await flush();
    let prevented = false;
    app.document.activeElement = { tagName: 'SELECT' };
    app.listeners.keydown({ key: 'ArrowRight', preventDefault() { prevented = true; } });
    app.document.activeElement = null;
    app.listeners.keydown({ key: 'ArrowRight', ctrlKey: true, preventDefault() { prevented = true; } });
    assert.equal(prevented, false);
    app.resolveFirst();
    await flush();
    assert.deepEqual(app.rendered, [1]);
});

test('navigation aborts the obsolete fetch', async () => {
    const app = browser();
    await flush();
    const firstSignal = app.signals[0];
    assert.equal(firstSignal.aborted, false);
    app.window.goToPage(2);
    assert.equal(firstSignal.aborted, true);
    app.resolveFirst();
    await flush();
    assert.deepEqual(app.rendered, [2]);
});

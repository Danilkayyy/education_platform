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
    let resolveFirst, rejectFirst;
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
        INITIAL_PAGE: 1, TOTAL_PAGES: 10, setTimeout() {},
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
    const fetch = async url => {
        const number = Number(new URLSearchParams(url.split('?')[1]).get('page'));
        return number === 1 ? first : response(number);
    };
    vm.runInNewContext(source, {
        window, document, fetch, URLSearchParams, Uint8Array,
        console: { error() {} },
    });
    listeners.DOMContentLoaded();
    return { window, element, rendered, resolveFirst: () => resolveFirst(response(1)), rejectFirst };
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

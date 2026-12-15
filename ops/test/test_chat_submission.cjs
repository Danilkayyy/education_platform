const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function makeChat() {
    const listeners = {};
    const element = () => ({
        value: '', disabled: false, style: {}, classList: { contains: () => false },
        get innerHTML() { return this._html ?? String(this.textContent || ''); },
        set innerHTML(value) { this._html = value; },
        addEventListener(name, handler) { this[name] = handler; },
        appendChild() {}, getContext() { return {}; },
    });
    const elements = Object.fromEntries([
        'pdf-canvas', 'chatMessages', 'questionInput', 'sendButton', 'aiStatus',
        'aiStatusText', 'pageInfoOverlay', 'pageInput', 'pdfErrorBanner',
    ].map(id => [id, element()]));
    const document = {
        getElementById: id => elements[id] || null,
        querySelector: () => null,
        createElement: element,
        addEventListener: (name, handler) => { listeners[name] = handler; },
    };
    const messages = [];
    elements.chatMessages.appendChild = item => messages.push(item);
    let resolveRequest;
    let requests = 0;
    const fetch = () => {
        requests += 1;
        return new Promise(resolve => { resolveRequest = resolve; });
    };
    const window = { setTimeout(callback, delay) { if (delay > 0 && delay <= 4000) queueMicrotask(callback); }, TOTAL_PAGES: 0 };
    const script = fs.readFileSync(path.join(__dirname, '../../core/static/core/js/digital_textbook.js'), 'utf8');
    vm.runInNewContext(script, { document, window, fetch, console: { error() {} }, URLSearchParams });
    listeners.DOMContentLoaded();
    return {
        elements, messages,
        get requests() { return requests; },
        respond(data = { answer: 'Ответ' }) { resolveRequest({ ok: true, json: async () => data }); },
    };
}

test('Enter and repeated clicks cannot submit a second question while one is pending', async () => {
    const chat = makeChat();
    const { questionInput, sendButton } = chat.elements;
    questionInput.value = 'Что такое насос?';
    const pending = sendButton.click();
    assert.equal(chat.requests, 1);
    assert.equal(sendButton.disabled, true);
    questionInput.value = 'Что такое фильтр?';
    questionInput.keydown({ key: 'Enter', preventDefault() {} });
    sendButton.click();
    assert.equal(chat.requests, 1);
    assert.equal(questionInput.value, 'Что такое фильтр?');
    chat.respond();
    await pending;
    assert.equal(sendButton.disabled, false);
    const next = sendButton.click();
    assert.equal(chat.requests, 2);
    chat.respond();
    await next;
});

test('composition Enter does not submit', () => {
    const chat = makeChat();
    chat.elements.questionInput.value = 'Вопрос';
    chat.elements.questionInput.keydown({ key: 'Enter', isComposing: true });
    assert.equal(chat.requests, 0);
});

test('AI job polling returns the completed answer after a pending status', async () => {
    const chat = makeChat();
    chat.elements.questionInput.value = 'Что такое насос?';
    const pending = chat.elements.sendButton.click();
    chat.respond({ job_id: 'job-1' });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(chat.requests, 2);
    chat.respond({ status: 'running' });
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(chat.requests, 3);
    chat.respond({ status: 'succeeded', answer: 'Насос перемещает жидкость.' });
    await pending;
    assert.equal(chat.elements.sendButton.disabled, false);
    assert.ok(chat.messages.some(message => message.innerHTML.includes('Насос перемещает жидкость.')));
});

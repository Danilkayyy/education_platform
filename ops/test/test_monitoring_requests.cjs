const test = require('node:test');
const assert = require('node:assert/strict');
const { requestJson } = require('../../core/static/core/js/monitoring-requests.js');

test('a timed-out request rejects and clears its timer', async () => {
  let cleared = false;
  const dependencies = {
    setTimer(callback) { queueMicrotask(callback); return 42; },
    clearTimer(timer) { assert.equal(timer, 42); cleared = true; },
    fetch(url, { signal }) {
      return new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(new Error('aborted'))));
    },
  };
  await assert.rejects(requestJson('/metrics', {}, dependencies), /не ответил вовремя/);
  assert.equal(cleared, true);
});

test('successful JSON responses clear their timer', async () => {
  let cleared = false;
  const result = await requestJson('/metrics', {}, {
    setTimer() { return 7; }, clearTimer() { cleared = true; },
    fetch: async () => ({ ok: true, headers: { get: () => 'application/json' }, json: async () => ({ cpu: 3 }) }),
  });
  assert.deepEqual(result, { cpu: 3 });
  assert.equal(cleared, true);
});

test('polling pauses in hidden tabs and resumes without overlap', async () => {
  const { createPoller } = require('../../core/static/core/js/monitoring-requests.js');
  let listener, calls = 0, finish, timer;
  const document = {
    hidden: false,
    addEventListener(_, fn) { listener = fn; },
    removeEventListener() { listener = null; },
  };
  const poller = createPoller(() => { calls++; return new Promise(resolve => { finish = resolve; }); }, {
    document, setTimer(fn) { timer = fn; return 1; }, clearTimer() { timer = null; },
  });
  poller.start();
  document.hidden = true; listener();
  document.hidden = false; listener();
  assert.equal(calls, 1);
  finish();
  await new Promise(setImmediate);
  assert.equal(typeof timer, 'function');
  poller.stop();
  assert.equal(timer, null);
  assert.equal(listener, null);
});

test('missing metrics do not become zero-valued chart samples', () => {
  const { metricValue } = require('../../core/static/core/js/monitoring-requests.js');
  assert.equal(metricValue(null), null);
  assert.equal(metricValue(''), null);
  assert.equal(metricValue('NaN'), null);
  assert.equal(metricValue('0'), 0);
});

test('chart samples retain timestamps and gaps in time order', () => {
  const { chartSamples } = require('../../core/static/core/js/monitoring-requests.js');
  assert.deepEqual(chartSamples([{ time: 20, value: null }, { time: 10, value: 5 }, { value: 1 }]),
    [{ time: 10, value: 5 }, { time: 20, value: null }]);
});

test('invalid update timestamps do not break metric rendering', () => {
  const { parseTimestamp } = require('../../core/static/core/js/monitoring-requests.js');
  assert.equal(parseTimestamp('invalid'), null);
  assert.equal(parseTimestamp(null), null);
  assert.equal(parseTimestamp('2026-01-01T00:00:00Z').toISOString(), '2026-01-01T00:00:00.000Z');
});

test('cached monitoring responses do not duplicate samples', () => {
  const { appendSample } = require('../../core/static/core/js/monitoring-requests.js');
  const first = appendSample([], 1000, 20);
  assert.deepEqual(appendSample(first, 1000, 20), first);
  assert.deepEqual(appendSample(first, 2000, null), first);
});

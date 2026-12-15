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

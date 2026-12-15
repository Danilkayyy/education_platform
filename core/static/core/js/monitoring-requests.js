(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.MonitoringRequests = api;
})(typeof window !== 'undefined' ? window : null, function () {
  async function requestJson(url, options = {}, dependencies = {}) {
    const fetchImpl = dependencies.fetch || globalThis.fetch;
    const setTimer = dependencies.setTimer || ((fn, ms) => setTimeout(fn, ms));
    const clearTimer = dependencies.clearTimer || ((timer) => clearTimeout(timer));
    const controller = new AbortController();
    const timer = setTimer(() => controller.abort(), dependencies.timeoutMs || 10000);
    try {
      const response = await fetchImpl(url, {
        credentials: 'same-origin', cache: 'no-store', ...options, signal: controller.signal,
      });
      const type = response.headers.get('content-type') || '';
      if (!type.includes('application/json')) throw new Error('Ответ сервера недоступен.');
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || 'Запрос завершился ошибкой.');
      return payload;
    } catch (error) {
      if (controller.signal.aborted) throw new Error('Сервер не ответил вовремя. Повторите запрос.');
      throw error;
    } finally {
      clearTimer(timer);
    }
  }

  function createPoller(task, options = {}) {
    const doc = options.document || globalThis.document;
    const setTimer = options.setTimer || ((fn, ms) => setTimeout(fn, ms));
    const clearTimer = options.clearTimer || ((timer) => clearTimeout(timer));
    let timer = null, running = false, stopped = true;
    const run = async () => {
      timer = null;
      if (stopped || doc.hidden || running) return;
      running = true;
      try { await task(); } finally {
        running = false;
        if (!stopped && !doc.hidden) timer = setTimer(run, options.interval || 1000);
      }
    };
    const visibilityChanged = () => {
      if (timer !== null) clearTimer(timer);
      timer = null;
      if (!doc.hidden) void run();
    };
    return {
      start() {
        if (!stopped) return;
        stopped = false;
        doc.addEventListener('visibilitychange', visibilityChanged);
        void run();
      },
      stop() {
        stopped = true;
        if (timer !== null) clearTimer(timer);
        timer = null;
        doc.removeEventListener('visibilitychange', visibilityChanged);
      },
    };
  }

  function metricValue(value) {
    if (value == null || value === '') return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
  }

  function chartSamples(series) {
    return (Array.isArray(series) ? series : []).map((point) => ({
      time: point && typeof point.time === 'number' ? point.time : NaN,
      value: metricValue(point && point.value),
    })).filter((point) => Number.isFinite(point.time)).sort((a, b) => a.time - b.time);
  }

  function parseTimestamp(value) {
    if (!value) return null;
    const date = new Date(value);
    return Number.isFinite(date.getTime()) ? date : null;
  }

  function appendSample(series, time, value) {
    const samples = Array.isArray(series) ? series : [];
    const numeric = metricValue(value);
    if (numeric === null || !Number.isFinite(time) || samples.some((point) => point.time === time)) return samples;
    return [...samples.filter((point) => point.time >= time - 3600000), { time, value: numeric }].slice(-4000);
  }

  return { requestJson, createPoller, metricValue, chartSamples, parseTimestamp, appendSample };
});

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
  return { requestJson };
});

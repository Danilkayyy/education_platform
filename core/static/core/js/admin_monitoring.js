(() => {
  const page = document.querySelector('.monitoring-page');
  const chartNode = document.getElementById('monitoring-chart-data');
  if (!page || !chartNode) return;

  let chartData = {};
  let consecutiveMetricErrors = 0;
  try {
    chartData = JSON.parse(chartNode.textContent);
    if (typeof chartData === 'string') chartData = JSON.parse(chartData);
  } catch (_) { return; }

  const colors = { cpu: '#3157aa', memory: '#14835e' };
  const formatNumber = (value, digits = 0) => {
    if (value == null || value === '') return '—';
    const number = Number(value);
    return Number.isFinite(number) ? number.toFixed(digits) : '—';
  };

  const draw = (canvas, seriesName) => {
    const series = chartData[seriesName] || [];
    const ratio = window.devicePixelRatio || 1;
    const rect = canvas.getBoundingClientRect();
    const width = Math.max(320, rect.width);
    const height = Math.max(160, rect.height);
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const context = canvas.getContext('2d');
    if (!context) return;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);

    const left = 36, right = 8, top = 10, bottom = 24;
    const plotWidth = width - left - right;
    const plotHeight = height - top - bottom;
    context.font = '11px sans-serif';
    context.textBaseline = 'middle';
    context.strokeStyle = '#e5e7eb';
    context.fillStyle = '#737b88';
    [0, 50, 100].forEach((tick) => {
      const y = top + plotHeight * (1 - tick / 100);
      context.beginPath(); context.moveTo(left, y); context.lineTo(width - right, y); context.stroke();
      context.fillText(`${tick}%`, 2, y);
    });

    const values = window.MonitoringRequests.chartSamples(series);
    if (values.filter((point) => point.value !== null).length < 2) {
      context.fillText('Ожидание точек мониторинга', left + 8, top + plotHeight / 2);
      return;
    }
    context.strokeStyle = colors[seriesName] || '#3157aa';
    context.lineWidth = 2;
    context.beginPath();
    const firstTime = values[0].time;
    const duration = Math.max(1, values[values.length - 1].time - firstTime);
    let connected = false;
    values.forEach((point) => {
      if (point.value === null) { connected = false; return; }
      const x = left + plotWidth * (point.time - firstTime) / duration;
      const y = top + plotHeight * (1 - Math.max(0, Math.min(100, point.value)) / 100);
      if (connected) context.lineTo(x, y); else context.moveTo(x, y);
      connected = true;
    });
    context.stroke();
  };

  const redraw = () => document.querySelectorAll('[data-metric-chart]').forEach(
    (canvas) => draw(canvas, canvas.dataset.metricChart)
  );

  const setMonitoringError = (failed) => {
    consecutiveMetricErrors = failed ? consecutiveMetricErrors + 1 : 0;
    const error = document.getElementById('monitoring-live-error');
    if (error) error.hidden = consecutiveMetricErrors < 3;
  };

  const setMetric = (name, value) => {
    const element = document.querySelector(`[data-metric-value="${name}"]`);
    if (!element) return;
    element.textContent = value == null || value === '' ? '—' : String(value);
  };

  const renderAlerts = (alerts, available) => {
    const list = document.querySelector('[data-alerts-list]');
    const empty = document.querySelector('[data-alerts-empty]');
    if (!list || !empty) return;
    list.replaceChildren();
    if (!available) {
      empty.textContent = 'Состояние правил Prometheus сейчас недоступно.';
      empty.hidden = false;
      list.hidden = true;
      return;
    }
    if (!Array.isArray(alerts) || alerts.length === 0) {
      empty.textContent = 'Активных предупреждений нет.';
      empty.hidden = false;
      list.hidden = true;
      return;
    }

    alerts.forEach((alert) => {
      const row = document.createElement('li');
      const details = document.createElement('span');
      const title = document.createElement('b');
      title.textContent = alert.name || 'Оповещение';
      details.append(title, document.createElement('br'));
      details.append(document.createTextNode(alert.summary || ''));
      details.append(document.createElement('br'));
      const description = document.createElement('small');
      description.textContent = alert.description || '';
      details.append(description);

      const status = document.createElement('b');
      status.className = alert.severity === 'critical' ? 'is-down' : 'is-warning';
      status.textContent = `${alert.state || 'pending'} · ${alert.severity || 'warning'}`;
      row.append(details, status);
      list.append(row);
    });
    empty.hidden = true;
    list.hidden = false;
  };

  const loadTestLabels = {
    queued: 'Подготовка теста…',
    running: 'Нагрузочный тест выполняется',
    stopping: 'Остановка теста…',
    complete: 'Тест завершён',
    stopped: 'Тест остановлен',
    interrupted: 'Тест прерван',
    failed: 'Не удалось выполнить тест',
  };

  const renderLoadTest = (state) => {
    const message = document.getElementById('load-test-message');
    const results = document.getElementById('load-test-results');
    const start = document.getElementById('load-test-start');
    const stop = document.getElementById('load-test-stop');
    if (!message || !results || !start || !stop) return;

    if (!state) {
      message.textContent = 'Тест не запускался';
      results.hidden = true;
      start.disabled = false;
      stop.hidden = true;
      return;
    }

    const active = ['queued', 'running', 'stopping'].includes(state.status);
    const savedError = state.error && state.error.includes('журнале приложения')
      ? 'Во время теста произошла ошибка. Подробности доступны во вкладке «Журнал».'
      : state.error;
    message.textContent = savedError || loadTestLabels[state.status] || 'Состояние теста неизвестно';
    results.hidden = false;
    start.disabled = active;
    stop.hidden = !active || state.status === 'stopping';
    ['active_users', 'requests_total', 'requests_per_second', 'errors'].forEach((name) => {
      const value = document.querySelector(`[data-load-value="${name}"]`);
      if (value) value.textContent = formatNumber(state[name]);
    });
    ['average_latency_ms', 'p95_latency_ms'].forEach((name) => {
      const value = document.querySelector(`[data-load-value="${name}"]`);
      if (value) value.textContent = state[name] == null ? '—' : formatNumber(state[name], 1);
    });
  };

  const renderMetrics = (data) => {
    setMetric('cpu_current', data.cpu_current == null ? '—' : `${formatNumber(data.cpu_current, 1)}%`);
    setMetric('memory_current', data.memory_current == null ? '—' : `${formatNumber(data.memory_current, 1)}%`);
    setMetric('disk', data.disk == null ? '—' : `${formatNumber(data.disk, 1)}%`);
    setMetric('load_1m', formatNumber(data.load_1m, 2));
    setMetric('postgres_connections', formatNumber(data.postgres_connections));
    setMetric('redis_memory_display', data.redis_memory_display);
    setMetric('redis_clients', formatNumber(data.redis_clients));
    setMetric('ai_jobs', `${formatNumber(data.queued_ai_jobs)} / ${formatNumber(data.running_ai_jobs)}`);
    setMetric('backup_last_success', data.backup_last_success
      ? new Date(data.backup_last_success).toLocaleString()
      : 'Ещё не запускалось');

    const backup = document.getElementById('backup-status');
    if (backup) {
      backup.textContent = data.backup_status_text || 'Нет данных';
      backup.className = data.backup_healthy ? 'is-up' : 'is-down';
    }

    document.querySelectorAll('[data-target-status]').forEach((element) => {
      const online = Boolean(data.targets && data.targets[element.dataset.targetStatus]);
      element.textContent = online ? 'В сети' : 'Нет данных';
      element.className = online ? 'is-up' : 'is-down';
    });

    renderAlerts(data.alerts, data.alerts_available);
    renderLoadTest(data.load_test);
    const lastUpdated = document.getElementById('monitoring-last-updated');
    if (lastUpdated) {
      const parsed = window.MonitoringRequests.parseTimestamp(data.updated_at);
      if (parsed) {
        lastUpdated.dateTime = parsed.toISOString();
        lastUpdated.textContent = parsed.toLocaleTimeString();
      } else {
        lastUpdated.removeAttribute('datetime');
        lastUpdated.textContent = '—';
      }
    }

    const timestamp = Date.now();
    [['cpu', data.cpu_current], ['memory', data.memory_current]].forEach(([key, value]) => {
      const numeric = window.MonitoringRequests.metricValue(value);
      if (numeric === null) return;
      chartData[key] = chartData[key] || [];
      chartData[key].push({ time: timestamp, value: numeric });
      chartData[key] = chartData[key].filter((point) => point.time >= timestamp - 3600000).slice(-4000);
    });
    try { redraw(); } catch (_) { /* A chart issue must not hide live metric updates. */ }
    setMonitoringError(Boolean(data.monitoring_error));
  };

  const { requestJson } = window.MonitoringRequests;

  const post = async (url) => {
    const csrf = await requestJson(page.dataset.csrfTokenUrl);
    const token = csrf.csrfToken;
    if (!token) throw new Error('Не удалось получить защитный токен. Обновите страницу и повторите.');
    return requestJson(url, {
      method: 'POST',
      headers: { 'X-CSRFToken': token, 'Content-Type': 'application/json' },
      body: '{}',
    });
  };

  let journalFetchedAt = 0;
  let journalLoading = false;

  const renderJournal = (entries) => {
    const list = document.getElementById('monitoring-journal-list');
    const status = document.getElementById('monitoring-journal-status');
    if (!list || !status) return;
    list.replaceChildren();
    if (!Array.isArray(entries) || entries.length === 0) {
      status.textContent = 'Записей пока нет.';
      return;
    }

    entries.forEach((entry) => {
      const item = document.createElement('li');
      item.className = `monitoring-journal-entry monitoring-journal-entry--${entry.level || 'info'}`;
      const header = document.createElement('div');
      header.className = 'monitoring-journal-entry-header';
      const source = document.createElement('strong');
      source.textContent = entry.source || 'Событие';
      const time = document.createElement('time');
      const parsed = entry.timestamp ? new Date(entry.timestamp) : new Date();
      if (Number.isFinite(parsed.getTime())) time.dateTime = parsed.toISOString();
      time.textContent = Number.isFinite(parsed.getTime()) ? parsed.toLocaleString() : 'Время неизвестно';
      header.append(source, time);
      item.append(header);

      const message = document.createElement('p');
      message.textContent = entry.message || '';
      item.append(message);
      if (entry.run_id) {
        const run = document.createElement('small');
        run.textContent = `Тест #${entry.run_id}`;
        item.append(run);
      }
      list.append(item);
    });
    status.textContent = `Событий: ${entries.length}. Обновлено ${new Date().toLocaleTimeString()}.`;
  };

  const refreshJournal = async (force = false) => {
    const status = document.getElementById('monitoring-journal-status');
    if (journalLoading || (!force && Date.now() - journalFetchedAt < 5000)) return;
    journalLoading = true;
    if (status && !journalFetchedAt) status.textContent = 'Загрузка журнала…';
    try {
      const data = await requestJson(page.dataset.journalUrl);
      renderJournal(data.entries);
      journalFetchedAt = Date.now();
    } catch (_) {
      if (status) status.textContent = 'Не удалось загрузить журнал. Попробуйте обновить его ещё раз.';
    } finally {
      journalLoading = false;
    }
  };

  const monitoringTabs = [...document.querySelectorAll('[data-monitoring-tab]')];
  const monitoringPanels = {
    overview: document.getElementById('monitoring-overview'),
    journal: document.getElementById('monitoring-journal'),
  };
  monitoringTabs.forEach((tab) => tab.addEventListener('click', () => {
    const selected = tab.dataset.monitoringTab;
    monitoringTabs.forEach((candidate) => {
      candidate.setAttribute('aria-selected', String(candidate === tab));
    });
    Object.entries(monitoringPanels).forEach(([name, panel]) => {
      if (panel) panel.hidden = name !== selected;
    });
    if (selected === 'journal') refreshJournal(true);
    if (selected === 'overview') redraw();
  }));
  document.getElementById('monitoring-journal-refresh')?.addEventListener(
    'click', () => refreshJournal(true)
  );
  window.setInterval(() => {
    if (monitoringPanels.journal && !monitoringPanels.journal.hidden) refreshJournal();
  }, 5000);

  document.getElementById('load-test-start')?.addEventListener('click', async (event) => {
    const button = event.currentTarget;
    if (!window.confirm('Запустить read-only тест: до 1000 виртуальных читателей на 60 секунд? Тест создаст нагрузку на сервер.')) return;
    button.disabled = true;
    try {
      const result = await post(page.dataset.loadStartUrl);
      renderLoadTest(result.load_test);
    } catch (error) {
      const message = document.getElementById('load-test-message');
      if (message) message.textContent = error.message;
      button.disabled = false;
    }
  });

  document.getElementById('load-test-stop')?.addEventListener('click', async (event) => {
    event.currentTarget.disabled = true;
    try {
      const result = await post(page.dataset.loadStopUrl);
      renderLoadTest(result.load_test);
    } catch (error) {
      const message = document.getElementById('load-test-message');
      if (message) message.textContent = error.message;
      event.currentTarget.disabled = false;
    }
  });

  try {
    const initialLoadTest = document.getElementById('monitoring-load-test-data');
    if (initialLoadTest) renderLoadTest(JSON.parse(initialLoadTest.textContent));
  } catch (_) { /* the first metrics poll will restore the test state */ }

  try { redraw(); } catch (_) { /* The data cards can still refresh without a chart. */ }
  window.addEventListener('resize', redraw, { passive: true });

  const poller = window.MonitoringRequests.createPoller(async () => {
    try {
      const data = await requestJson(page.dataset.metricsUrl);
      renderMetrics(data);
    } catch (_) {
      setMonitoringError(true);
    }
  }, { document, interval: 1000 });
  poller.start();
})();

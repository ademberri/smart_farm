'use strict';

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];
const escapeHTML = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char],
  );
const icon = (name) => `<svg class="icon" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const labels = {
  normal: 'Normal',
  attention: 'Needs attention',
  alert: 'Alert',
  waiting: 'Waiting',
};
const scenarios = {
  normal: 'Normal',
  drought: 'Drought',
  watering: 'Watering',
  heat: 'Heat stress',
  acidic: 'Acidic soil',
};
const pages = {
  overview: {
    title: 'Your farm, in focus.',
    subtitle: 'A live look at what’s happening beneath the surface.',
    breadcrumb: 'Farm overview',
  },
  pipeline: {
    title: 'From sensor to screen.',
    subtitle: 'See Hadoop and Spark at work, one batch at a time.',
    breadcrumb: 'Data pipeline',
  },
  readings: {
    title: 'Every signal tells a story.',
    subtitle: 'Explore the observations behind your farm’s soil status.',
    breadcrumb: 'Sensor readings',
  },
};
const state = { data: null, selected: 'zone-a', view: 'overview', busy: false, initialized: false };
let toastTimeout;

function number(value, digits = 1) {
  return Number.isFinite(value)
    ? value.toLocaleString(undefined, {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      })
    : '—';
}
function count(value) {
  return Number.isFinite(value) ? value.toLocaleString() : '0';
}
function time(value, seconds = false) {
  if (!value || Number.isNaN(new Date(value).getTime())) return '—';
  return new Date(value).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    ...(seconds ? { second: '2-digit' } : {}),
  });
}
function relative(value) {
  if (!value) return 'Waiting for Spark';
  const age = Math.max(0, Math.round((Date.now() - new Date(value).getTime()) / 1000));
  return age < 5 ? 'Just updated' : age < 60 ? `${age}s ago` : `${Math.floor(age / 60)}m ago`;
}
function badge(status = 'waiting') {
  return `<span class="badge ${status}">${labels[status] || labels.waiting}</span>`;
}
function toast(message, error = false) {
  clearTimeout(toastTimeout);
  $('#toast').textContent = message;
  $('#toast').classList.toggle('error', error);
  $('#toast').hidden = false;
  toastTimeout = setTimeout(() => {
    $('#toast').hidden = true;
  }, 5500);
}

function navigate(view) {
  const target = pages[view] ? view : 'overview';
  state.view = target;
  $$('.view').forEach((section) => {
    section.hidden = section.id !== `view-${target}`;
  });
  $$('.nav-link').forEach((link) => {
    const active = link.dataset.view === target;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  $('#page-title').textContent = pages[target].title;
  $('#page-subtitle').textContent = pages[target].subtitle;
  $('#breadcrumb-page').textContent = pages[target].breadcrumb;
  document.title = `${pages[target].breadcrumb} — Fieldwise`;
  if (state.data) renderViews();
}

function initialize(config) {
  if (state.initialized) return;
  state.initialized = true;
  $('#farm-name').textContent = config.name;
  for (const [metric, rule] of Object.entries(config.rules)) {
    $(`#metric-${metric}`).closest('.metric').querySelector('.metric-range span').textContent =
      `${rule.normal_min}–${rule.normal_max}${metric === 'ph' ? '' : rule.unit}`;
  }
  const moistureRule = config.rules.moisture;
  $('.chart-footer > span:first-child').innerHTML =
    `<i class="range-swatch"></i>Demo moisture range: ${moistureRule.normal_min}–${moistureRule.normal_max}%`;
  $('#readings-zone').innerHTML =
    '<option value="all">All zones</option>' +
    config.zones
      .map(
        (zone) =>
          `<option value="${escapeHTML(zone.id)}">${escapeHTML(zone.name)} · ${escapeHTML(zone.crop)}</option>`,
      )
      .join('');
  for (const zone of config.zones) {
    const marker = $(`.map-status[data-zone="${zone.id}"]`);
    if (marker) {
      const texts = marker.parentElement.querySelectorAll('text');
      texts[0].textContent = zone.name;
      texts[1].textContent = zone.crop;
    }
  }
  $('#zone-selector').innerHTML = config.zones
    .map(
      (zone) =>
        `<button class="zone-button" data-zone="${escapeHTML(zone.id)}" aria-pressed="false" style="--zone-color:${zone.color}"><span class="zone-button-head"><i class="zone-color"></i>${escapeHTML(zone.name)}</span><span class="zone-crop">${escapeHTML(zone.crop)} · ${escapeHTML(zone.area)}</span><span class="zone-button-status">${icon('sensor')}Waiting</span></button>`,
    )
    .join('');
  $$('.zone-button').forEach((button) =>
    button.addEventListener('click', () => selectZone(button.dataset.zone)),
  );
  $('#chart-legend').innerHTML = config.zones
    .map(
      (zone) =>
        `<span style="--zone-color:${zone.color}"><i class="zone-color"></i>${escapeHTML(zone.name)}</span>`,
    )
    .join('');
  $('#rules-content').innerHTML = Object.entries(config.rules)
    .map(
      ([, rule]) =>
        `<div class="rule-row"><strong>${escapeHTML(rule.label)}</strong><div class="rule-ranges"><span>Normal<b>${rule.normal_min}–${rule.normal_max} ${escapeHTML(rule.unit)}</b></span><span>Needs attention<b>Outside normal range</b></span><span>Alert<b>Below ${rule.alert_min} / above ${rule.alert_max}</b></span></div></div>`,
    )
    .join('');
}

function selectZone(zoneId) {
  state.selected = zoneId;
  renderZones();
  renderSelected();
}

function renderStatus() {
  const { data } = state;
  const paused = data.control.paused;
  const failed = data.progress.status === 'failed';
  const offline = !data.generator.connected;
  const label = paused
    ? 'Sensors paused'
    : failed
      ? 'Spark needs attention'
      : !data.ready
        ? 'Starting pipeline'
        : data.stale
          ? 'Readings delayed'
          : offline
            ? 'Sensors offline'
            : 'Live updates';
  const live = $('#live-state');
  live.classList.toggle('stale', paused || data.stale || !data.ready);
  live.classList.toggle('offline', failed || (data.ready && offline && !paused));
  live.querySelector('span:last-child').textContent = label;
  live.title = data.ready
    ? `Latest sensor event: ${new Date(data.snapshot.latest_event_at).toLocaleString()}`
    : 'Waiting for the first HDFS file and Spark micro-batch.';
  $('#pause-button span').textContent = paused ? 'Resume sensors' : 'Pause sensors';
  $('#pause-button use').setAttribute('href', paused ? '#i-play' : '#i-pause');
  $('#mini-sensor').classList.toggle('online', data.generator.connected && !paused);
  $('#mini-hdfs').classList.toggle('online', data.hdfs.status === 'online');
  $('#mini-spark').classList.toggle('online', data.ready && !data.stale && !failed);
}

function renderMetrics() {
  const zones = state.data.snapshot.zones || [];
  for (const metric of ['moisture', 'temperature', 'ph']) {
    const values = zones.map((zone) => zone[metric]).filter(Number.isFinite);
    const average = values.length
      ? values.reduce((sum, value) => sum + value, 0) / values.length
      : null;
    $(`#metric-${metric}`).textContent = number(average);
  }
}

function renderZones() {
  const zones = state.data.snapshot.zones || [];
  $$('.zone-button').forEach((button) => {
    const zone = zones.find((row) => row.zone_id === button.dataset.zone);
    const selected = button.dataset.zone === state.selected;
    button.classList.toggle('selected', selected);
    button.setAttribute('aria-pressed', String(selected));
    const status = zone?.status || 'waiting';
    const label = button.querySelector('.zone-button-status');
    label.className = `zone-button-status ${status}`;
    label.innerHTML = `${icon(status === 'normal' ? 'check' : status === 'waiting' ? 'sensor' : 'alert')}${labels[status]}`;
  });
  $$('.map-parcel').forEach((parcel) =>
    parcel.classList.toggle('selected', parcel.dataset.zone === state.selected),
  );
  $$('.map-status').forEach((marker) => {
    const row = zones.find((zone) => zone.zone_id === marker.dataset.zone);
    marker.style.fill =
      row?.status === 'alert' ? '#bc5547' : row?.status === 'attention' ? '#bd8b46' : '#789967';
  });
  const normal = zones.filter((zone) => zone.status === 'normal').length;
  $('#zones-normal').textContent = zones.length
    ? `${normal} of 3 zones normal`
    : 'Waiting for readings';
}

function renderSelected() {
  const data = state.data;
  const config = data.config.zones.find((zone) => zone.id === state.selected);
  const row = (data.snapshot.zones || []).find((zone) => zone.zone_id === state.selected);
  $('#selected-title').innerHTML =
    `${escapeHTML(config.name)} <span>${escapeHTML(config.crop)}</span>`;
  $('#selected-area').textContent = `${config.area} · Simulated soil sensor`;
  $('#selected-letter').textContent = config.name.slice(-1);
  $('#zone-condition').innerHTML =
    `${badge(row?.status)}<p>${escapeHTML(row?.reason || 'First readings are on their way through the pipeline.')}</p>`;
  const metrics = [
    ['moisture', 'drop', 100],
    ['temperature', 'temp', 50],
    ['ph', 'ph', 14],
  ];
  $('#detail-measurements').innerHTML = metrics
    .map(([key, symbol, maximum]) => {
      const rule = data.config.rules[key];
      const value = row?.[key];
      const width = Number.isFinite(value)
        ? Math.min(100, Math.max(0, (value / maximum) * 100))
        : 0;
      return `<div class="detail-row">${icon(symbol)}<span class="detail-row-label">${escapeHTML(rule.label)}</span><strong>${number(value)} <small>${escapeHTML(rule.unit)}</small></strong><span class="mini-range" aria-hidden="true"><i style="width:${width}%"></i></span></div>`;
    })
    .join('');
  const scenario = data.control.scenarios[state.selected] || 'normal';
  $('#active-scenario').textContent = `Scenario: ${scenarios[scenario] || scenario}`;
  $$('.scenario-button').forEach((button) => {
    button.classList.toggle('active', button.dataset.action === scenario);
    button.setAttribute('aria-pressed', String(button.dataset.action === scenario));
    button.title = `${button.textContent.trim()} in ${config.name}`;
  });
}

function renderChart() {
  const { data } = state;
  const history = data.snapshot.history || [];
  if (!history.length) return;
  const duration = Number($('#chart-range').value) * 1000;
  const end = new Date(data.snapshot.latest_event_at).getTime();
  const start = end - duration;
  const width = Math.max(280, Math.round($('#chart').getBoundingClientRect().width)),
    height = 180,
    left = 34,
    right = 13,
    top = 12,
    bottom = 29;
  const plotWidth = width - left - right,
    plotHeight = height - top - bottom;
  const x = (timestamp) => left + ((new Date(timestamp).getTime() - start) / duration) * plotWidth;
  const y = (value) => top + ((100 - value) / 100) * plotHeight;
  const grid = [0, 25, 50, 75, 100]
    .map(
      (value) =>
        `<line x1="${left}" x2="${width - right}" y1="${y(value)}" y2="${y(value)}" class="chart-grid"/><text x="${left - 9}" y="${y(value) + 3}" text-anchor="end">${value}%</text>`,
    )
    .join('');
  const ticks = Array.from({ length: 5 }, (_, i) => {
    const stamp = start + (duration * i) / 4;
    const label = new Date(stamp).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
      ...(duration <= 60000 ? { second: '2-digit' } : {}),
    });
    return `<text x="${left + (plotWidth * i) / 4}" y="${height - 7}" text-anchor="${i === 0 ? 'start' : i === 4 ? 'end' : 'middle'}">${escapeHTML(label)}</text>`;
  }).join('');
  const lines = data.config.zones
    .map((zone) => {
      const points = history.filter(
        (row) => row.zone_id === zone.id && new Date(row.timestamp).getTime() >= start,
      );
      if (!points.length) return '';
      const path = points
        .map(
          (point, index) =>
            `${index ? 'L' : 'M'}${x(point.timestamp).toFixed(2)},${y(point.moisture).toFixed(2)}`,
        )
        .join(' ');
      const last = points.at(-1);
      const description = `${zone.name}: ${number(last.moisture)} percent at ${time(last.timestamp, true)}`;
      return `<path d="${path}" stroke="${zone.color}" class="chart-line"><title>${escapeHTML(description)}</title></path><circle cx="${x(last.timestamp)}" cy="${y(last.moisture)}" r="3" fill="${zone.color}" stroke="white" stroke-width="1.5"><title>${escapeHTML(description)}</title></circle>`;
    })
    .join('');
  const summary = (data.snapshot.zones || [])
    .map((zone) => `${zone.zone_id}: ${number(zone.moisture)}%`)
    .join(', ');
  const { normal_min: rangeMin, normal_max: rangeMax } = data.config.rules.moisture;
  $('#chart').innerHTML =
    `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="chart-title chart-desc"><title id="chart-title">Soil moisture over the last ${duration / 60000} ${duration === 60000 ? 'minute' : 'minutes'}</title><desc id="chart-desc">Latest readings: ${escapeHTML(summary)}. Shading indicates the demo range of ${rangeMin} to ${rangeMax} percent. Exact readings are available in the Sensor readings view.</desc><rect x="${left}" y="${y(rangeMax)}" width="${plotWidth}" height="${y(rangeMin) - y(rangeMax)}" fill="#f2f6ec"/>${grid}${ticks}${lines}</svg>`;
  $('#chart-updated').textContent = relative(data.snapshot.processed_at);
}

function renderObservations() {
  const { data } = state;
  const zones = data.snapshot.zones || [];
  if (!zones.length) return;
  const zoneConfig = (id) => data.config.zones.find((zone) => zone.id === id);
  const events = (data.snapshot.alerts || []).slice(-3).reverse();
  const observations = events.length
    ? events.map((event) => ({
        status: event.status,
        title: `${zoneConfig(event.zone_id)?.name} · ${labels[event.status]}`,
        text: event.message,
        timestamp: event.timestamp,
      }))
    : zones.map((zone) => ({
        status: zone.status,
        title: `${zoneConfig(zone.zone_id)?.name} is ${zone.status === 'normal' ? 'within range' : labels[zone.status].toLowerCase()}`,
        text:
          zone.status === 'normal'
            ? `${number(zone.moisture)}% moisture · ${number(zone.temperature)}°C · ${number(zone.ph)} pH`
            : zone.reason,
        timestamp: zone.timestamp,
      }));
  $('#observations').innerHTML = observations
    .map(
      (item) =>
        `<article class="observation"><div class="observation-icon ${item.status}">${icon(item.status === 'normal' ? 'check' : 'alert')}</div><div><h3>${escapeHTML(item.title)}</h3><p>${escapeHTML(item.text)}</p><time datetime="${escapeHTML(item.timestamp)}">${escapeHTML(relative(item.timestamp))}</time></div></article>`,
    )
    .join('');
}

function bytes(value) {
  if (!Number.isFinite(value)) return '—';
  if (value < 1024) return `${value} B`;
  return value < 1024 ** 2 ? `${number(value / 1024, 1)} KB` : `${number(value / 1024 ** 2, 1)} MB`;
}

function renderPipeline() {
  const { data } = state;
  const generator = data.generator,
    progress = data.progress;
  const sensorState = !generator.connected
    ? 'Waiting'
    : data.control.paused
      ? 'Paused'
      : generator.error
        ? 'Retrying upload'
        : 'Running';
  const sparkState =
    progress.status === 'failed'
      ? 'Failed'
      : !data.ready
        ? 'Starting'
        : data.control.paused
          ? 'Idle'
          : data.stale
            ? 'Delayed'
            : 'Processing';
  const stages = [
    {
      icon: 'sensor',
      name: 'Simulated sensors',
      state: sensorState,
      online: generator.connected && !generator.error && !data.control.paused,
      text: `Three zones, one reading every ${generator.sample_interval || 1}s per zone.`,
      value: count(generator.records_generated),
      unit: 'readings generated',
    },
    {
      icon: 'server',
      name: 'Hadoop HDFS',
      state: data.hdfs.status === 'online' ? 'Connected' : 'Waiting',
      online: data.hdfs.status === 'online',
      text: `Closed JSON files, published every ${generator.batch_interval || 5} seconds.`,
      value: count(data.hdfs.files),
      unit: 'raw files in HDFS',
    },
    {
      icon: 'spark',
      name: 'Apache Spark',
      state: sparkState,
      online: data.ready && !data.stale && progress.status !== 'failed',
      text: 'Event-time windows turn readings into soil insights.',
      value: count(progress.records_processed),
      unit: 'input records processed',
    },
    {
      icon: 'grid',
      name: 'Your dashboard',
      state: data.ready ? (data.stale ? 'Last known data' : 'Updated') : 'Waiting',
      online: data.ready && !data.stale,
      text: 'Processed soil values, zone status, and trends.',
      value: `${(data.snapshot.zones || []).length} / 3`,
      unit: 'zones with processed results',
    },
  ];
  $('#pipeline-stages').innerHTML = stages
    .map(
      (stage) =>
        `<article class="stage"><div class="stage-top">${icon(stage.icon)}<span class="stage-state ${stage.online ? 'online' : ''}"><i></i>${stage.state}</span></div><h3>${stage.name}</h3><p>${escapeHTML(stage.text)}</p><div class="stage-counter">${stage.value}<small>${stage.unit}</small></div></article>`,
    )
    .join('');
  const stats = [
    ['Data stored', bytes(data.hdfs.bytes), 'Raw sensor JSON in HDFS'],
    ['Completed batches', count(progress.batches_processed), 'Batches with input records'],
    [
      'Last batch duration',
      progress.batch_duration_ms ? `${number(progress.batch_duration_ms / 1000, 2)}s` : '—',
      'Reported by Spark',
    ],
    ['Input rate', `${number(progress.input_rows_per_second || 0)} /s`, 'Reported by Spark'],
  ];
  $('#pipeline-stats').innerHTML = stats
    .map(
      ([label, value, description]) =>
        `<article class="pipeline-stat"><span>${label}</span><strong>${value}</strong><small>${description}</small></article>`,
    )
    .join('');
  const details = [
    ['Storage engine', 'Hadoop HDFS 3.4.2'],
    ['Processing engine', 'Spark 3.5.8 · Structured Streaming'],
    ['Execution mode', 'local[2] · single machine'],
    ['Rolling window', '60 seconds · 5-second slide'],
    ['Late-data tolerance', '2-minute event-time watermark'],
    ['Raw data path', '/farm/raw/*.json'],
    ['Checkpoint path', '/farm/checkpoints/soil-v1'],
    ['Last sensor event', time(data.snapshot.latest_event_at, true)],
    ['Last processed batch', data.snapshot.batch_id ?? '—'],
    ['HDFS state', data.hdfs.error || 'Connected'],
  ];
  if (generator.error) details.push(['Sensor upload error', generator.error]);
  if (progress.error) details.push(['Spark error', progress.error]);
  $('#technical-details').innerHTML = details
    .map(([label, value]) => `<div><dt>${label}</dt><dd>${escapeHTML(value)}</dd></div>`)
    .join('');
  $('#hdfs-link').href = `http://${location.hostname}:${data.service_ports?.hdfs || 9870}`;
  $('#spark-link').href = `http://${location.hostname}:${data.service_ports?.spark || 4040}`;
}

function renderReadings() {
  const { data } = state;
  const zoneFilter = $('#readings-zone').value,
    statusFilter = $('#readings-status').value;
  const rows = [...(data.snapshot.history || [])]
    .reverse()
    .filter(
      (row) =>
        (zoneFilter === 'all' || row.zone_id === zoneFilter) &&
        (statusFilter === 'all' || row.status === statusFilter),
    );
  $('#readings-count').textContent =
    `${rows.length} observation${rows.length === 1 ? '' : 's'}${rows.length > 150 ? ' · showing latest 150' : ''}`;
  $('#readings-body').innerHTML = rows.length
    ? rows
        .slice(0, 150)
        .map((row) => {
          const zone = data.config.zones.find((item) => item.id === row.zone_id);
          return `<tr><td><time datetime="${escapeHTML(row.timestamp)}" title="${escapeHTML(new Date(row.timestamp).toLocaleString())}">${time(row.timestamp, true)}</time></td><td style="--zone-color:${zone.color}"><i class="zone-color"></i>${escapeHTML(zone.name)}</td><td>${number(row.moisture)}%</td><td>${number(row.temperature)}°C</td><td>${number(row.ph, 2)}</td><td>${number(row.avg_moisture)}%</td><td>${badge(row.status)}</td></tr>`;
        })
        .join('')
    : `<tr><td colspan="7" class="table-empty">${data.ready ? 'No observations match these filters.' : 'Waiting for Spark to process the first sensor batch.'}</td></tr>`;
}

function renderViews() {
  if (state.view === 'overview') {
    renderMetrics();
    renderZones();
    renderSelected();
    renderChart();
    renderObservations();
  } else if (state.view === 'pipeline') renderPipeline();
  else renderReadings();
}

async function fetchDashboard() {
  try {
    const response = await fetch('/api/dashboard', {
      cache: 'no-store',
      signal: AbortSignal.timeout(9000),
    });
    if (!response.ok) throw new Error(`Dashboard API returned ${response.status}`);
    state.data = await response.json();
    initialize(state.data.config);
    $('#connection-error').hidden = true;
    renderStatus();
    renderViews();
  } catch (error) {
    $('#connection-error').hidden = false;
    $('#live-state').classList.add('offline');
    $('#live-state span:last-child').textContent = 'API disconnected';
  }
}

async function control(action) {
  if (state.busy || !state.data) return;
  state.busy = true;
  const buttons = [$('#pause-button'), $('#reset-scenario'), ...$$('.scenario-button')];
  buttons.forEach((button) => {
    button.disabled = true;
  });
  try {
    const response = await fetch('/api/control', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, zone_id: state.selected }),
      signal: AbortSignal.timeout(8000),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || 'The scenario could not be updated.');
    state.data.control = result.control;
    renderStatus();
    renderViews();
    const zone = state.data.config.zones.find((item) => item.id === state.selected);
    toast(
      action === 'pause'
        ? 'Sensors paused. Spark will finish any queued readings.'
        : action === 'resume'
          ? 'Sensors resumed. Fresh readings are on their way.'
          : `${zone.name}: ${scenarios[action].toLowerCase()} started. Allow 5–20s for processed readings.`,
    );
  } catch (error) {
    toast(error.message || 'Could not reach the API. Please try again.', true);
  } finally {
    state.busy = false;
    buttons.forEach((button) => {
      button.disabled = false;
    });
  }
}

$('#today').textContent = new Date().toLocaleDateString(undefined, {
  day: 'numeric',
  month: 'short',
  year: 'numeric',
});
window.addEventListener('hashchange', () => navigate(location.hash.slice(1)));
$$('[data-navigate]').forEach((button) =>
  button.addEventListener('click', () => {
    location.hash = button.dataset.navigate;
    window.scrollTo({ top: 0 });
  }),
);
$('#pause-button').addEventListener('click', () =>
  control(state.data?.control.paused ? 'resume' : 'pause'),
);
$$('.scenario-button').forEach((button) =>
  button.addEventListener('click', () => control(button.dataset.action)),
);
$('#reset-scenario').addEventListener('click', () => control('normal'));
$('#chart-range').addEventListener('change', () => {
  if (state.data) renderChart();
});
$('#readings-zone').addEventListener('change', () => {
  if (state.data) renderReadings();
});
$('#readings-status').addEventListener('change', () => {
  if (state.data) renderReadings();
});
$('#rules-button').addEventListener('click', () => $('#rules-dialog').showModal());
$('#topbar-rules').addEventListener('click', () => $('#rules-dialog').showModal());
$('#close-rules').addEventListener('click', () => $('#rules-dialog').close());
$('#rules-dialog').addEventListener('click', (event) => {
  if (event.target === $('#rules-dialog')) {
    const rect = event.target.getBoundingClientRect();
    if (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    )
      event.target.close();
  }
});
navigate(location.hash.slice(1));
async function poll() {
  await fetchDashboard();
  setTimeout(poll, 2000);
}
poll();

const FLOOR = 20;
const SECOND = 1000;
const HOUR = 3600;
export const HISTORY_REFRESH_MS = 60 * SECOND;

export function historyBars(points, hours, now) {
  const count = hours === 24 ? 48 : 60;
  const start = now - hours * HOUR;
  const step = hours * HOUR / count;
  const bars = Array(count).fill(null);
  for (const [stamp, percent, trend] of points) {
    if (stamp < start || stamp > now) continue;
    const index = Math.min(count - 1, Math.floor((stamp - start) / step));
    bars[index] = { percent, charging: trend === 'charging' || bars[index]?.charging === true };
  }
  return bars;
}

export function useToday(points, level, now = Date.now() / SECOND, floor = FLOOR) {
  const midnight = new Date(now * SECOND);
  midnight.setHours(0, 0, 0, 0);
  const start = midnight.getTime() / SECOND;
  let duration = 0, drain = 0;
  for (let i = 1; i < points.length; i++) {
    const [before, previous, priorTrend] = points[i - 1];
    const [after, current, trend, continuous] = points[i];
    if (before < start || after > now || !continuous || priorTrend !== 'in_use' || trend !== 'in_use') continue;
    duration += after - before;
    drain += previous - current;
  }
  if (duration < HOUR / 2 || drain < 2) return null;
  const rate = drain * HOUR / duration;
  const hours = Number.isFinite(level) && level >= 0 && level <= 100 ? Math.max(0, level - floor) / rate : null;
  return { rate, hours };
}

export function paintBatteryHistory(root, points, now = Date.now() / SECOND,
  { floor = FLOOR, chargingLegend = ' · Green line = charging estimate' } = {}) {
  const document = root.ownerDocument;
  const views = document.createElement('div');
  views.className = 'battery-history-views';
  for (const [hours, label] of [[24, '24 h'], [240, '10 days']]) {
    const panel = document.createElement('div');
    const heading = document.createElement('b');
    heading.textContent = label;
    const chart = document.createElement('div');
    chart.className = 'battery-history-plot';
    const bars = historyBars(points ?? [], hours, now);
    chart.style.setProperty('--bins', bars.length);
    const readings = bars.filter(Boolean);
    const activity = readings.filter(bar => bar.charging).length;
    chart.setAttribute('role', 'img');
    const summary = readings.length
      ? `Most recent ${readings.at(-1).percent}%. ${readings.length} intervals with readings, ${activity} with inferred charging.`
      : points === null ? 'History unavailable.' : 'No readings yet.';
    chart.setAttribute('aria-label', `Battery history, last ${label}. ${summary} Floor ${floor}%.`);
    for (const bar of bars) {
      const cell = document.createElement('span');
      if (bar) {
        cell.className = 'battery-history-bar';
        cell.style.setProperty('--level', `${bar.percent}%`);
        cell.dataset.charging = bar.charging;
        cell.title = `${bar.percent}%${bar.charging ? ' · inferred charging in interval' : ''}`;
      }
      chart.append(cell);
    }
    const marker = document.createElement('span');
    marker.className = 'battery-history-floor';
    marker.style.setProperty('--floor', `${floor}%`);
    chart.append(marker);
    if (!readings.length) {
      const placeholder = document.createElement('span');
      placeholder.className = 'battery-history-empty';
      placeholder.textContent = points === null ? 'Unavailable' : 'No readings';
      chart.append(placeholder);
    }
    panel.append(heading, chart);
    views.append(panel);
  }
  const legend = document.createElement('small');
  legend.className = 'battery-history-legend';
  legend.textContent = `${floor}% floor${chargingLegend}`;
  root.replaceChildren(views, legend);
}

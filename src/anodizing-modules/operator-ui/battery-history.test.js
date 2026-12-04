import { JSDOM } from 'jsdom';
import { expect, it } from 'vitest';
import { historyBars, paintBatteryHistory, useToday } from '../app/anodizing_web/agv_assets/battery-history.mjs';

const midnight = new Date(2026, 11, 1).getTime() / 1000;
const now = midnight + 8 * 3600;

it('plots 24 hours and 10 days with gaps and inferred charging', () => {
  const points = [
    [now - 3 * 86400, 57, 'steady', false],
    [now - 900, 61, 'charging', false],
    [now, 64, 'steady', true],
  ];
  expect(historyBars(points, 24, now)).toHaveLength(48);
  expect(historyBars(points, 24, now).filter(Boolean)).toEqual([{ percent: 64, charging: true }]);
  expect(historyBars(points, 240, now).filter(Boolean)).toHaveLength(2);
  const root = new JSDOM('<div></div>').window.document.querySelector('div');
  paintBatteryHistory(root, points, now);
  expect(root.querySelectorAll('.battery-history-plot')).toHaveLength(2);
  expect(root.querySelectorAll('.battery-history-floor')).toHaveLength(2);
  expect(root.querySelectorAll('[data-charging="true"]')).toHaveLength(2);
  expect(root.textContent).toContain('10 days');
  expect(root.querySelector('.battery-history-legend').textContent).toBe('20% floor · Green line = charging estimate');
});

it('estimates today’s drain only across continuous in-use readings', () => {
  const use = Array.from({ length: 7 }, (_, index) => [now - 1800 + 300 * index, 78 - index, 'in_use', index > 0]);
  const points = [[midnight - 300, 100, 'in_use', true], [now - 2100, 99, 'in_use', false], ...use];
  expect(useToday(points, 72, now)).toEqual({ rate: 12, hours: 52 / 12 });
  expect(useToday(points, 72, now, 26)).toEqual({ rate: 12, hours: 46 / 12 });
  expect(useToday(points, null, now)).toEqual({ rate: 12, hours: null });
  expect(useToday(points, 15, now)).toEqual({ rate: 12, hours: 0 });
  use[3][3] = false;
  expect(useToday(points, 72, now)).toBeNull();
  use[3][3] = true;
  use[4][2] = 'charging';
  expect(useToday(points, 72, now)).toBeNull();
});

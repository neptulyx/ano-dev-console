import { JSDOM } from 'jsdom';
import { expect, it } from 'vitest';
import { indicatorModels, obstacleReported, paintMeter, paintStations, stationStrip, stopReason } from '../app/anodizing_web/agv_assets/indicators.mjs';

const state = {
  feedback_active_limit_s: 3, feedback_idle_limit_s: 5,
  owner: 'dev-console', lease_limit_s: 10, lease_remaining_s: 9.6,
  arm_confirmation_limit_s: 1800, arm_confirmation_remaining_s: 900, battery_floor: 20,
};
const report = {
  stopped: true, actual_speed_m_h: 0, current_station: 8, target_station: 11,
  max_stations: 17, set_speed_m_h: 858, battery_percent: 38, obstacle_input: 0xcc,
};
const models = (values, age, elapsed = 0, sample = report) =>
  indicatorModels(values, sample, age, elapsed);

it('drains the same age bar from fresh feedback through stale and unknown readings', () => {
  const root = new JSDOM('<span></span>').window.document.querySelector('span');
  paintMeter(root, models(state, 0).data);
  const mark = root.querySelector('.agv-meter-mark');
  expect(mark.style.getPropertyValue('--fill')).toBe('100%');
  paintMeter(root, models(state, 1).data);
  expect(mark.dataset.tone).toBe('green');
  expect(mark.style.getPropertyValue('--fill')).toBe('80%');
  expect(root.textContent).toBe('1 s ago');
  paintMeter(root, models({ ...state, feedback_idle_limit_s: 10 }, 6.4).data);
  expect(mark.dataset.tone).toBe('amber');
  expect(mark.style.getPropertyValue('--fill')).toBe('36%');
  paintMeter(root, models({ ...state, armed: true }, 3.2).data);
  expect(mark.dataset.tone).toBe('red');
  expect(mark.style.getPropertyValue('--fill')).toBe('0%');
  paintMeter(root, models(state, null).data);
  expect(root.firstElementChild).toBe(mark);
  expect(mark.dataset.tone).toBe('unknown');
  expect(mark.style.getPropertyValue('--fill')).toBe('0%');
});

it('drains the lease against the live lease limit and keeps a bar when it is absent', () => {
  const root = new JSDOM('<span></span>').window.document.querySelector('span');
  for (const [age, tone, fill] of [[0, 'green', '100%'], [.4, 'green', '96%'], [2, 'green', '80%'], [6, 'amber', '40%'],
    [10, 'red', '0%'], [null, 'unknown', '0%']]) {
    paintMeter(root, models({ ...state, lease_remaining_s: age == null ? null : 10 - age }, 0).lease);
    expect(root.firstElementChild.dataset.tone).toBe(tone);
    expect(root.firstElementChild.style.getPropertyValue('--fill')).toBe(fill);
  }
});

it.each([
  [18, 20, 'red'],
  [18, undefined, 'red'],
  [18, 18, 'green'],
  [20, 20, 'green'],
])('sets the battery tone for %s%% at floor %s', (charge, floor, tone) => {
  expect(models({ ...state, battery_floor: floor }, 0, 0, { ...report, battery_percent: charge }).battery)
    .toMatchObject({ label: charge + ' %', tone, floor: (floor ?? 20) / 100 });
});

it('ages lease and trip time locally and marks the configured battery floor', () => {
  const result = models({
    ...state, trip: { crossed: 2, total: 8, elapsed_s: 40, cap_s: 150, no_progress_s: 19, watchdog_s: 24 },
  }, 1, 3);
  expect(result.lease).toMatchObject({ tone: 'green', label: '7 s left' });
  expect(result.lease.ratio).toBeCloseTo(6.6 / 10);
  expect(result.trip.label).toContain('2 / 8 stations');
  expect(result.trip.label).toContain('43 / 150 s');
  expect(result.progress).toMatchObject({ tone: 'amber', label: '22 / 24 s since marker' });
  expect(result.trip.ratio).toBeCloseTo(107 / 150);
  expect(result.progress.ratio).toBeCloseTo(2 / 24);
  expect(result.arm).toMatchObject({ label: '897 s left' });
  expect(result.arm.ratio).toBeCloseTo(897 / 1800);
  expect(result.battery).toMatchObject({ floor: .2, ratio: .38 });
});

it('fits a list Arm in the meter and counts the last two minutes in seconds', () => {
  const list = { ...state, transfer_progress: 'taki-dev · transfer 1 of 3 · running', arm_confirmation_limit_s: 14400 };
  expect(models({ ...list, arm_confirmation_remaining_s: 14397 }, 0).arm.label).toBe('240 min');
  expect(models({ ...list, arm_confirmation_remaining_s: 119 }, 0).arm.label).toBe('119 s left');
});

it('empties each countdown at its limit without changing warning thresholds', () => {
  const trip = { crossed: 0, total: 3, elapsed_s: 0, cap_s: 40, no_progress_s: 0, watchdog_s: 20 };
  const fresh = models({ ...state, lease_remaining_s: 10, trip }, 0);
  const expired = models({ ...state, lease_remaining_s: 10, trip }, 5, 40);
  for (const name of ['data', 'lease', 'trip', 'progress']) {
    expect(fresh[name]).toMatchObject({ tone: 'green', ratio: 1 });
    expect(expired[name]).toMatchObject({ tone: 'red', ratio: 0 });
  }
  const boundary = models({ ...state, lease_remaining_s: 8.5, trip }, 1.5);
  expect(boundary.data.tone).toBe('green');
  expect(models({ ...state, owner: null }, 0).lease).toBeNull();
  expect(boundary.lease.tone).toBe('green');
  expect(models({ ...state, trip: { ...trip, elapsed_s: 30, no_progress_s: 14 } }, 0).trip.tone).toBe('green');
  expect(models({ ...state, trip: { ...trip, elapsed_s: 30, no_progress_s: 14 } }, 0).progress.tone).toBe('green');
});

it('marks only configured turn segments and describes slowing from live speed', () => {
  const moving = { ...report, stopped: false, station_arrival: false, actual_speed_m_h: -450 };
  expect(stationStrip(moving, [[8, 9], [10, 11]])).toMatchObject({ turn: [8, 9], slowing: true });
  expect(stationStrip({ ...moving, current_station: 9 }, [[8, 9], [10, 11]]).turn).toBeNull();
  expect(stationStrip({ ...moving, stopped: true }, [[8, 9]]).turn).toBeNull();
});

it('keeps the learned stations and turn labels while clearing old highlights', () => {
  const root = new JSDOM('<div></div>').window.document.querySelector('div');
  paintStations(root, stationStrip({ ...report, max_stations: 10 }, [[8, 9], [10, 11]]));
  expect(root.children).toHaveLength(11);
  expect(root.querySelector('[data-current]').textContent).toBe('8');
  expect(root.querySelector('[data-target]').title).toContain('Target station 11');
  const turns = () => [...root.querySelectorAll('.agv-turn')].map(mark => mark.title);
  expect(turns()).toEqual(['Track turn between stations 8 and 9', 'Track turn between stations 10 and 11']);
  paintStations(root, null);
  expect(root.children).toHaveLength(11);
  expect(root.querySelector('[data-current], [data-target]')).toBeNull();
  expect(turns()).toHaveLength(2);
});

it('shows obstacle flags and the trigger station without treating 0xcc as an input assertion', () => {
  expect(obstacleReported({ ...report, roller_center_blocked: true,
    roller_left_blocked: true, roller_right_blocked: true })).toBe(false);
  expect(obstacleReported({ ...report, obstacle_input: 1 })).toBe(true);
  expect(obstacleReported({ ...report, obstacle_stop: true })).toBe(true);
  expect(stopReason({ code: 'agv_obstacle', station: 8 })).toBe('AGV obstacle at station 8');
  expect(stopReason({ code: 'no_arrival' })).toBe('No arrival in time');
});

it('identifies the expired timer in Stop messages', () => {
  expect(stopReason({ code: 'controller_lease_expired' })).toBe('Lease expired');
  expect(stopReason({ code: 'module_heartbeat_expired' })).toBe('No signal from the module');
});

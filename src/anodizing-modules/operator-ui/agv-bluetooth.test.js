// @vitest-environment jsdom
import { selectOption } from './test-select';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import OpenVue from 'openvue/config';
import AgvBluetooth from './AgvBluetooth.vue';

let app;
beforeEach(() => vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} })));
afterEach(() => { app?.unmount(); vi.unstubAllGlobals(); });

async function openWithCachedStatus(station) {
  document.head.innerHTML = '<meta name="module-token" content="fixture">';
  vi.stubGlobal('fetch', vi.fn(async (path, options) => {
    expect(options.method).toBeUndefined();
    expect(path).toBe('/api/agv-bluetooth');
    return { ok: true, json: async () => ({ max_stations: station }) };
  }));
  app = mount(AgvBluetooth, { attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
}

it.each([false, true])('shows the cached wired report with stale=%s', async stale => {
  await openWithCachedStatus({
    value: 1, current_station: 2, observed_at: '2026-11-26T14:45:06.123', stale,
  });
  expect(app.text()).toContain(
    `The AGV reports 1 learned leg: stations 1 to 2. It ${stale ? 'was' : 'is'} at station 2 (read 14:45:06).`);
  expect(app.text().includes('Last known.')).toBe(stale);
});

it('shows how to get a station count when wired status is absent', async () => {
  await openWithCachedStatus(null);
  expect(app.text()).toContain('Station count unknown. Check the AGV cable. Wait for a new AGV report.');
});

it('explains how to read the stored route over Bluetooth', async () => {
  await openWithCachedStatus(null);
  expect(app.text()).toContain('Press Connect. Press Read settings to see the stored route.');
  expect(app.text()).toContain('Bluetooth shows the records. Use the wired link to see the station numbers.');
  expect(app.text()).toContain('The Bluetooth Stop has no test result. Use the wired link for motion and Stop.');
});

it('reports BMS unavailable when the settings read succeeds but the BMS times out', async () => {
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
    const action = options.body && JSON.parse(options.body).action;
    return { ok: true, json: async () => ({ configured: true, connected: Boolean(action),
      active: Boolean(action), ...(action === 'read' ? { battery_bms: null } : {}) }) };
  }));
  app = mount(AgvBluetooth, { attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  await app.get('[data-ui="agv.bluetooth.connect"]').trigger('click');
  await flushPromises();
  await app.get('[data-ui="agv.bluetooth.read"]').trigger('click');
  await flushPromises();
  expect(app.text()).toContain('No battery report.');
  expect(app.text()).not.toContain('Bluetooth read complete');
});

it('reviews old and new values before a confirmed write and closes the session', async () => {
  document.head.innerHTML = '<meta name="module-token" content="fixture">';
  const sent = [];
  let connected = false;
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
    const body = options.body && JSON.parse(options.body);
    if (body) sent.push(body);
    if (body?.action === 'connect') connected = true;
    if (body?.action === 'disconnect') connected = false;
    return { ok: true, json: async () => ({ connected, active: connected, busy: false, configured: true,
      blocked: null, undo: null, max_stations: null,
      fields: [{ field: 'A7', name: 'Send 485 regularly', meaning: 'Example', value: 0, raw: '00 00', writable: true, minimum: 0, maximum: 1 }] }) };
  }));
  app = mount(AgvBluetooth, { attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  const click = async text => {
    await app.findAll('button').find(button => button.text().trim() === text).trigger('click');
    await flushPromises();
  };
  await click('Connect');
  await click('Read settings');
  await selectOption(app, '#bluetooth-field', 'A7 · Send 485 regularly');
  const value = app.get('#bluetooth-value');
  await value.setValue('2');
  expect(value.attributes('aria-invalid')).toBe('true');
  expect(value.attributes('aria-describedby')).toContain('bluetooth-value-error');
  expect(app.get('#bluetooth-value-error').text()).toContain('between 0 and 1');
  expect(app.get('[data-ui="agv.bluetooth.reviewwrite"]').element.disabled).toBe(true);
  await value.setValue('1');
  expect(app.find('#bluetooth-value-error').exists()).toBe(false);
  await click('Review write');
  expect(app.text()).toMatch(/0/);
  expect(app.text()).toMatch(/1/);
  expect(sent.some(body => body.action === 'write')).toBe(false);
  await click('Confirm write');
  expect(sent.find(body => body.action === 'write')).toMatchObject({ field: 'A7', old: 0, value: 1, confirmed: true });
  await click('Disconnect');
  expect(sent.at(-1).action).toBe('disconnect');
});

it('requires review and confirmation to erase the route and displays the read-back', async () => {
  document.head.innerHTML = '<meta name="module-token" content="fixture">';
  const sent = [];
  let active = false;
  let counts = [2, 1];
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
    const body = options.body && JSON.parse(options.body);
    if (body) sent.push(body);
    if (body?.action === 'connect') active = true;
    if (body?.action === 'clear') counts = [0, 0];
    return { ok: true, json: async () => ({ configured: true, connected: active, active, fields: [],
      route: { counts },
      clear_review: body?.action === 'review-clear' ? { token: 'fixture', before: counts } : null,
      clear_result: body?.action === 'clear' ? { before: [2, 1], after: counts } : null,
    }) };
  }));
  app = mount(AgvBluetooth, { attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  const click = async selector => {
    await app.get(`[data-ui="agv.bluetooth.${selector}"]`).trigger('click');
    await flushPromises();
  };
  await click('connect');
  await app.setProps({ readOnly: true });
  expect(app.get('[data-ui="agv.bluetooth.reviewclear"]').element.disabled).toBe(true);
  await app.setProps({ readOnly: false });
  await click('reviewclear');
  expect(app.text()).toContain('There is no undo.');
  await app.setProps({ readOnly: true });
  expect(app.find('[data-ui="agv.bluetooth.confirm"]').exists()).toBe(false);
  await app.setProps({ readOnly: false });
  expect(app.text()).toContain('Outbound 2 · Return 1');
  expect(sent.some(body => body.action === 'clear')).toBe(false);
  await click('cancel');
  expect(sent.some(body => body.action === 'clear')).toBe(false);
  await click('reviewclear');
  await click('confirm');
  expect(sent.at(-1)).toMatchObject({ action: 'clear', token: 'fixture', confirmed: true });
  expect(app.text()).toContain('After clear: Outbound 0 · Return 0');
  expect(app.text()).toContain('green button');
});

it('shows why an action was refused and what to do next', async () => {
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => options.body
    ? { ok: false, status: 400, json: async () => ({ error: 'future_ble_code', code: 'future_ble_code',
      message: 'Reason reported: future_ble_code.', hint: 'Check the log.' }) }
    : { ok: true, json: async () => ({ configured: true, active: false }) }));
  app = mount(AgvBluetooth, { attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  await app.get('[data-ui="agv.bluetooth.connect"]').trigger('click');
  await flushPromises();
  expect(app.get('[role="alert"]').text()).toContain(
    'Connect Bluetooth refused. Reason reported: future_ble_code. Check the log.');
});

it.each([true, false])('allows only a lower linked speed with Dev mode %s', async devMode => {
  const sent = [];
  const fields = [
    { field: '7D', name: 'Main drive speed setpoint', value: 900, writable: true, minimum: 500, maximum: 1500 },
    { field: 'A7', name: 'Send 485 regularly', value: 1, writable: true, minimum: 0, maximum: 1 },
  ];
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
    const body = options.body && JSON.parse(options.body);
    if (body) sent.push(body);
    return { ok: true, json: async () => ({ configured: true, connected: Boolean(body), linked_speed: true,
      fields, blocked: 'Settings writes are available through Wired only on this installation.', route: { counts: [1, 0] } }) };
  }));
  app = mount(AgvBluetooth, { props: { wiredOnly: true, devMode }, attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  await app.get('[data-ui="agv.bluetooth.connect"]').trigger('click');
  await flushPromises();
  await selectOption(app, '#bluetooth-field', '7D · Main drive speed setpoint');
  expect(app.find('[data-ui="agv.bluetooth.reviewundo"]').exists()).toBe(false);
  expect(app.find('[data-ui="agv.bluetooth.reviewclear"]').exists()).toBe(false);
  const value = app.get('#bluetooth-value');
  const review = app.get('[data-ui="agv.bluetooth.reviewwrite"]');
  await value.setValue(901);
  expect(review.element.disabled).toBe(true);
  await value.setValue(500);
  await app.get('form[data-ui="agv.bluetooth.write"]').trigger('submit');
  if (!devMode) await app.get('[data-ui="agv.bluetooth.confirm"]').trigger('click');
  await flushPromises();
  expect(sent.at(-1)).toMatchObject({ action: 'write', field: '7D', old: 900, value: 500, confirmed: true });
});

it('requires an operator at the e-stop before requesting read-only speed recovery', async () => {
  const sent = [];
  let connected = false;
  vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
    const body = options.body && JSON.parse(options.body);
    if (body) sent.push(body);
    if (body?.action === 'connect') connected = true;
    return { ok: true, json: async () => ({
      configured: true, connected, active: connected, linked_speed: true,
      linked_speed_recovery_id: body?.action === 'recover' ? null : 'example-maintenance',
    }) };
  }));
  app = mount(AgvBluetooth, { props: { wiredOnly: true }, attachTo: document.body, global: { plugins: [OpenVue] } });
  await flushPromises();
  await app.get('[data-ui="agv.bluetooth.connect"]').trigger('click');
  await flushPromises();
  const recover = app.get('[data-ui="agv.bluetooth.recover"]');
  expect(recover.element.disabled).toBe(true);
  await app.get('#bluetooth-recovery-operator').setValue('example-operator');
  expect(recover.element.disabled).toBe(false);
  expect(sent.some(body => body.action === 'recover')).toBe(false);
  await recover.trigger('click');
  await flushPromises();
  expect(sent.at(-1)).toEqual({
    action: 'recover', session: expect.any(String), request_id: 'example-maintenance',
    operator: 'example-operator', confirmed: true,
  });
  expect(app.text()).toContain('Bluetooth and wired speed verified.');
});

it('keeps Read available during a heartbeat', async () => {
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  try {
    let pending = false;
    vi.stubGlobal('fetch', vi.fn(async (_path, options) => {
      const action = options.body && JSON.parse(options.body).action;
      if (action === 'heartbeat') { pending = true; return new Promise(() => {}); }
      return { ok: true, json: async () => ({ configured: true, connected: !!action, active: !!action }) };
    }));
    app = mount(AgvBluetooth, { global: { plugins: [OpenVue] } });
    await flushPromises();
    await app.get('[data-ui="agv.bluetooth.connect"]').trigger('click');
    await flushPromises();
    await vi.advanceTimersByTimeAsync(4000);
    expect(pending).toBe(true);
    expect(app.get('[data-ui="agv.bluetooth.read"]').element.disabled).toBe(false);
  } finally { vi.useRealTimers(); }
});

it('keeps the reported cause in the AGV advice', async () => {
  const { guidance } = await import('./agvFeedback');
  expect(guidance(null, 'Cannot read /work/routes/tanks.json')).toBe('Cannot read /work/routes/tanks.json');
  expect(guidance({ message: 'Cause: route_not_loaded.', hint: 'Check the log.' })).toBe('Cause: route_not_loaded. Check the log.');
  expect(guidance(null, 'Check station 4.')).toBe('Check station 4.');
});

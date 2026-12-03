import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
import { expect, it, vi } from 'vitest';

const code = readFileSync(new URL('../app/anodizing_web/web/operator-auth.js', import.meta.url), 'utf8');

it.each(['/calibration', '/teaching', '/pick-place'])('sends Stop from %s without enrollment', async path => {
  const dom = new JSDOM(`<meta name="module-token" content="">
    <button id="gateway-stop">AGV and robot Stop (software)</button>
    <output id="gateway-stop-status"></output>`, { url: 'http://dev.localhost' + path, runScripts: 'outside-only' });
  const { window } = dom;
  const send = vi.fn(async () => ({ ok: true, json: async () => ({ stop_unconfirmed: true }) }));
  window.fetch = send;
  window.eval(code);
  await new Promise(resolve => window.document.addEventListener('DOMContentLoaded', resolve, { once: true }));
  window.document.getElementById('gateway-stop').click();
  await vi.waitFor(() => expect(window.document.getElementById('gateway-stop-status').textContent)
    .toBe('Stop is unconfirmed. Use the physical e-stops if necessary.'));
  const [[url, request]] = send.mock.calls;
  expect(url).toBe('/api/agv');
  expect(request.headers).toEqual({ 'Content-Type': 'application/json' });
  expect(JSON.parse(request.body)).toMatchObject({ action: 'send', command: 'stop' });
  dom.window.close();
});

it.each([
  [[0, 1], [false, true]],
  [[1, 0], [false, true]],
  [[0, 1], [true, false]],
  [[1, 0], [true, false]],
])('displays only the latest Stop reply in order %j with unconfirmed flags %j', async (order, unconfirmed) => {
  const dom = new JSDOM('<meta name="module-token" content=""><button id="gateway-stop"></button>' +
    '<output id="gateway-stop-status"></output>', { url: 'http://dev.localhost/calibration', runScripts: 'outside-only' });
  const { window } = dom;
  const replies = [];
  window.fetch = vi.fn(() => new Promise(resolve => replies.push(resolve)));
  const waiting = 'Wait for the Stop reply.';
  const confirmed = 'Stop requested. Check the AGV and the robot.';
  const warning = 'Stop is unconfirmed. Use the physical e-stops if necessary.';
  try {
    window.eval(code);
    const { document } = window;
    await new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));
    const stop = document.getElementById('gateway-stop');
    const status = document.getElementById('gateway-stop-status');
    stop.click();
    stop.click();
    expect(replies).toHaveLength(2);
    let expected = waiting;
    for (const index of order) {
      replies[index]({ ok: true, json: async () => ({ stop_unconfirmed: unconfirmed[index] }) });
      await new Promise(resolve => setImmediate(resolve));
      if (index === 1) expected = unconfirmed[index] ? warning : confirmed;
      expect(status.textContent).toBe(expected);
    }
  } finally {
    dom.window.close();
  }
});

it.each(['/teaching', '/calibration#/teaching'])('keeps, records, or clears the tank in a Teaching capture from %s', async path => {
  const dom = new JSDOM('<button id="gateway-stop"></button><main id="app"></main>', {
    url: 'http://dev.localhost' + path, runScripts: 'outside-only',
  });
  const { window } = dom;
  const { document } = window;
  window.Response = Response;
  const native = vi.fn(async path => new Response(JSON.stringify(
    path === '/api/teacher-defaults' ? { tanks: ['Tank02'] } : {})));
  window.fetch = native;
  try {
    window.eval(code);
    await new Promise(resolve => document.addEventListener('DOMContentLoaded', resolve, { once: true }));
    await window.fetch('/api/teacher-defaults');
    document.getElementById('app').innerHTML = '<div><button data-ui="teaching.reference.capture"></button></div>';
    await vi.waitFor(() => expect(document.getElementById('teaching-capture-tank')).toBeTruthy());
    const choice = document.getElementById('teaching-capture-tank');
    const number = document.getElementById('teaching-capture-tank-number');
    const send = action => window.fetch('/api/teaching', { method: 'POST', body: JSON.stringify({ action }) });
    const selectedTanks = [];
    for (const [value, tank] of [['', undefined], ['Tank02', 'Tank02'], ['clear', null], ['number', 17]]) {
      choice.value = value;
      choice.dispatchEvent(new window.Event('change'));
      number.value = '17';
      await send('capture');
      expect(JSON.parse(native.mock.lastCall[1].body)).toEqual(
        tank === undefined ? { action: 'capture' } : { action: 'capture', tank });
      selectedTanks.push(choice.value);
    }
    choice.value = 'number';
    choice.dispatchEvent(new window.Event('change'));
    number.value = '100';
    const count = native.mock.calls.length;
    expect((await send('capture')).status).toBe(400);
    expect(native.mock.calls).toHaveLength(count);
    await send('configure');
    expect(JSON.parse(native.mock.lastCall[1].body)).toEqual({ action: 'configure' });
    expect(selectedTanks).toEqual(['', '', '', '']);
    expect(choice.value).toBe('number');
  } finally {
    dom.window.close();
  }
});

it('sends browser enrollment with the collision editor scene request', async () => {
  const dom = new JSDOM('', { url: 'http://dev.localhost/preview/tool-envelope.html?view=calibration', runScripts: 'outside-only' });
  const { window } = dom;
  const native = vi.fn();
  window.fetch = native;
  window.sessionStorage.setItem('anodizing.operator.enrollment', 'fixture-enrollment');
  try {
    window.eval(code);
    const body = JSON.stringify({ action: 'scene-read', request_id: 'test-scene' });
    await window.fetch('/api/calibration', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
    const [[url, request]] = native.mock.calls;
    expect(url).toBe('/api/calibration');
    expect(request.headers.get('X-Operator-Enrollment')).toBe('fixture-enrollment');
    expect(request.headers.get('Content-Type')).toBe('application/json');
    expect(request.body).toBe(body);
  } finally {
    dom.window.close();
  }
});

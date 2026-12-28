// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import './api';
import './stationTransport';
import { request, requestBytes, requestDownload } from '@station/api';
import { armed, setArm, resetArm } from '@station/operatorArm';

afterEach(() => {
  resetArm();
  localStorage.clear();
  vi.unstubAllGlobals();
});

it('uses one enrollment for a heartbeat, a preview and a download', async () => {
  document.head.innerHTML = '<meta name="module-token" content="fixture">';
  localStorage.setItem('anodizing.operator.enrollment', 'fixture-enrollment');
  const send = vi.fn(async () => new Response('{}'));
  vi.stubGlobal('fetch', send);
  await request('/api/teacher-control', { action: 'heartbeat', job_id: 'fixture' }, 2000, true);
  const bytes = await requestBytes('/preview/model');
  const file = await requestDownload('/api/download?id=fixture');
  expect(bytes.byteLength).toBe(2);
  expect(file.size).toBe(2);
  expect(send.mock.calls.map(([path]) => path)).toEqual([
    '/station3/api/teacher-control', '/station3/preview/model', '/station3/api/download?id=fixture',
  ]);
  expect(send.mock.calls[0][1]).toMatchObject({ method: 'POST', keepalive: true });
  for (const [, options] of send.mock.calls) {
    expect(options.redirect).toBe('error');
    expect(options.headers.get('X-Operator-Enrollment')).toBe('fixture-enrollment');
    expect(options.headers.has('X-Module-Token')).toBe(false);
  }
});

it('disarms on a refused station request without a local retry', async () => {
  const send = vi.fn(async () => new Response('{"error":"Expired"}', { status: 403 }));
  vi.stubGlobal('fetch', send);
  setArm(true);
  await expect(request('/api/status')).rejects.toMatchObject({ status: 403 });
  expect(armed.value).toBe(false);
  expect(send).toHaveBeenCalledTimes(1);
  expect(send.mock.calls[0][0]).toBe('/station3/api/status');
});

it('disarms on a lost preview link without replay', async () => {
  const send = vi.fn(async () => new Response('{}', { status: 503 }));
  vi.stubGlobal('fetch', send);
  setArm(true);
  await expect(requestBytes('/preview/ur10e-model.json')).rejects.toThrow();
  expect(armed.value).toBe(false);
  expect(send).toHaveBeenCalledTimes(1);
});

it('keeps the Teaching Stop enrollment when another tab enrolls before it loads settings', async () => {
  const key = 'anodizing.operator.enrollment';
  const send = vi.fn(async () => Response.json({}));
  vi.stubGlobal('fetch', send);
  localStorage.setItem(key, 'fixture-first');
  await request('/api/settings');
  localStorage.setItem(key, 'fixture-second');
  await request('/api/teacher-control', { action: 'stop', job_id: 'fixture' }, 2000, true);
  const [path, options] = send.mock.calls[1];
  expect(path).toBe('/station3/api/teacher-control');
  expect(options.keepalive).toBe(true);
  expect(options.headers.get('X-Operator-Enrollment')).toBe('fixture-first');
  expect(localStorage.getItem(key)).toBe('fixture-second');
});

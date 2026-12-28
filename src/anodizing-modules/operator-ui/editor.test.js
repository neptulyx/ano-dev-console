// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';
import { webcrypto } from 'node:crypto';
import { requestDownload } from '@station/api';
import './stationTransport';

afterEach(() => vi.unstubAllGlobals());

it('loads both saved images and exports as enrolled station blobs', async () => {
  const send = vi.fn(async () => new Response('fixture'));
  vi.stubGlobal('operatorFetch', send);
  for (const path of ['/api/teacher-snapshot?project=a%2Fb', '/api/teacher-file?job=fixture-job&name=result']) {
    const blob = await requestDownload(path);
    const reader = new FileReader();
    const text = new Promise(resolve => { reader.onload = () => resolve(reader.result); });
    reader.readAsText(blob);
    expect(await text).toBe('fixture');
    expect(send).toHaveBeenCalledWith('/station3' + path, expect.objectContaining({ redirect: 'error' }));
  }
});

it('checks the IPC model against the scene and sends editor requests through enrollment', async () => {
  vi.stubGlobal('crypto', webcrypto);
  const hash = '44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a';
  const send = vi.fn(async path => Response.json(path.endsWith('example.json') ? { model_sha256: hash } : {}));
  vi.stubGlobal('operatorFetch', send);
  const { editorModel, editorFetch } = await import('./editorTransport');
  expect((await editorModel()).UR_MODEL_SHA256).toBe(hash);
  const body = JSON.stringify({ action: 'scene-read', request_id: 'fixture-id' });
  await editorFetch('/api/calibration', { method: 'POST', body });
  expect(send.mock.calls.map(([path]) => path)).toEqual([
    '/station3/preview/ur10e-model.json', '/station3/preview/collision-scene.example.json',
    '/station3/api/calibration',
  ]);
  expect(send.mock.calls[2][1]).toMatchObject({ method: 'POST', body, redirect: 'error' });
  send.mockImplementation(async () => Response.json({}));
  await expect(editorModel()).rejects.toThrow();
});

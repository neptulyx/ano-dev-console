export function editorFetch(path, { method, body } = {}) {
  return window.operatorFetch('/station3' + path, {
    method, body, headers: body ? { 'Content-Type': 'application/json' } : {},
    cache: 'no-store', redirect: 'error', signal: AbortSignal.timeout(8000),
  });
}

export async function editorModel() {
  const [model, scene] = await Promise.all([
    editorFetch('/preview/ur10e-model.json'), editorFetch('/preview/collision-scene.example.json'),
  ]);
  if (!model.ok || !scene.ok) throw Error('Model unavailable.');
  const bytes = await model.arrayBuffer();
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  const hash = Array.from(digest, byte => byte.toString(16).padStart(2, '0')).join('');
  const example = await scene.json();
  if (example.model_sha256 !== hash) throw Error('The model does not match the scene.');
  return { UR10E_MODEL: JSON.parse(new TextDecoder().decode(bytes)),
    UR_MODEL_SHA256: hash, DEFAULT_COLLISION_SCENE: example };
}

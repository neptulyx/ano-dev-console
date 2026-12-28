import { ref } from 'vue';
import { disarm } from '@station/operatorArm';
import { request, setStationTransport } from '@station/api';

export const stationUnavailable = ref(false);

function lostLink() {
  stationUnavailable.value = true;
  disarm();
}

// The station service is separate from the console's local module adapter.
setStationTransport(async (path, options) => {
  let response;
  try {
    response = await window.operatorFetch('/station3' + path, { ...options, redirect: 'error' });
  } catch (error) {
    lostLink();
    throw error;
  }
  if (response.status === 403 || response.status >= 500) lostLink();
  else if (response.ok && ['/api/status', '/api/settings'].includes(path)) stationUnavailable.value = false;
  if (response.ok && ['/api/teacher-control', '/api/calibration-control', '/api/manual-control'].includes(path)
      && options.body && JSON.parse(options.body).action === 'stop'
      && (await response.clone().json()).stop_unconfirmed === true) {
    return new Response(response.body, { status: 409, headers: response.headers });
  }
  return response;
});

// Standalone pages read these IPC index flags from the document at mount.
export async function loadStationSettings() {
  const { simulation_enabled, tank_transfer_configured } = await request('/api/settings', null, 3000);
  if (typeof simulation_enabled !== 'boolean' || typeof tank_transfer_configured !== 'boolean') {
    throw Error('Station settings are unavailable.');
  }
  return () => {
    const flags = [['module-simulation', simulation_enabled], ['transfer-gateway', tank_transfer_configured]];
    const tags = flags.map(([name, enabled]) => {
      const tag = document.createElement('meta');
      tag.name = name;
      tag.content = enabled ? 'on' : 'off';
      tag.dataset.station = '';
      return tag;
    });
    document.head.prepend(...tags);
    return () => tags.forEach(tag => tag.remove());
  };
}

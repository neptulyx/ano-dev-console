(() => {
  const storageKey = 'anodizing.operator.enrollment';
  const modulePage = ['/calibration', '/teaching', '/pick-place'].includes(location.pathname);
  const editorPage = location.pathname === '/preview/tool-envelope.html';
  const nativeFetch = modulePage || editorPage ? window.fetch.bind(window) : (...args) => fetch(...args);
  let stationEnrollment;
  window.operatorFetch = async (path, options = {}) => {
    let enrollment;
    try {
      enrollment = localStorage.getItem(storageKey);
      if (enrollment && Number(enrollment.split('.')[0]) * 1000 <= Date.now()) {
        localStorage.removeItem(storageKey);
        enrollment = null;
      }
    } catch {}
    const station = typeof path === 'string' && path.startsWith('/station3/');
    if (!enrollment || (stationEnrollment && Number(stationEnrollment.split('.')[0]) * 1000 <= Date.now())) {
      stationEnrollment = null;
    }
    // Keep this tab's station token usable for Stop when another tab enrolls.
    if (station && stationEnrollment && path !== '/station3/api/settings') enrollment = stationEnrollment;
    if (enrollment && new URL(path, location.href).origin === location.origin) {
      const headers = new Headers(options.headers);
      headers.set('X-Operator-Enrollment', enrollment);
      const response = await nativeFetch(path, { ...options, headers, redirect: 'error' });
      if (path === '/station3/api/settings' && response.ok) stationEnrollment = enrollment;
      if (station && response.status === 403 && stationEnrollment === enrollment) stationEnrollment = null;
      if (path === '/api/operator-auth') {
        try {
          const auth = response.ok ? await response.clone().json() : null;
          if ((response.status === 403 || (auth?.required === true && auth.authorized === false)) &&
              localStorage.getItem(storageKey) === enrollment) {
            stationEnrollment = null;
            localStorage.removeItem(storageKey);
          }
        } catch {}
      }
      return response;
    }
    return nativeFetch(path, options);
  };

  if (editorPage) window.fetch = window.operatorFetch;

  if (modulePage) {
    const jobStopPaths = ['/api/calibration-control', '/api/teacher-control', '/api/manual-control'];
    const captureSelector = '[data-ui="teaching.reference.capture"]';
    let review, escapeStop, tankChoice, tankNumber;
    let latestStop = 0;
    let tanks = [];

    function showTankOptions() {
      if (!tankChoice) return;
      const selected = tankChoice.value;
      tankChoice.replaceChildren(new Option('Keep the saved tank', ''), new Option('Clear the saved tank', 'clear'),
        ...tanks.map(tank => new Option(tank, tank)), new Option('Enter a tank number', 'number'));
      tankChoice.value = [...tankChoice.options].some(option => option.value === selected) ? selected : '';
      tankNumber.parentElement.hidden = tankChoice.value !== 'number';
    }

    window.fetch = async (path, options) => {
      const url = new URL(path, location.href);
      const sameOrigin = url.origin === location.origin;
      const post = sameOrigin && options?.method === 'POST';
      const jobStop = post && jobStopPaths.includes(url.pathname) && JSON.parse(options.body).action === 'stop';
      if (jobStop && escapeStop) {
        const confirmed = await escapeStop;
        return Response.json({ stop_unconfirmed: !confirmed }, { status: confirmed ? 200 : 409 });
      }
      let tankCapture = false;
      if (post && (review || tankChoice) &&
          ['/api/teaching', '/api/manual-pick-place'].includes(url.pathname)) {
        const body = JSON.parse(options.body);
        tankCapture = url.pathname === '/api/teaching' && body.action === 'capture' && Boolean(tankChoice);
        if (tankCapture && tankChoice.value) {
          const choice = tankChoice.value;
          const number = tankNumber.valueAsNumber;
          if (choice === 'number' && (!Number.isInteger(number) || number < 1 || number > 99)) {
            return Response.json({ error: 'Enter a tank number from 1 to 99.' }, { status: 400 });
          }
          body.tank = choice === 'clear' ? null : choice === 'number' ? number : choice;
        }
        options = { ...options, body: JSON.stringify({ ...review, ...body }) };
      }
      const response = await window.operatorFetch(path, options);
      if (tankCapture && response.ok) {
        tankChoice.value = '';
        tankNumber.value = '';
        tankNumber.parentElement.hidden = true;
      }
      if (sameOrigin && url.pathname === '/api/status') {
        review = response.ok ? (await response.clone().json()).gateway_review : null;
      }
      if (sameOrigin && url.pathname === '/api/teacher-defaults' && response.ok) {
        const defaults = await response.clone().json();
        tanks = (defaults.tanks ?? []).filter(tank => /^Tank(?:0[1-9]|[1-9][0-9])$/.test(tank));
        showTankOptions();
      }
      // The pinned module shows its Stop warning when the request fails.
      if (jobStop && response.ok && (await response.clone().json()).stop_unconfirmed === true) {
        return new Response(response.body, { status: 409, headers: response.headers });
      }
      return response;
    };

    async function gatewayStop() {
      const request = ++latestStop;
      review = null;
      const status = document.getElementById('gateway-stop-status');
      const headers = { 'Content-Type': 'application/json' };
      const token = document.querySelector('meta[name="module-token"]').content;
      if (token) headers['X-Module-Token'] = token;
      status.textContent = 'Wait for the Stop reply.';
      try {
        const response = await window.operatorFetch('/api/agv', {
          method: 'POST', headers, keepalive: true, signal: AbortSignal.timeout(8000),
          body: JSON.stringify({ action: 'send', command: 'stop', request_id: crypto.randomUUID() }),
        });
        if (!response.ok || (await response.json()).stop_unconfirmed !== false) throw new Error();
        if (request === latestStop) status.textContent = 'Stop requested. Check the AGV and the robot.';
        return true;
      } catch {
        if (request === latestStop) status.textContent = 'Stop is unconfirmed. Use the physical e-stops if necessary.';
        return false;
      }
    }

    window.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !document.getElementById('gateway-stop')) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.repeat) return;
      escapeStop = gatewayStop();
      try {
        // Keep the pinned page's Stop feedback and approval reset for active jobs.
        for (const button of document.querySelectorAll('[data-ui="calibration.service.stop"]')) button.click();
      } finally {
        escapeStop = null;
      }
    }, true);

    document.addEventListener('DOMContentLoaded', () => {
      const button = document.getElementById('gateway-stop');
      button?.addEventListener('click', gatewayStop);
      const app = document.getElementById('app');
      if (!app) return;
      if (document.querySelector('nav a[href="/operator-key"]')) {
        app.addEventListener('click', event => {
          const link = event.target.closest?.('[data-ui="calibration.scene.open"]');
          if (link) link.target = '_self';
        }, true);
      }
      if (!button) return;

      const controls = document.createElement('div');
      controls.className = 'field-row';
      controls.innerHTML = '<label>Tank for this capture <select id="teaching-capture-tank"></select></label>' +
        '<label hidden>Tank number (1–99) <input id="teaching-capture-tank-number" type="number" min="1" max="99" step="1"></label>';
      [tankChoice, tankNumber] = controls.querySelectorAll('select, input');
      tankChoice.addEventListener('change', () => { tankNumber.parentElement.hidden = tankChoice.value !== 'number'; });
      showTankOptions();
      function mountTankControls() {
        if (controls.isConnected) return;
        document.querySelector(captureSelector)?.parentElement.before(controls);
      }
      mountTankControls();
      new MutationObserver(mountTankControls).observe(app, { childList: true, subtree: true });
    });
  }

  const form = document.getElementById('operator-enrollment');
  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const status = document.getElementById('enrollment-status');
    const body = new URLSearchParams(new FormData(form));
    form.reset();
    try {
      const response = await fetch('/operator-key', { method: 'POST', body, redirect: 'error' });
      const result = await response.json();
      if (!response.ok) {
        status.textContent = result.error;
        return;
      }
      localStorage.setItem(storageKey, result.enrollment);
      const tab = /^#\/(calibration|teaching|pick-place)$/.test(location.hash) ? location.hash : '';
      location.replace('/dev/' + tab);
    } catch {
      status.textContent = 'Sign in failed. Check the connection and browser settings. Enter the key again. Press Sign in.';
    }
  });
})();

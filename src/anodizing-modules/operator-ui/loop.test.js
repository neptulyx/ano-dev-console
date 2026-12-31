// @vitest-environment jsdom
import { beforeEach, expect, it, vi } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import { reactive } from 'vue';
import OpenVue from 'openvue/config';
import { request } from '@station/api';
import { armed, setArm } from '@station/operatorArm';
import PickLoop from './PickLoop.vue';

vi.mock('@station/api', () => ({ request: vi.fn(async () => ({ projects: [{project:'A',station:2,tank:1,camera_mount:'body',arm_camera_enabled:true},{project:'B',station:3,tank:2},{project:'C'}],
  scenes: ['scene.json', '/data/collision/gripper.json'].map(path => ({ name: path, path, usable: true, part: 'tool', obstacles_count: 0 })) })) }));

beforeEach(() => localStorage.clear());

it('shows the interrupted job after reload and binds Continue to the saved parameters', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const params = { project: 'Left', place_project: 'Right', station_a: 2, station_b: 3, tank_a: 5, tank_b: 6, transfers: 3, final_approach_mm: 50, contact_force_n: 23, contact_extra_mm: 4 };
  const job = { job_id: 'last', state: 'done', outcome: 'failed', result: { reason: 'Travel fault' },
    checkpoint: { loop: { source: 'B', target: 'A', step: 'station', completed: 1, reply: 'Tight', item_state: 'unknown',
      contact: { operation: 'PICK', reason: 'limit', height_mm: -4 } } } };
  const agv = reactive({ state: { pick_place_loop: { params, job }, job_gateway: true, loop_available: true,
    owner: 'dev-console-robot', module_lease_id: 'review', module_arm_enrolled: true, stop_unconfirmed: true },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  for (const text of ['Left', 'Right', 'Tank 6', 'Station 3', 'Travel fault', 'Tight', '1/3', 'unknown', 'limit · -4 mm']) expect(wrapper.text()).toContain(text);
  const button = () => wrapper.get('[data-ui="loop.continue"]');
  expect(button().element.disabled).toBe(true);
  Object.assign(agv.state, { stop_unconfirmed: false, latest_job_id: 'travel', latest_work_id: 'last' });
  await flushPromises();
  await button().trigger('click');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).toContain('Final approach 50 mm');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).not.toContain('Smooth moves');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).toContain('23 N');
  await wrapper.get('#module-arm-operator').setValue('operator');
  await wrapper.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post).toHaveBeenCalledTimes(1);
  const body = agv.post.mock.calls[0][0];
  expect(body.module_attestation.loop.tanks_clear_equipment_off).toBe(true);
  expect(body.module_attestation.loop.params).toEqual({ ...params, continue_from: 'last' });
  expect(body.module_attestation.loop.job_id).not.toBe('last');
  wrapper.unmount();
});

it.each([1, 2, 3])('reviews %i transfers and cancels a stale review', async count => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  await wrapper.get('[data-ui="agv.owner.robot"]').trigger('click');
  expect(agv.post).toHaveBeenCalledWith({ action: 'claim_owner', owner: 'dev-console-robot' }, 'job-owner-robot');
  Object.assign(agv.state, { owner: 'dev-console-robot', module_lease_id: 'current' });
  const start = () => wrapper.get('[data-ui="loop.start"]');
  const choices = wrapper.findAllComponents({name:'ProjectChoice'});
  choices[0].vm.$emit('choose','A');
  choices[1].vm.$emit('choose','C');
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await wrapper.get('[data-ui="loop.transfers"]').setValue(String(count));
  expect(start().element.disabled).toBe(true);
  choices[1].vm.$emit('choose','B');
  await flushPromises(); expect(wrapper.text()).toContain('Body camera then arm camera');
  agv.state.armed = true;
  await flushPromises();
  expect(start().element.disabled).toBe(true);
  agv.state.armed = false;
  await flushPromises();
  await start().trigger('click');
  expect(wrapper.text()).toContain("The tanks are clear. The equipment is off for this run.");
  expect(wrapper.find('#module-arm-operator').exists()).toBe(true);
  agv.haltRevision = 1;
  await flushPromises();
  expect(wrapper.find('#module-arm-operator').exists()).toBe(false);
  await start().trigger('click');
  expect(wrapper.text()).toContain("The tanks are clear. The equipment is off for this run.");
  await wrapper.get('#module-arm-operator').setValue('operator');
  await wrapper.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls[1][0].module_attestation.loop.params).toMatchObject({
    project:'A', place_project:'B', station_a:2, station_b:3, tank_a:1, tank_b:2, transfers:count,
    collision_scene:'scene.json', joint_speed_deg_s:3, speed_mm_s:10, tcp_confirmed:true,
  });
  wrapper.unmount();
});

it('does not send a tool box file that is deleted', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'dev-console-robot', module_lease_id: 'current' },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const w = mount(PickLoop, { props: { agv, draft: { A: 'A', B: 'B', scene: '/data/collision/deleted.json' } }, global: { plugins: [OpenVue] } });
  await flushPromises();
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  w.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await flushPromises();
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(false);
  w.unmount();
});

it('uses the tool box and the AGV boxes that the operator selects', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const row = (name, more) => ({ name, path: `/data/collision/${name}.json`, usable: true, obstacles_count: 2, part: 'tool', ...more });
  const rows = [row('gripper'), row('other', { path: '/data/collision/agv/other.json', part: 'agv' })];
  const both = row('gripper+other', { parts: ['gripper', 'other'], attached: [{ name: 'tool', weight_kg: 2, size_mm: [390, 80, 100] },
    { name: 'item_test', weight_kg: 1.5, size_mm: [100, 50, 60] }, { name: 'item_production', height_mm: 0, size_mm: [390, 80, 600] }] });
  const sent = [], usual = request.getMockImplementation();
  let list = rows;
  request.mockImplementation(async (path, body) => {
    if (path === '/api/calibration/scenes') return { scenes: list };
    if (path !== '/api/calibration') return usual(path, body);
    sent.push(body); list = [...rows, both];
    return { id: body.request_id, state: 'done', result: { path: both.path } };
  });
  const agv = reactive({ state: { loop_available: false, arm_force: { now: 6, highest: 40 } }, feedback: vi.fn(), post: vi.fn() });
  const draft = { scene: '/data/collision/before the rename.json' };  // The Config page corrects only the saved choice.
  localStorage.setItem('ano-loop-setup', JSON.stringify({ scene: rows[0].path }));
  const w = mount(PickLoop, { props: { agv, draft }, global: { plugins: [OpenVue] } });
  await flushPromises();
  // An older tool box file can bring its own AGV boxes.
  expect(['tool', 'agv'].map(name => w.get(`[data-ui="boxes.${name}"]`).text())).toEqual(['gripper', '2 boxes in Tool box']);
  w.getComponent('[data-ui="boxes.agv"]').vm.$emit('update:modelValue', 'other');
  await flushPromises();
  expect(sent).toMatchObject([{ action: 'scene', pair: [rows[0].path, rows[1].path] }]);
  expect(draft.scene).toBe(both.path);
  expect(['tool', 'agv'].map(name => w.get(`[data-ui="boxes.${name}"]`).text())).toEqual(['gripper', 'other · 2 boxes']);
  expect(w.get('[data-ui="loop.item"]').text()).toBe('All item boxes');
  expect(w.text()).toContain('Tool 2 kg · Heaviest rack 1.5 kg');
  w.getComponent('[data-ui="loop.item"]').vm.$emit('update:modelValue', 'item_production');
  await flushPromises();
  expect(w.get('[data-ui="loop.item"]').text()).toBe('Production · 390 × 80 mm');
  expect(w.text()).toContain('No rack weight · Tool only');
  expect(w.get('[data-ui="loop.height"]').element.value).toBe('0');
  expect(w.get('[data-ui="loop.force"]').text()).toContain('Force 6 N, highest 40 N');
  request.mockImplementation(usual);
  w.unmount();
});

it('sends one PICK or one PLACE at one tank only to an IPC that knows it', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'dev-console-robot', module_lease_id: 'current' },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const draft = { A: 'A', B: 'B', only: 'PLACE', scene: 'scene.json', transfers: '3' };
  const w = mount(PickLoop, { props: { agv, draft }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const start = () => w.get('[data-ui="loop.start"]');
  expect(w.find('[data-ui="loop.action"]').exists()).toBe(false);
  expect(start().text()).toBe('Go to station 2, then start the loop');
  agv.state.executor_health = { single_step: true };
  await flushPromises();
  expect(start().text()).toBe('Go to station 2, then PLACE only if the gripper holds the item');
  const travel = () => w.get('[data-ui="loop.travel"]');
  expect(travel().element.disabled).toBe(true);
  Object.assign(agv.freshReport, { station_arrival: true, current_station: 1 });
  await flushPromises();
  expect(travel().element.disabled).toBe(false);
  await travel().trigger('click');
  expect(w.text()).not.toContain('The tanks are clear.');
  await w.get('#module-arm-operator').setValue('operator');
  await w.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop).not.toHaveProperty('tanks_clear_equipment_off');
  expect(Object.keys(agv.post.mock.calls.at(-1)[0].module_attestation.loop.params).sort()).toEqual(['collision_scene', 'item_height_mm', 'joint_bounds_rad', 'joint_bounds_source',
    'joint_speed_deg_s', 'pose', 'project', 'speed_mm_s', 'station', 'workspace_max_m', 'workspace_min_m']);
  agv.freshReport.paused = true;
  await flushPromises();
  // A paused AGV cannot move. The arm can still leave the tank.
  expect([start().element.disabled, travel().element.disabled, w.text().includes('Select Stations & move')]).toEqual([true, false, true]);
  agv.armReason = 'Pause active. Select the AGV page and verify the remembered target before arming.';
  await flushPromises();
  expect(travel().element.disabled).toBe(false);
  agv.armReason = '';
  const grip = name => w.get(`[data-ui="loop.gripper"][data-ui-key="${name}"]`);
  expect([grip('open').text(), grip('close').text()]).toEqual(['Open gripper', 'Close gripper']);
  await grip('open').trigger('click');
  await w.get('#module-arm-operator').setValue('operator');
  await w.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop.params).toMatchObject({ pose: 'open', station: 1 });
  agv.freshReport.paused = false;
  agv.freshReport.current_station = 2;
  await flushPromises();
  expect(start().text()).toBe('PLACE only if the gripper holds the item');
  expect(w.get('h2').text()).toBe('Single PLACE');
  await start().trigger('click');
  expect(w.text()).not.toContain('The tanks are clear.');
  await w.get('#module-arm-operator').setValue('operator');
  await w.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop).not.toHaveProperty('tanks_clear_equipment_off');
  const marked = () => w.findAll('[data-ui="loop.action"] button').filter(b => b.attributes('aria-pressed') === 'true').map(b => b.text());
  expect(marked()).toEqual(['Single PLACE']);
  w.getComponent('[data-ui="loop.action"]').vm.$emit('update:modelValue', 'LOOP');
  await flushPromises();
  expect([marked(), w.get('h2').text(), start().text()]).toEqual([['Loop'], 'Pick/place loop', 'Start']);
  w.getComponent('[data-ui="loop.action"]').vm.$emit('update:modelValue', 'PLACE');
  await flushPromises();
  expect(w.text()).not.toMatch(/loop.*tank|Project A|Transfers/);
  expect(w.find('[data-ui="loop.transfers"]').exists()).toBe(false);
  w.getComponent('[data-ui="loop.action"]').vm.$emit('update:modelValue', 'PICK');
  await flushPromises();
  expect(start().text()).toBe('PICK only if the gripper is empty');
  await start().trigger('click');
  await w.get('#module-arm-operator').setValue('operator');
  await w.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop.params).toMatchObject({
    only: 'PICK', transfers: 1, project: 'A', place_project: 'A', station_a: 2, station_b: 2, tank_a: 1, tank_b: 1 });
  // Continue is only for the action that the page shows, and only if the IPC knows it.
  const interrupted = extra => ({ job_id: 'j', params: { project: 'A', place_project: 'A', ...extra },
    job: { job_id: 'j', outcome: 'stopped', checkpoint: { loop: { step: 'pick' } } } });
  const shown = async (extra, single_step = true) => {
    Object.assign(agv.state, { latest_job_id: 'j', pick_place_loop: interrupted(extra), executor_health: { single_step } });
    await flushPromises();
    return w.find('[data-ui="loop.continue"]').exists();
  };
  expect([await shown({ only: 'PICK' }), await shown({}), await shown({ only: 'PICK' }, false)]).toEqual([true, false, false]);
  w.unmount();
});

it('restores drafts and requires current projects and valid bounds after Retry', async () => {
  vi.stubGlobal("matchMedia", () => ({matches:false,addEventListener(){},removeEventListener(){}}));
  const agv = {state:{loop_available:true,job_gateway:true,owner:'dev-console-robot',module_arm_enrolled:true,module_lease_id:'current'},
    freshReport:{stopped:true,actual_speed_m_h:0},armReason:'',feedback:vi.fn()};
  const options = {props:{agv,draft:{}},global:{plugins:[OpenVue]}};
  const first = mount(PickLoop,options);
  await flushPromises();
  first.findAllComponents({name:'ProjectChoice'}).forEach((c,i) => c.vm.$emit('choose',i?'B':'A'));
  await first.get('[data-ui-key="workMin"]').setValue('invalid');
  first.unmount();
  request.mockRejectedValueOnce(Error('offline'));
  const w = mount(PickLoop,options);
  await flushPromises();
  expect(w.get('[data-ui-key="workMin"]').element.value).toBe('invalid');
  expect(w.text()).toContain('Select the two tanks');
  await w.get('[data-ui="loop.retry"]').trigger('click');
  await flushPromises();
  expect(w.findAllComponents({name:'ProjectChoice'}).map(c=>c.props('path'))).toEqual(['A','B']);
  expect(w.text()).not.toContain('Select the two tanks');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  w.unmount();
});

it('requires a new review after a later job and explains pendant recovery', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const job = { job_id: 'old', outcome: 'stopped', checkpoint: { loop: { step: 'pick' } } };
  const agv = { feedback: vi.fn(), state: { latest_job_id: 'new', pick_place_loop: { job, params: {} }, job_gateway: true, loop_available: true } };
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  expect(wrapper.text()).toContain('press Move to travel pose');
  expect(wrapper.text()).toContain('later job');
  expect(wrapper.find('[data-ui="loop.continue"]').exists()).toBe(false);
  wrapper.unmount();
});

it('selects robot control and starts with Arm and one Start press in Dev mode', async () => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { dev_mode: true, job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'agv-page' },
    haltRevision: 0, freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(),
    post: vi.fn(async body => { if (body.action === 'claim_owner') Object.assign(agv.state, { owner: body.owner, module_lease_id: 'lease' }); }) });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  wrapper.findComponent({ name: 'ProjectChoice' }).vm.$emit('choose', 'A');
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await flushPromises();
  const start = wrapper.get('[data-ui="loop.start"]');
  expect(start.element.disabled).toBe(true);
  await wrapper.get('[data-ui="loop.arm"]').setValue(true);
  expect(start.element.disabled).toBe(false);
  await start.trigger('click');
  await flushPromises();
  expect(agv.post.mock.calls.map(([body]) => body.action)).toEqual(['claim_owner', 'arm']);
  expect(agv.post.mock.calls[1][0].module_attestation).toMatchObject({ operator: 'Dev console', owner: 'dev-console-robot', lease_id: 'lease', loop: { params: { project: 'A' } } });
  expect(wrapper.find('#module-arm-operator').exists()).toBe(false);
  agv.haltRevision++; // A Stop removes the approval.
  await flushPromises();
  expect(start.element.disabled).toBe(true);
  wrapper.unmount();
  expect(JSON.parse(localStorage.getItem('ano-loop-setup'))).toMatchObject({ A: 'A', transfers: '1', verticalSpeed: '10', itemSpeed: '10', jointSpeed: 3 });
});

it('starts the fast speed with an item at the saved fast speed, then keeps its own value', async () => {
  localStorage.setItem('ano-loop-setup', JSON.stringify({ fastSpeed: '60' }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  let wrapper;
  const field = async () => {
    wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
    await flushPromises();
    await wrapper.get('[data-ui="loop.more"]').trigger('click');
    return wrapper.get('[data-ui="loop.input"][data-ui-key="fastItemSpeed"]');
  };
  const first = await field();
  expect(first.element.value).toBe('60');
  await first.setValue('40');
  wrapper.unmount();
  expect((await field()).element.value).toBe('40');
  expect(wrapper.get('[data-ui="loop.input"][data-ui-key="fastSpeed"]').element.value).toBe('60');
  wrapper.unmount();
});

it.each([true, false])('keeps page Arm for the next Start only in Dev mode (%s)', async dev => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  localStorage.setItem('ano-loop-setup', JSON.stringify({ A: 'A', B: 'B', scene: 'scene.json', transfers: '1' }));
  const agv = reactive({ state: { dev_mode: dev, job_gateway: true, loop_available: true, module_arm_enrolled: true,
    owner: 'dev-console-robot', module_lease_id: 'review' }, freshReport: { stopped: true, actual_speed_m_h: 0 },
    armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
  try {
    // The Calibration tab and the loop share this switch. Normal mode uses Confirm and Arm.
    setArm(true);
    await flushPromises();
    const start = () => wrapper.get('[data-ui="loop.start"]').trigger('click');
    await start();
    if (!dev) {
      await wrapper.get('#module-arm-operator').setValue('operator');
      await wrapper.get('[data-ui="agv.arm.confirm"]').trigger('click');
    }
    await flushPromises();
    const arms = () => agv.post.mock.calls.map(([body]) => body).filter(body => body.action === 'arm');
    const plan = arms()[0].module_attestation.loop;
    if (dev) expect(agv.post.mock.calls[0][0].action).toBe('claim_owner');  // The shown lease can be from before a console restart.
    agv.state.pick_place_loop = { ...plan, job: { job_id: plan.job_id, state: 'done', outcome: 'succeeded' } };
    await flushPromises();
    vi.advanceTimersByTime(599999);
    expect(armed.value).toBe(dev);
    await start();
    await flushPromises();
    expect(arms()).toHaveLength(dev ? 2 : 1);
    expect(wrapper.find('#module-arm-operator').exists()).toBe(!dev);
    vi.advanceTimersByTime(1);
    expect(armed.value).toBe(false);
  } finally {
    setArm(false);
    vi.useRealTimers();
    wrapper.unmount();
  }
});

it('does not start when a Stop comes while it selects robot control', async () => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { dev_mode: true, job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'agv-page' },
    haltRevision: 0, freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(),
    post: vi.fn(async body => { agv.haltRevision++; Object.assign(agv.state, { owner: body.owner, module_lease_id: 'lease' }); }) });
  const wrapper = mount(PickLoop, { props: { agv, draft: { A: 'A', scene: 'scene.json' } }, global: { plugins: [OpenVue] } });
  await flushPromises();
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await wrapper.get('[data-ui="loop.arm"]').setValue(true);
  await wrapper.get('[data-ui="loop.start"]').trigger('click');
  await flushPromises();
  expect(agv.post.mock.calls.map(([body]) => body.action)).toEqual(['claim_owner']);
  wrapper.unmount();
});

it.each(['disarm', 'refused'])('ends a Start that waits for robot control after %s', async why => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  let wrapper;
  const agv = reactive({ state: { dev_mode: true, job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'agv-page' },
    haltRevision: 0, freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: () => why === 'refused' ? { tone: 'failed', text: '' } : undefined,
    post: vi.fn(async body => {
      if (why === 'disarm') for (const on of [false, true]) await wrapper.get('[data-ui="loop.arm"]').setValue(on);
      Object.assign(agv.state, { owner: body.owner, module_lease_id: 'lease' });
    }) });
  wrapper = mount(PickLoop, { props: { agv, draft: { A: 'A' } }, global: { plugins: [OpenVue] } });
  await flushPromises();
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await wrapper.get('[data-ui="loop.arm"]').setValue(true);
  await wrapper.get('[data-ui="loop.start"]').trigger('click');
  await flushPromises();
  expect(agv.post.mock.calls.map(([body]) => body.action)).toEqual(['claim_owner']);
  wrapper.unmount();
});

it('picks and places back at one tank with one project', async () => {
  localStorage.clear();
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'dev-console-robot', module_lease_id: 'current' },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  wrapper.findComponent({ name: 'ProjectChoice' }).vm.$emit('choose', 'A');
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await flushPromises();
  await wrapper.get('[data-ui="loop.more"]').trigger('click');
  const toggle = '[data-ui="loop.contact"]';
  const force = '[data-ui-key="contactForce"]', depth = '[data-ui-key="contactExtra"]';
  expect(wrapper.find(force).exists()).toBe(false);
  await wrapper.get(toggle).setValue(true);
  expect(wrapper.get(force).element.value).toBe('20');
  expect(wrapper.get(depth).element.value).toBe('5');
  await wrapper.get(force).setValue('26');
  const blend = wrapper.get('[data-ui-key="blend"]');
  expect(blend.element.value).toBe('0');
  await blend.setValue('20');
  const side = wrapper.get('[data-ui-key="vertical_empty_mm"]');
  expect(side.attributes('placeholder')).toBe('200 (automatic)');
  expect(wrapper.text()).toContain('Vertical with item200 mm');
  await side.setValue('99');
  expect(side.element.closest('label').textContent).toContain('100 to 1300');
  await wrapper.get(depth).setValue('6');
  await wrapper.get('[data-ui-key="finalApproach"]').setValue('50');
  await wrapper.get('[data-ui-key="vertical_empty_mm"]').setValue('60');
  expect(wrapper.get('[data-ui-key="jointEmpty"]').attributes('placeholder')).toBe('3 (same)');
  await wrapper.get('[data-ui-key="jointEmpty"]').setValue('60');
  await wrapper.get('[data-ui="loop.more"]').trigger('click');
  expect(wrapper.text()).toContain('Force mode is on.');
  expect(JSON.parse(localStorage.getItem('ano-loop-setup')).finalApproach).toBe('50');
  await wrapper.get('[data-ui="loop.start"]').trigger('click');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).toContain('Smooth moves 20 mm');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).toContain('Vertical without item 60 mm, with item 160 mm');
  expect(wrapper.get('[data-ui="agv.arm.attestation"]').text()).toContain('Joint speed without item 60 °/s, with item 3 °/s');
  await wrapper.get('#module-arm-operator').setValue('operator');
  await wrapper.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop.params).toMatchObject({
    project: 'A', place_project: 'A', station_a: 2, station_b: 2, tank_a: 1, tank_b: 1, collision_scene: 'scene.json', speed_mm_s: 10, item_speed_mm_s: 10, fast_speed_mm_s: 30, fast_item_speed_mm_s: 30, final_approach_mm: 50, item_height_mm: 100,
    joint_speed_deg_s: 3, joint_empty_speed_deg_s: 60, vertical_empty_mm: 60, blend_mm: 20, contact_force_n: 26, contact_extra_mm: 6 });
  wrapper.unmount();
  const page = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  await page.get('[data-ui="loop.more"]').trigger('click');
  expect(page.get(toggle).element.checked).toBe(false);
  await page.get(toggle).setValue(true);
  expect(page.get(force).element.value).toBe('26');
  expect(page.get('[data-ui-key="blend"]').element.value).toBe('20');
  expect(page.get('[data-ui-key="vertical_empty_mm"]').element.value).toBe('60');
  expect(page.get(depth).element.value).toBe('6');
  page.unmount();
});

it('keeps the Teaching project and single PICK when the operator reloads before editing', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  localStorage.setItem('ano-loop-setup', JSON.stringify({ A: 'A', only: 'PLACE', scene: 'scene.json' }));
  localStorage.setItem('ano-handoff-pick-place', JSON.stringify({ project: 'B' }));
  for (let load = 0; load < 2; ++load) {
    const agv = { state: { executor_health: { single_step: true } }, feedback: vi.fn() };
    const page = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
    await flushPromises();
    expect(page.findComponent({ name: 'ProjectChoice' }).props('path')).toBe('B');
    expect(page.get('h2').text()).toContain('PICK');
    page.unmount();
  }
});

it('reviews both grips up to 1200 mm and uses the current tank for travel', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true, owner: 'dev-console-robot', module_lease_id: 'current' },
    freshReport: { stopped: true, actual_speed_m_h: 0, station_arrival: true, current_station: 3 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const draft = { A: 'A', B: 'B', scene: 'scene.json' };
  const w = mount(PickLoop, { props: { agv, draft }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const height = w.get('[data-ui="loop.height"]');
  await height.setValue('1201');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  await height.setValue('1200');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(false);
  const previews = w.findAllComponents({ name: 'BoxView' }).filter(view => !view.props('live')).map(view => view.props('body'));
  expect(previews).toMatchObject([{ project: 'A', item_height_mm: 1200 }, { project: 'B', item_height_mm: 1200 }]);
  const view = w.findAllComponents({ name: 'BoxView' }).filter(view => !view.props('live'))[1];
  view.vm.$emit('limit', 'Check the lift at tank 2.');
  await flushPromises();
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  expect(w.text()).toContain('Check the lift at tank 2.');
  await height.setValue('1100');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(false);
  await height.setValue('1200');
  await w.get('[data-ui="loop.travel"]').trigger('click');
  await w.get('#module-arm-operator').setValue('operator');
  await w.get('[data-ui="agv.arm.confirm"]').trigger('click');
  expect(agv.post.mock.calls.at(-1)[0].module_attestation.loop.params).toMatchObject({ project: 'B', item_height_mm: 1200, station: 3 });
  w.unmount();
});

it('distinguishes the page approval from IPC control after a loop', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { dev_mode: true, job_gateway: true, loop_available: true, module_arm_enrolled: true,
    owner: null, armed: false }, freshReport: { stopped: true, actual_speed_m_h: 0 }, feedback: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const toggle = wrapper.get('[data-ui="loop.arm"]');
  await toggle.setValue(true);
  const card = wrapper.get('[data-ui="agv.owner.panel"]');
  expect(card.text()).toContain('Page approval on');
  expect(card.text()).not.toMatch(/Controlled by None|Disarmed/);
  await toggle.setValue(false);
  Object.assign(agv.state, { dev_mode: false, owner: 'dev-console-robot', module_lease_id: 'current' });
  await flushPromises();
  expect(card.text()).not.toMatch(/dev-console-robot|Wait for it to release/);
  expect(card.text()).toContain('Release robot control');
  wrapper.unmount();
});

it('returns to the travel pose with the item of the interrupted job', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const params = { project: 'A', place_project: 'B', station_a: 2, station_b: 3, tank_a: 1, tank_b: 2, transfers: 1,
    collision_scene: 'tools/Spare.json', item_height_mm: 800, item_box: 'item_production' };
  const job = { job_id: 'saved', state: 'done', outcome: 'stopped', result: {},
    checkpoint: { loop: { source: 'A', target: 'B', step: 'pick', completed: 0, previous: null }, confirmed: [] } };
  const agv = reactive({ state: { pick_place_loop: { params, job }, dev_mode: true, job_gateway: true, loop_available: true,
    owner: 'dev-console-robot', module_lease_id: 'review', module_arm_enrolled: true },
    freshReport: { stopped: true, actual_speed_m_h: 0, station_arrival: true, current_station: 2 }, armReason: '', feedback: vi.fn() });
  const draft = { A: 'A', B: 'B', scene: 'scene.json', transfers: '1', itemHeight: '0' };
  const wrapper = mount(PickLoop, { props: { agv, draft }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const pose = () => wrapper.getComponent('[data-ui="agv.owner.panel"]').vm.$props.loop.pose.params;
  expect(pose()).toMatchObject({ pose: 'travel', collision_scene: 'tools/Spare.json', item_height_mm: 800, item_box: 'item_production' });
  job.outcome = agv.state.pick_place_loop.job.outcome = 'succeeded';
  agv.state.pick_place_loop.job.checkpoint.loop.step = 'done';
  await flushPromises();
  expect(pose()).toMatchObject({ collision_scene: 'scene.json', item_height_mm: 0 });
  expect(pose().item_box).toBeUndefined();
  wrapper.unmount();
});

it('explains Continue from the saved step and separates a gripper reply from proof of release', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const params = { project: 'Left', place_project: 'Right', station_a: 2, station_b: 3, tank_a: 5, tank_b: 6,
    transfers: 3, collision_scene: 'tools/Spare.json' };
  const job = { job_id: 'saved', state: 'done', outcome: 'failed', result: { reason: 'Travel fault' },
    checkpoint: { loop: { source: 'B', target: 'A', step: 'station', completed: 1, reply: 'Tight', item_state: 'unknown' },
      confirmed: [{ effect: 'pick', value: 3 }] } };
  const agv = reactive({ state: { pick_place_loop: { params, job }, job_gateway: true, loop_available: true,
    owner: 'dev-console-robot', module_lease_id: 'review', module_arm_enrolled: true },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const controls = wrapper.get('[data-ui="agv.owner.panel"]');
  expect(wrapper.get('.run-status').text()).toContain('travel pose. Continue repeats');
  expect(controls.text()).toContain('Continue to station 2, then PLACE');
  expect(controls.text()).toContain('Spare');
  const saved = agv.state.pick_place_loop.job.checkpoint.loop;
  Object.assign(saved, { source: 'A', target: 'B', completed: 0, previous: null });
  await flushPromises();
  expect(controls.text()).toContain('Continue to station 2, then PICK');
  expect(wrapper.text()).toContain('Tight at station 3');
  expect(wrapper.text()).toContain('Check the item');
  Object.assign(saved, { step: 'pick', reply: null });
  await flushPromises();
  expect(wrapper.text()).not.toContain('No reply');
  expect(wrapper.text()).toContain('No completed grip step');
  expect(wrapper.text()).toContain('Hold the item and press Open gripper before Continue');
  expect(wrapper.text()).toContain('Or use Single PLACE');
  agv.state.pick_place_loop.job.result.reason = 'AGV Stop or Pause cancelled the recipe. Check the line and start a new reviewed run.';
  await flushPromises();
  expect(wrapper.text()).not.toContain('start a new reviewed run');
  expect(wrapper.text()).toContain('Stop or Pause interrupted this job. Check the line and the saved step.');
  Object.assign(agv.state.pick_place_loop.job.checkpoint.loop, { step: 'done', reply: 'Open', item_state: 'open_acknowledged_unverified' });
  agv.state.pick_place_loop.job.outcome = 'succeeded';
  await flushPromises();
  expect(wrapper.text()).not.toContain('open_acknowledged_unverified');
  expect(wrapper.text()).toContain('Open command accepted. Check the item.');
  wrapper.unmount();
});

it('shows a station outside the learned range before a run', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true, dev_mode: true },
    maximumStation: 2, freshReport: { station_arrival: true, current_station: 2, stopped: true, actual_speed_m_h: 0 },
    armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  const choices = wrapper.findAllComponents({name:'ProjectChoice'});
  choices[0].vm.$emit('choose','A');
  choices[1].vm.$emit('choose','B');
  wrapper.findComponent({ name: 'BoxChoice' }).vm.$emit('choose', 'scene.json');
  await flushPromises();
  expect(wrapper.text()).toContain('Station 3 is outside the learned range of 1 to 2.');
  agv.maximumStation = 3;
  await flushPromises();
  expect(wrapper.text()).not.toContain('outside the learned range');
  wrapper.unmount();
});

it('shows how to switch to Pick/place after Arm on the AGV page', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { dev_mode: true, job_gateway: true, loop_available: true, module_arm_enrolled: true,
    owner: 'agv-page', armed: true, armed_for: 'agv-page' }, armed: true, freshReport: { stopped: true, actual_speed_m_h: 0 },
    armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  expect(wrapper.text()).toContain('Armed for AGV page');
  expect(wrapper.text()).toContain('To use Pick/place, switch to Disarm.');
  wrapper.unmount();
});

it('puts the next action beside an arm connection failure in Pick/place', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const error = 'Cannot connect to the robot at 192.0.2.1 over RTDE: Please enable remote control on the robot!';
  const job = { state: 'done', outcome: 'failed', error };
  const params = { project: 'Left', only: 'PICK', station_a: 2, tank_a: 1 };
  const agv = reactive({ state: { pick_place_loop: { params, job }, loop_available: true, dev_mode: true },
    freshReport: { stopped: true, actual_speed_m_h: 0 }, armReason: '', feedback: vi.fn(), post: vi.fn() });
  const wrapper = mount(PickLoop, { props: { agv }, global: { plugins: [OpenVue] } });
  await flushPromises();
  expect(wrapper.get('.run-status').text()).toContain('The arm needs Remote mode. Set the pendant to Remote.');
  expect(wrapper.findAll('.run-status > p').map(p => p.text()).join()).not.toContain('RTDE');  // Job details has the original report.
  expect(wrapper.text()).toContain(error);
  wrapper.unmount();
});

it('shows only the live arm until a refusal, and keeps the selected view across status reads', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const params = {project:'A',place_project:'B',station_a:2,station_b:3,tank_a:1,tank_b:2,collision_scene:'scene.json'};
  const agv = reactive({ state: {pick_place_loop:{job_id:'run',params,job:{job_id:'run',state:'active'}}},
    freshReport: {station_arrival:true,current_station:3}, armReason:'', feedback:vi.fn(),post:vi.fn() });
  const w = mount(PickLoop, { props: { agv }, global: { plugins:[OpenVue] } });
  await flushPromises();
  const panel = () => w.get('.live-arm');
  expect(panel().text()).toContain('Arm now');
  expect(panel().text()).toContain('No live arm data');
  expect(w.find('[data-ui="loop.blocked"]').exists()).toBe(false);
  expect(panel().findComponent({name:'BoxView'}).props('body').project).toBe('B');
  const blocked = {move:'Back to travel pose', parts:['forearm_link','tool'], tank:1, joints_rad:[1,2,3,4,5,6], gap_mm:5, need_mm:16};
  const job = agv.state.pick_place_loop.job;
  job.grip_open = true;
  await flushPromises();
  expect(panel().findComponent({name:'BoxView'}).props('empty')).toBe(true);
  job.grip_open = false;
  await flushPromises();
  expect(panel().findComponent({name:'BoxView'}).props('empty')).toBe(false);
  Object.assign(job, {outcome:'failed', result:{blocked}});
  await flushPromises();
  expect(panel().findComponent({name:'BoxView'}).props('body').project).toBe('A');
  expect(panel().text()).toContain('Back to travel pose is blocked. Forearm and Gripper: 5 mm. The check needs 16 mm.');
  await w.get('[data-ui="loop.blocked"]').trigger('click');
  job.result = {blocked:{...blocked}};
  await flushPromises();
  expect(panel().text()).toContain('Show blocked move');
  await w.get('[data-ui="loop.blocked"]').trigger('click');
  expect(panel().text()).toContain('Show arm now');
  agv.state.review_blocked = {...blocked, move:'Lift'};
  await flushPromises();
  expect(panel().text()).toContain('Lift is blocked.');
});

async function mountRing(draft, job) {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  const agv = reactive({ state: { job_gateway: true, loop_available: true, module_arm_enrolled: true,
    owner: 'dev-console-robot', module_lease_id: 'current', pick_place_loop: job }, maximumStation: 5,
    freshReport: { stopped: true, actual_speed_m_h: 0, station_arrival: true, current_station: 2 },
    armReason: '', feedback: vi.fn(), post: vi.fn() });
  request.mockResolvedValueOnce({ projects: ['A','B','D','E'].map((project, i) => ({ project, station: i+2, tank: i+1 })) });
  const w = mount(PickLoop, { props: { agv, draft }, global: { plugins: [OpenVue] } });
  await flushPromises();
  return w;
}

it('adds and removes stations, saves the ring and trip, and keeps the two-row format', async () => {
  let w = await mountRing({ A:'A', B:'B', scene:'scene.json', transfers:'12' });
  const plan = () => w.getComponent({ name:'AgvOwnership' }).props('loop').params;
  const add = () => w.get('[data-ui="loop.add"]').trigger('click');
  const remove = () => w.findAll('[data-ui="loop.remove"]');
  const choices = () => w.findAllComponents({ name:'ProjectChoice' });
  const select = async (index, name) => { choices()[index].vm.$emit('choose', name); await flushPromises(); };
  const via = () => w.getComponent('[data-ui="loop.via"]');
  const old = plan();
  expect(old.station_b).toBe(3);
  expect(old).not.toHaveProperty('extra_rows');
  expect(old).not.toHaveProperty('via_station');
  expect(remove()).toHaveLength(0);
  await add();
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  expect(w.get('[data-ui="loop.travel"]').element.disabled).toBe(false);
  await select(2, 'A');
  expect(w.text()).toContain('full slot');
  await select(2, 'D');
  expect(via().props('options').map(o => o.value)).toEqual([0,1,5]);
  via().vm.$emit('update:modelValue', 1);
  await flushPromises();
  w.unmount();
  w = await mountRing();
  expect(choices().map(c => c.props('path'))).toEqual(['A','B','D']);
  expect(plan()).toEqual({ ...old, extra_rows:[{ project:'D', station:4, tank:3 }], via_station:1 });
  await add();
  await select(3,'B');
  expect(w.findAllComponents({name:'BoxView'})).toHaveLength(4);  // Arm now and one for each teaching.
  for (let i=4; i<8; i++) await add();
  expect(choices()).toHaveLength(8);
  expect(w.find('[data-ui="loop.add"]').exists()).toBe(false);
  while (remove().length > 4) await remove().at(-1).trigger('click');
  await remove()[1].trigger('click');
  expect(choices().map(c => c.props('path'))).toEqual(['A','D','B']);
  await remove()[1].trigger('click');
  via().vm.$emit('update:modelValue', 0);
  await flushPromises();
  expect(plan()).toEqual(old);
  for (const field of ['C','count','via']) expect(JSON.parse(localStorage.getItem('ano-loop-setup'))).not.toHaveProperty(field);
  w.unmount();
});

it('covers the extra trip of a one-tank loop with the same Arm', async () => {
  const w = await mountRing({ A:'A', B:'A', scene:'scene.json', transfers:'3', via:1 });
  await w.get('[data-ui="loop.start"]').trigger('click');
  const review = w.get('[data-ui="agv.arm.attestation"]').text();
  expect(review).toContain('Drive to station 1 and back');
  expect(review).toContain('The tanks are clear.');
  w.unmount();
});

it('shows the saved direction and row after reload even if the setup changed', async () => {
  const params = { project:'A', place_project:'B', station_a:2, station_b:3, tank_a:1, tank_b:2, transfers:12,
    extra_rows:[{ project:'D', station:4, tank:3 }], via_station:1 };
  const job = reactive({ state:'running', job_id:'ring', checkpoint:{ loop:{ source:'C', target:'A', step:'away', completed:2 } } });
  const w = await mountRing({A:'B'}, { params, job });
  expect(w.text()).toContain('Transfer 3 of 12. Drive to station 1 and back before PICK at station 4');
  job.checkpoint.loop.step = 'back';
  Object.assign(job, { state:'done', outcome:'failed' });
  await flushPromises();
  expect(w.get('[data-ui="agv.owner.panel"]').text()).toContain('Drive back to station 4 before PICK');
  w.unmount();
});

it('keeps tank data while closed, opens for a limit and saves both choices', async () => {
  let w = await mountRing({ A:'A', B:'B', scene:'scene.json' });
  const toggle = () => w.get('[data-ui="loop.views"]');
  const tanks = () => w.findAllComponents({name:'BoxView'}).filter(v => !v.props('live'));
  expect(toggle().text()).toContain('Tank views · 1, 2');
  expect(toggle().attributes('aria-expanded')).toBe('false');
  expect(tanks().map(v => v.props('collapsed'))).toEqual([true,true]);
  expect(w.get('.live-arm').getComponent({name:'BoxView'}).props('collapsed')).toBe(false);
  tanks()[0].vm.$emit('grip', '1, 2, 3');
  tanks()[1].vm.$emit('grip', '4, 5, 6');
  await flushPromises();
  expect(w.getComponent('[data-ui="agv.owner.panel"]').vm.$props.loop.grip).toBe('1, 2, 3 / 4, 5, 6');
  tanks()[1].vm.$emit('limit', 'Check the lift at tank 2.');
  await flushPromises();
  expect(toggle().attributes('aria-expanded')).toBe('true');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  await toggle().trigger('click');
  expect(w.get('[data-ui="loop.start"]').element.disabled).toBe(true);
  expect(JSON.parse(localStorage.getItem('ano-loop-setup')).viewsOpen).toBe(false);
  await toggle().trigger('click');
  w.unmount();
  w = await mountRing({});
  expect(toggle().attributes('aria-expanded')).toBe('true');
  await w.get('[data-ui="loop.height"]').setValue('1201');
  await w.get('[data-ui="loop.height"]').setValue('1100');
  expect(w.getComponent('[data-ui="agv.owner.panel"]').vm.$props.loop.grip).not.toContain('1, 2, 3');
  w.unmount();
});

it('names the saved tank for Single PLACE before, during and after the B step', async () => {
  const params = { project:'B', only:'PLACE', station_a:3, tank_a:2 };
  const w = await mountRing({ A:'A' }, { params, job:{job_id:'saved', state:'running'} });
  const title = () => w.get('.run-status > p').text();
  expect.soft(title()).toContain('Tank 2');
  const job = w.props('agv').state.pick_place_loop.job;
  job.checkpoint = { loop:{ step:'place', source:'A', target:'B', completed:0 } };
  await flushPromises();
  expect.soft(title()).toContain('Station 3 · Tank 2');
  job.checkpoint.loop.step = 'done';
  await flushPromises();
  expect.soft(title()).toContain('Tank 2');
  expect(w.get('.run-status > p').attributes('aria-details')).toBe('loop-report-saved');
  w.unmount();
});

it('marks an old IPC job report and removes the current force', async () => {
  const w = await mountRing({}, {params:{project:'A'}, job:{state:'running'}});
  const agv = w.props('agv');
  Object.assign(agv.state, { executor_reachable:true, ipc_status_age_s:1, arm_force:{now:9,highest:21} });
  agv.sampleElapsed = 0;
  await flushPromises();
  expect(w.find('[data-ui="loop.force"]').exists()).toBe(true);
  agv.sampleElapsed = 4;
  await flushPromises();
  expect(w.get('.run-status > p').text()).not.toContain('Last report');
  agv.sampleElapsed = 10;
  await flushPromises();
  expect(w.find('[data-ui="loop.force"]').exists()).toBe(false);
  expect(w.get('.run-status > p').text()).toContain('Last report');
  w.unmount();
});

it('does not suggest travel when the return is blocked', async () => {
  const blocked = {move:'Back to travel pose', parts:['tool','base_link'], gap_mm:3, need_mm:7};
  const w = await mountRing({}, { params:{project:'A',only:'PICK',tank_a:1,station_a:2},
    job:{job_id:'saved', outcome:'failed', checkpoint:{loop:{step:'pick'}}, result:{blocked}} });
  expect(w.get('.run-status').text()).not.toContain('press Move to travel pose');
  w.props('agv').state.executor_health = {single_step:true};
  await flushPromises();
  expect(w.get('.run-status').text()).not.toContain('Select Single PICK');
  w.unmount();
});

it('shows a refused robot claim even before the page has control', async () => {
  const w = await mountRing({ A:'A', scene:'scene.json' });
  const agv = w.props('agv');
  Object.assign(agv.state, { dev_mode:true, owner:null, module_lease_id:null });
  agv.feedback = id => id === 'job-owner-robot' ? {tone:'failed', text:'Change job owner refused.'} : null;
  await flushPromises();
  expect(w.get('[data-ui="agv.owner.panel"]').text()).toContain('Change job owner refused.');
  w.unmount();
});

it('shows the actual station and speed in the travel review', async () => {
  const w = await mountRing({ A:'A', scene:'scene.json' });
  await w.get('[data-ui="loop.travel"]').trigger('click');
  const review = w.get('[data-ui="agv.arm.attestation"]').text();
  expect(review).toContain('Station 2');
  expect(review).toContain('10 mm/s');
  expect(review).not.toContain('Transfers');
  w.unmount();
});

it('names remove buttons by row letter and the Single teaching by action', async () => {
  const w = await mountRing({ A:'A', B:'B', C:'D', count:3, only:'PICK' });
  expect.soft(w.get('[data-ui="loop.remove"]').attributes('aria-label')).toBe('Remove row A');
  w.props('agv').state.executor_health = {single_step:true};
  await flushPromises();
  expect(w.get('[data-ui="project.saved"] [role="combobox"]').attributes('aria-label')).toBe('Pick from');
  w.unmount();
});

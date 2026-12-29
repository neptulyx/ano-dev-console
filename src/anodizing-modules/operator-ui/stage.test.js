// @vitest-environment jsdom
import OpenVue from 'openvue/config';
import Select from 'openvue/select';
import InputNumber from 'openvue/inputnumber';
import { expect, it, vi } from 'vitest';
import { mount, flushPromises } from '@vue/test-utils';
import Stage from './Stage.vue';
import { request } from './api';
vi.mock('@station/api', () => ({request:vi.fn()}));
import { request as read } from '@station/api';
vi.mock('./api', () => ({request:vi.fn()}));
it('waits for the operator to check the board', async () => {
  const prompt = {step_id:'step',prompt_id:'review'};
  request.mockResolvedValueOnce({state:'running',camera_mount:'body',prompt,image_jpeg_base64:'AAAA'}).mockResolvedValue({state:'done'});
  vi.stubGlobal('matchMedia', () => ({matches:false,addEventListener(){},removeEventListener(){}}));
  const w = mount(Stage, {global:{plugins:[OpenVue]}});
  await w.get('[data-ui="stage.panel"]').trigger('click');
  w.getComponent(Select).vm.$emit('update:modelValue','board');
  await w.get('[data-ui="stage.start"]').trigger('click');
  await flushPromises();
  expect(w.get('img').attributes('src')).toContain('AAAA');
  expect(w.text()).toContain('Body camera');
  expect(request).toHaveBeenCalledTimes(1);
  await w.get('[data-ui="stage.accept"]').trigger('click');
  expect(request.mock.calls[1][1]).toMatchObject({prompt,value:true});
  w.unmount();
});

it('requires fresh setup checks before each plan', async () => {
  request.mockClear().mockResolvedValue({state:'done'});
  vi.stubGlobal('matchMedia', () => ({matches:false,addEventListener(){},removeEventListener(){}}));
  const w = mount(Stage, {global:{plugins:[OpenVue]}});
  await w.get('[data-ui="stage.panel"]').trigger('click');
  const select = w.getComponent(Select);
  expect(select.props('options')).toContain('plan');
  select.vm.$emit('update:modelValue','plan');
  await flushPromises();
  const start = w.get('[data-ui="stage.start"]');
  expect(start.element.disabled).toBe(true);
  for (const key of ['mount','visibility','area','scene_reviewed'])
    await w.get('[data-ui="stage.setup"][data-ui-key="'+key+'"] input').setValue(true);
  await start.trigger('click');
  await flushPromises();
  expect(request.mock.calls[0][1].params).toEqual({stage:'plan',mount:true,visibility:true,area:true,scene_reviewed:true});
  expect(start.element.disabled).toBe(true);
  w.unmount();
});

async function panel(props={}) {
  vi.stubGlobal("matchMedia", () => ({matches:false,addEventListener(){},removeEventListener(){}}));
  const w = mount(Stage,{props,global:{plugins:[OpenVue]}});
  await w.get('[data-ui="stage.panel"]').trigger('click');
  await flushPromises();
  return w;
}
it('restores the stage without checks and lists incomplete checks', async () => {
  const w = await panel({page:'calibration'});
  w.getComponent(Select).vm.$emit('update:modelValue','plan');
  await flushPromises();
  await w.get('[data-ui-key="mount"] input').setValue(true);
  expect(w.get('[role="status"]').text()).toContain('visibility');
  expect(w.get('[role="status"]').text()).not.toContain('mount');
  await w.setProps({page:'teaching'});
  expect(w.get('[data-ui-key="mount"] input').element.checked).toBe(false);
  w.unmount();
  const again = await panel();
  expect(again.getComponent(Select).props('modelValue')).toBe('plan');
  again.unmount();
});
it('retries only status for the same job and stops on completion', async () => {
  vi.useFakeTimers({toFake:['setTimeout','clearTimeout']});
  try {
    sessionStorage.setItem('stageId','same');
    request.mockClear().mockRejectedValueOnce(Error('offline')).mockResolvedValueOnce({state:'running'}).mockResolvedValue({state:'done'});
    const w = await panel();
    expect(w.get('[data-ui="stage.check"]').exists()).toBe(true);
    await vi.advanceTimersByTimeAsync(1500);
    expect(request).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(750);
    expect(request).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(5000);
    expect(request.mock.calls.map(c=>c[1])).toEqual(Array(3).fill({action:'poll',job_id:'same'}));
    w.unmount();
  } finally { vi.useRealTimers(); sessionStorage.clear(); }
});
it.each(['old','new'])('checks the saved project on reload with hash %s',async digest=>{
  sessionStorage.clear();
  request.mockResolvedValue({state:'done',project_sha256:'old',result:{outcome:'succeeded',output:{project:{project:'left'}}}});
  const w = await panel();
  await w.get('[data-ui="stage.start"]').trigger('click');
  await flushPromises();
  w.unmount();
  read.mockResolvedValue({project_sha256:digest});
  const again = await panel({ready:true});
  again.getComponent(Select).vm.$emit('update:modelValue','teach');
  await flushPromises();
  expect(read).toHaveBeenCalledWith('/api/teacher-project?project=left');
  expect(again.get('[data-ui="stage.hash"]').element.value).toBe(digest==='old'?'old':'');
  if (digest==='new') expect(again.text()).toContain('The teaching changed');
  again.unmount();
});

it('keeps station and tank drafts after reload', async () => {
  sessionStorage.clear();
  const w = await panel();
  w.getComponent(Select).vm.$emit('update:modelValue','save_location');
  await flushPromises();
  w.findAllComponents(InputNumber).forEach((input,i) => input.vm.$emit('update:modelValue',[6,4][i]));
  await flushPromises();
  w.unmount();
  const again = await panel();
  expect(again.findAllComponents(InputNumber).map(c => c.props('modelValue'))).toEqual([6,4]);
  again.unmount();
  sessionStorage.clear();
});

it('retries only the failed status read for the same job after a lost reply', async () => {
  vi.useFakeTimers({toFake:['setTimeout','clearTimeout']});
  try {
    request.mockClear().mockResolvedValueOnce({state:'running',prompt:{prompt_id:'one'}})
      .mockRejectedValueOnce(Error('lost')).mockRejectedValueOnce(Error('status unavailable'))
      .mockResolvedValue({state:'done'});
    const w = await panel();
    await w.get('[data-ui="stage.start"]').trigger('click');
    await flushPromises();
    await w.get('[data-ui="stage.accept"]').trigger('click');
    await vi.advanceTimersByTimeAsync(3000);
    expect(request).toHaveBeenCalledTimes(2);
    await w.get('[data-ui="stage.check"]').trigger('click');
    expect(request.mock.calls.map(c=>c[1].action)).toEqual(['start','reply','poll']);
    await vi.advanceTimersByTimeAsync(1500);
    expect(request.mock.calls.map(c=>c[1].action)).toEqual(['start','reply','poll','poll']);
    expect(request.mock.calls[0][1].job_id).toBeTruthy();
    expect(new Set(request.mock.calls.map(c=>c[1].job_id)).size).toBe(1);
    await vi.advanceTimersByTimeAsync(3000);
    expect(request).toHaveBeenCalledTimes(4);
    w.unmount();
  } finally { vi.useRealTimers(); sessionStorage.clear(); }
});

it('offers one Arm reply for body collection', async () => {
  const prompt = {step_id:'collect',prompt_id:'motion'};
  request.mockClear().mockResolvedValueOnce({state:'running',stage:'collect',camera_mount:'body',prompt})
    .mockResolvedValue({state:'done'});
  const w = await panel();
  const select = w.getComponent(Select);
  expect(select.props('options')).toContain('collect');
  select.vm.$emit('update:modelValue','collect');
  await flushPromises();
  for (const key of ['mount','visibility','area','scene_reviewed','agv_off'])
    await w.get('[data-ui="stage.setup"][data-ui-key="'+key+'"] input').setValue(true);
  await w.get('[data-ui="stage.start"]').trigger('click');
  await flushPromises();
  expect(request.mock.calls[0][1].params).toMatchObject({stage:'collect',agv_off:true});
  expect(w.get('[data-ui="stage.accept"]').text()).toBe('Arm for this job');
  expect(w.getComponent('[data-ui="stage.accept"]').props('severity')).toBe('warn');
  await w.get('[data-ui="stage.accept"]').trigger('click');
  expect(request.mock.calls[1][1]).toMatchObject({prompt,value:true});
  w.unmount();
});

it.each([true, false])('keeps an uncertain stage ID unless refused before submit (%s)', async beforeSubmit => {
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  sessionStorage.clear();
  request.mockRejectedValueOnce(Object.assign(Error('Unavailable'), { beforeSubmit }));
  const w = mount(Stage, {global:{plugins:[OpenVue]}});
  await w.get('[data-ui="stage.panel"]').trigger('click');
  await w.get('[data-ui="stage.start"]').trigger('click');
  await flushPromises();
  expect(Boolean(sessionStorage.getItem('stageId'))).toBe(!beforeSubmit);
  expect(w.get('[data-ui="stage.start"]').element.disabled).toBe(!beforeSubmit);
  w.unmount();
  sessionStorage.clear();
});

it('keeps the project hash in More settings and names the save stage', async () => {
  sessionStorage.setItem('stageName','save_location');
  const w = mount(Stage, { global:{plugins:[OpenVue]} });
  await w.get('[data-ui="stage.panel"]').trigger('click');
  expect(w.get('[data-ui="stage.settings"]').text()).toBe('More settings');
  expect(w.get('.operator-disclosure:has([data-ui="stage.settings"]) [data-ui="stage.hash"]').exists()).toBe(true);
  expect(w.text()).toContain('Save location');
  w.unmount();
});

it('puts the next action beside a UR10e Stop on the stage page', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  sessionStorage.clear();
  const reason = 'Robot is in protective stop; clear it on the pendant before continuing';
  request.mockResolvedValueOnce({ stage: 'preview', state: 'done', result: { outcome: 'failed', reason } });
  const w = mount(Stage, {global:{plugins:[OpenVue]}});
  await w.get('[data-ui="stage.panel"]').trigger('click');
  await w.get('[data-ui="stage.start"]').trigger('click');
  await flushPromises();
  expect(w.get('[role="alert"]').text()).toContain('The UR10e reports a protective stop. Check the arm. Clear the message on the pendant.');
  expect(w.text()).toContain(reason);
  w.unmount();
});

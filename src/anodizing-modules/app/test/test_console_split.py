from hashlib import sha256
from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.client import HTTPConnection
from io import BytesIO
from ipaddress import IPv4Address
import json
from pathlib import Path
import re
from socket import INADDR_LOOPBACK
from threading import Thread
import time
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from anodizing_web.executor_link import ExecutorLink, ROBOT_OWNER, disconnected
from anodizing_web.server import Handler, Server


@contextmanager
def running_console(server):
    worker = Thread(target=server.serve_forever)
    worker.start()

    def call(path, body=None, *, include_headers=False, **headers):
        connection = HTTPConnection(str(IPv4Address(INADDR_LOOPBACK)), server.server_port, timeout=5)
        try:
            if server.operator_key:
                headers = {'Host': f'dev.localhost:{server.server_port}', **headers}
            else:
                headers = {'X-Module-Token': server.token, **headers}
            if body is not None:
                headers['Content-Type'] = 'application/json'
            connection.request('GET' if body is None else 'POST', path,
                               None if body is None else json.dumps(body), headers)
            response = connection.getresponse()
            content = response.read()
            if response.headers['Content-Type'].startswith('application/json'):
                content = json.loads(content)
            if include_headers:
                return response.status, content, response.headers
            return response.status, content
        finally:
            connection.close()

    try:
        call.port = server.server_port
        yield call
    finally:
        server.shutdown()
        worker.join()


@pytest.fixture
def console(tmp_path):
    stops = []

    def offline(operation, body=None):
        raise OSError('IPC simulator is offline.')

    def priority(operation, body, *, after_send):
        assert operation == 'stop'
        stops.append(body['stop_id'])
        after_send()
        return dict(received=True, halt_attempted=True, confirmed=False,
                    stop_id=body['stop_id'], boot='test-boot', generation=1)

    key_file = tmp_path / 'operator-test.key'
    key_file.touch(mode=0o600)
    key_file.write_text('example_test_key_' * 3)
    with Server(0, tmp_path / 'data', executor_client=offline, executor_stop_client=priority,
                operator_key_file=key_file) as server, running_console(server) as call:
        yield call, stops


def test_station_bookmarks_open_the_console_without_loading_the_standalone_bundle(console):
    call, _ = console
    root = next(parent for parent in Path(__file__).parents if (parent / 'calibration').is_dir())
    dist = root / 'calibration/src/anodizing-modules/app/anodizing_web/operator_dist'
    entry = next(name for name in json.loads((dist / 'asset-allowlist.json').read_text())
                 if name.endswith('.js'))
    for path in ['/calibration', '/teaching', '/pick-place']:
        status, page, headers = call(path, include_headers=True)
        assert status == 302
        assert headers['Location'] == f'/dev/?tab={path}'
        assert not page
    assert call('/api/operator-auth') == (200, {'required': True, 'authorized': False})
    assert call(f'/dev/{entry}') == (200, (dist / entry).read_bytes())
    assert f'/dev/{entry}'.encode() not in call('/dev/')[1]


@pytest.mark.parametrize(('path', 'body'), [
    ('/api/agv', {'action': 'send', 'command': 'stop', 'request_id': 'test-agv-stop'}),
    ('/api/calibration-control', {'action': 'stop', 'job_id': 'test-calibration'}),
    ('/api/teacher-control', {'action': 'stop', 'job_id': 'test-teaching'}),
    ('/api/manual-control', {'action': 'stop', 'job_id': 'test-pick-place'}),
])
def test_stop_reaches_priority_ipc_before_browser_enrollment(console, path, body):
    call, stops = console
    before = call('/api/agv')[1]['review_cursor']
    assert call(path, body, Origin='http://example.invalid')[0] == 403
    assert stops == []
    status, result = call(path, body)
    assert status == 200
    assert stops
    assert result['stop_unconfirmed']
    if path == '/api/agv':
        assert result['review_cursor'] != before


def test_module_post_still_requires_browser_enrollment(console):
    call, stops = console
    assert call('/api/teaching', {'action': 'simulate', 'request_id': 'test-teaching'})[0] == 403
    assert stops == []


def test_collision_editor_loads_browser_enrollment(console):
    call, _ = console
    status, page = call('/preview/tool-envelope.html?view=calibration')
    assert status == 200
    assert b'<script src="/operator-auth.js"></script>' in page


@pytest.mark.parametrize(('result', 'kind'), [
    ({'calibration_action': 'collect'}, 'calibration'),
    ({'teaching_action': 'validate_move'}, 'teacher'),
    ({'teaching_action': 'vertical_descent'}, 'manual'),
    ({'manual_pick_place': {}}, 'manual'),
])
def test_current_ipc_job_has_a_stop_target(result, kind):
    from types import SimpleNamespace
    from anodizing_web.gateway_adapter import GatewayAdapter

    job = dict(job_id='test-job', state='waiting', result=result, client_name='dev-console-robot')
    link = SimpleNamespace(status=lambda: dict(robot_step_available=False, executor_job=job))
    direct = SimpleNamespace(motion=lambda _: {'owner': {'jobs': [], 'stop_targets': [], 'active': None}})
    owner = GatewayAdapter(link, direct).motion('/api/status')['owner']
    assert owner['stop_targets'] == [{'job_id': 'test-job', 'kind': kind}]
    assert owner['active'] == 'test-job'


def test_device_requests_go_to_ipc_and_simulation_uses_the_submodule():
    from types import SimpleNamespace
    from anodizing_web.gateway_adapter import GatewayAdapter

    direct = SimpleNamespace(motion=lambda path, body: {'id': body['request_id']})
    link = SimpleNamespace(robot_job=lambda operation, body, *, job_type: (operation, job_type, body))
    service = GatewayAdapter(link, direct)
    camera = {'action': 'camera', 'request_id': 'test-camera'}
    teaching = {'action': 'capture', 'request_id': 'test-teaching'}
    pick = {'action': 'PICK', 'request_id': 'test-pick'}
    assert service.capture('/api/calibration', camera) == ('submit', 'robot_calibration', camera)
    assert service.capture('/api/teaching', teaching) == ('submit', 'robot_teaching', teaching)
    assert service.motion('/api/manual-pick-place', pick) == ('submit', 'robot_pick_place', pick)
    assert service.motion('/api/teaching', {'action': 'simulate', 'request_id': 'test-simulation'}) == {
        'id': 'test-simulation'}
    with pytest.raises(ValueError, match='Managed REPEAT is disabled'):
        service.motion('/api/manual-pick-place', {'action': 'REPEAT'})


@pytest.mark.parametrize(('submission', 'error', 'expect_stop'), [
    ('refused', ValueError, False),
    ('lost-reply', OSError, True),
    ('wrong-job', ValueError, True),
    ('malformed', ValueError, True),
    ('accepted', None, True),
], ids=['confirmed-refusal', 'uncertain-delivery', 'wrong-job-reply', 'malformed-reply', 'accepted-motion'])
def test_managed_teaching_stops_when_browser_heartbeats_stop(tmp_path, monkeypatch, submission, error, expect_stop):
    from anodizing_web import executor_link
    from anodizing_web.gateway_adapter import GatewayAdapter
    from anodizing_web.job_client import DevModule

    stops = []
    renewals = []
    timers = []
    now = 100

    monkeypatch.setattr(executor_link, 'monotonic', lambda: now)
    monkeypatch.setattr(executor_link, 'Timer', lambda delay, fire, args:
                        SimpleNamespace(start=lambda: timers.append((now + delay, fire, args))))

    def priority(operation, body, *, after_send):
        assert operation == 'stop'
        after_send()
        stops.append(body['stop_id'])
        return dict(received=True, halt_attempted=True, confirmed=False,
                    stop_id=body['stop_id'], boot='test-boot', generation=2)

    def open_reply(request, *, timeout):
        operation = request.selector.removeprefix('/v1/')
        body = json.loads(request.data) if request.data is not None else None
        if operation == 'heartbeat':
            renewals.append(body['lease_id'])
            return BytesIO(json.dumps(dict(lease_valid=True, boot='test-boot')).encode())
        job = dict(job_id='test-motion', state='running', outcome=None, checkpoint=None,
                   error=None, result={'teaching_action': 'validate_move'})
        if operation == 'submit':
            assert body['job_id'] == job['job_id']
            if submission == 'lost-reply':
                raise OSError('The IPC reply is unavailable.')
            if submission in ('refused', 'wrong-job'):
                reply = dict(admitted=False, job_id='other-motion' if submission == 'wrong-job' else job['job_id'],
                             error='The IPC is busy.')
                raise HTTPError(request.full_url, 409, 'Conflict', None, BytesIO(json.dumps(reply).encode()))
            if submission == 'malformed':
                return BytesIO(json.dumps(dict(job_id=job['job_id'], state='refused', result={})).encode())
            reply = dict(job, state='accepted')
        elif operation == 'status?job_id=test-session':
            reply = {'job': dict(job, job_id='test-session', state='done', outcome='succeeded')}
        else:
            assert operation == 'status?job_id=test-motion'
            reply = {'job': job}
        return BytesIO(json.dumps(reply).encode())

    def offline(*_):
        raise OSError('IPC simulator is offline.')

    robot = DevModule.__new__(DevModule)
    robot.url = 'https://192.0.2.1'
    robot.key = 'example-key'
    robot.scopes = {'read', 'jobs', 'robot'}
    robot.opener = SimpleNamespace(open=open_reply)
    link = ExecutorLink(offline, tmp_path, robot_client=robot, stop_client=priority)
    try:
        link.robot_lease = dict(lease_id='test-lease', boot='test-boot')
        link.cached.update(executor_control_compatible=True, lease_remaining_s=60)
        state = dict(robot_step_available=True, armed_for=ROBOT_OWNER, executor_boot='test-boot',
                     stop_generation=1, module_lease_id='test-review', executor_health={'job_types': {'robot_teaching': 1}})
        monkeypatch.setattr(link, 'status', lambda: state)
        monkeypatch.setattr(link, 'pulse', lambda: dict(boot='test-boot', session='test-console'))
        service = GatewayAdapter(link, SimpleNamespace(owner=SimpleNamespace(jobs={})))
        service.motion('/api/teacher-control', {'job_id': 'test-session', 'action': 'heartbeat'})
        motion = dict(request_id='test-motion', action='validate_move', executor_boot='test-boot',
                      executor_session='test-console', stop_generation=1, module_lease_id='test-review')
        if error is None:
            assert service.motion('/api/teaching', motion)['state'] == 'running'
        else:
            with pytest.raises(error):
                service.motion('/api/teaching', motion)
        heartbeat = {'job_id': 'test-motion', 'action': 'heartbeat'}
        if expect_stop:
            assert service.motion('/api/teacher-control', heartbeat) == {'ok': True}
        link._renew_robot_lease(link.robot_lease)
        assert renewals == ['test-lease']
        assert len(timers) == 1
        now, fire, args = timers.pop()
        fire(*args)
        assert len(stops) == (1 if expect_stop else 0)
        if expect_stop:
            with pytest.raises(ValueError, match='Teaching supervision ended'):
                service.motion('/api/teacher-control', heartbeat)
        link._renew_robot_lease(link.robot_lease)
        assert renewals == ['test-lease'] * (1 if expect_stop else 2)
    finally:
        link.close()


def test_pick_checks_the_console_reference_before_ipc_submission(tmp_path):
    from types import SimpleNamespace
    from anodizing_web.gateway_adapter import GatewayAdapter

    reference = dict(project='example-project', calibration='example-fit.json',
                     manifest='example-board.json', pick_tag=1, place_tag=2)
    (tmp_path / 'site-profile.json').write_text(json.dumps({
        'manual_pick_place': dict(station=2, reference_version=4, pick=reference, place=reference),
    }))
    jobs = []
    direct = SimpleNamespace(owner=SimpleNamespace(root=tmp_path))
    state = dict(module_attestation={'station': 2})
    link = SimpleNamespace(robot_job=lambda operation, body, *, job_type: jobs.append(body))
    service = GatewayAdapter(link, direct)
    assert service.pick_version(state) == 4
    body = dict(reference, action='PICK', station=2, reference_version=4)
    for changed in (dict(project='different-project'), dict(reference_version=3), dict(station=1)):
        with pytest.raises(ValueError, match='reviewed Pick/place reference'):
            service.motion('/api/manual-pick-place', dict(body, **changed))
    assert jobs == []
    service.motion('/api/manual-pick-place', body)
    assert jobs == [body]


def test_agv_page_gets_wired_command_metadata(console):
    call, _ = console
    status, result = call('/api/agv?ports=1')
    assert status == 200
    commands = {item['name']: item for item in result['commands']}
    assert commands['call_station']['motion'] is True
    assert commands['stop']['motion'] is False


def test_simulated_agv_status_issues_browser_enrollment(tmp_path, monkeypatch, station):
    def offline(operation, body=None):
        raise OSError('IPC simulator is offline.')

    monkeypatch.setattr(ExecutorLink, 'status', lambda _: dict(disconnected(), executor_health={'simulated': True}))
    with Server(0, tmp_path / 'simulator', executor_client=offline) as server, running_console(server) as call:
        status, first, headers = call('/api/agv', include_headers=True)
        assert status == 200
        assert first['module_arm_enrolled'] is False
        cookie = SimpleCookie(headers['Set-Cookie'])['anodizing_simulated_operator']
        assert cookie['httponly'] and cookie['samesite'] == 'Strict'
        status, next_status, headers = call('/api/agv', include_headers=True, Cookie=f'{cookie.key}={cookie.value}')
        assert status == 200
        assert next_status['module_arm_enrolled'] is True
        assert 'Set-Cookie' not in headers
        assert call(SETTINGS, Cookie=f'{cookie.key}={cookie.value}')[0] == 403
        assert not station.calls


@pytest.mark.parametrize('armed', (True, False))
def test_managed_teacher_state_returns_project_and_motion_access(console, monkeypatch, armed):
    state = {'project': {'project': 'teaching/example', 'flow': {'setup': True}}, 'busy': False}
    job = dict(job_id='test-teaching', state='done', outcome='succeeded', result=state)
    install_teacher_status(monkeypatch, job, armed=armed)
    call, _ = console
    assert call('/api/teacher-state?job=test-teaching') == (
        200, dict(state, motion_available=armed, descent_alignment=None))


def install_teacher_status(monkeypatch, job, *, armed=True, latest='test-teaching', generation=3, lease='example-lease'):
    def details(path):
        assert path == 'status?job_id=test-teaching'
        return dict(job=job, latest_job_id=latest, active_job_id=None, armed=armed, lease_valid=True,
                    armed_for=ROBOT_OWNER if armed else None, module_attestation={'station': 2},
                    boot='example-boot', stop_generation=generation)

    monkeypatch.setattr(ExecutorLink, 'robot_client', property(lambda _: SimpleNamespace(request=details)), raising=False)
    monkeypatch.setattr(ExecutorLink, 'robot_lease', property(lambda _: dict(lease_id=lease, boot='example-boot')),
                        raising=False)
    monkeypatch.setattr(ExecutorLink, 'status', lambda _: dict(
        disconnected(), robot_step_available=True, armed_for=ROBOT_OWNER if armed else None,
        executor_health={'job_types': {'robot_teaching': 1}}, stop_unconfirmed=False,
        executor_boot='example-boot', stop_generation=generation, module_lease_id='example-review',
        module_attestation={'station': 2}))


@pytest.mark.parametrize(('latest', 'generation', 'lease', 'has_alignment'), [
    ('test-teaching', 3, 'example-lease', True), ('test-teaching', 4, 'example-lease', False),
    ('test-new-job', 3, 'example-lease', False), ('test-teaching', 3, 'example-new-lease', False),
])
def test_managed_teacher_alignment_requires_current_ipc_evidence(console, monkeypatch, latest, generation,
                                                               lease, has_alignment):
    validation = dict(status='completed', validation_mode='fixed_z', id='example-capture', grasp_sha256='a' * 64)
    project = dict(project='teaching/example', validation=validation)
    binding = dict(source='ipc_station_hold', boot='example-boot', lease_id='example-lease', station=2, stop_generation=3)
    job = dict(job_id='test-teaching', state='done', outcome='succeeded', checkpoint={'station_binding': binding},
               result=dict(project=project, teaching_action='validate_move'))
    install_teacher_status(monkeypatch, job, latest=latest, generation=generation, lease=lease)
    call, _ = console
    status, result = call('/api/teacher-state?job=test-teaching')
    assert status == 200
    expected = dict(job_id='test-teaching', capture_id=validation['id'],
                    grasp_sha256=validation['grasp_sha256'], project=project['project'])
    assert result['descent_alignment'] == (expected if has_alignment else None)


def test_agv_page_can_select_and_release_robot_owner(console, monkeypatch):
    owner = None

    def select(link, body):
        nonlocal owner
        assert body['executor_owner'] == owner
        owner = body['owner']
        return link.status()

    monkeypatch.setattr(ExecutorLink, 'select_owner', select)
    monkeypatch.setattr(ExecutorLink, 'status', lambda _: dict(disconnected(), owner=owner))
    call, _ = console
    for requested in (ROBOT_OWNER, None):
        body = dict(action='claim_owner', owner=requested, executor_owner=owner,
                    request_id=f'test-owner-{requested}', review_cursor=call('/api/agv')[1]['review_cursor'])
        assert call('/api/agv', body)[0] == 403
        with monkeypatch.context() as enrolled:
            enrolled.setattr(Handler, 'operator_has_key', lambda _: True)
            status, result = call('/api/agv', body)
        assert status == 200, result
        assert result['owner'] == requested


@pytest.mark.parametrize('action', ('manual', 'collect'))
def test_managed_calibration_exposes_manual_capture_only_for_manual_jobs(action):
    pending = {'id': 1, 'kind': 'manual' if action == 'manual' else 'motion'}
    job = dict(job_id='test-calibration', state='waiting',
               result={'calibration_action': action}, pending=pending)
    link = SimpleNamespace(
        robot_client=SimpleNamespace(request=lambda _: {'job': job}),
        _call_ipc=lambda call, path: call(path),
    )
    link.robot_job_snapshot = lambda ident: ExecutorLink.robot_job_snapshot(link, ident)
    result = ExecutorLink.robot_job(link, 'status', {'job_id': 'test-calibration'})
    assert result['pending'] == pending
    assert result['result']['calibration_action'] == action
    assert result.get('auto_action') == (None if action == 'manual' else action)


@pytest.mark.parametrize('provider', ['basler', 'hikrobot'])
def test_module_defaults_use_the_installation_profile(console, tmp_path, provider):
    root = tmp_path / 'data'
    (root / 'example-fit.json').write_text('{}')
    profile = {
        'calibration': {'session': 'sessions/example', 'camera_fps': 12, 'unused_field': 'ignore'},
        'teacher': {'project': 'teaching/example', 'calibration': 'example-fit.json',
                    'robot_ip': '192.0.2.20', 'camera_provider': provider, 'tcp': [0.1] * 6,
                    'motion_model': 'full', 'target': {'board': 'Example board'}},
        'scene': {'tanks': [{'id': 'Tank01', 'anchor_m': [0, 0, 0]}]},
    }
    (root / 'site-profile.json').write_text(json.dumps(profile))
    call, _ = console
    assert call('/api/calibration-defaults') == (200, {'session': 'sessions/example', 'camera_fps': 12})
    status, teacher = call('/api/teacher-defaults')
    assert status == 200
    assert teacher['tanks'] == ['Tank01']
    assert teacher['settings'] == {
        **teacher['settings'], **profile['teacher'],
        'calibration': str(root / 'example-fit.json'), 'project': str(root / 'teaching/example'),
        'target': {**teacher['settings']['target'], **profile['teacher']['target']},
    }
    profile['teacher']['project'] = '../outside'
    (root / 'site-profile.json').write_text(json.dumps(profile))
    assert call('/api/teacher-defaults')[0] == 400


def test_calibration_camera_presets_use_only_camera_fields(console, tmp_path):
    call, _ = console
    basler = dict(camera_provider='basler', serial='FAKE-B', intrinsics='lenses/b.json',
                  camera_fps=12, camera_exposure_us=6000, camera_gain_db=1.5)
    hikrobot = dict(camera_provider='hikrobot', serial='FAKE-H', intrinsics='lenses/h.json', camera_fps=2)
    profile = dict(session='sessions/example', serial='FAKE-OLD', camera_gain_db=False)
    profile['cameras'] = {
        'basler': dict(basler, session='other', robot_ip='192.0.2.1', extra='ignore'),
        'hikrobot': dict(hikrobot, camera_exposure_us=[123], camera_gain_db=True),
        'other': basler,
    }
    path = tmp_path / 'data/site-profile.json'
    path.write_text(json.dumps({'calibration': profile}))
    assert call('/api/calibration-defaults') == (200, {
        'session': 'sessions/example', 'serial': 'FAKE-OLD',
        'cameras': {'basler': basler, 'hikrobot': hikrobot},
    })

    profile['cameras'] = {'basler': hikrobot, 'hikrobot': 'invalid'}
    path.write_text(json.dumps({'calibration': profile}))
    assert call('/api/calibration-defaults') == (200, {'session': 'sessions/example', 'serial': 'FAKE-OLD'})


def test_failed_ipc_poll_clears_heartbeat_and_lease_readings(tmp_path, monkeypatch):
    from anodizing_web import executor_link

    clock = [100.0]
    monkeypatch.setattr(executor_link, 'feedback_clock', lambda: clock[0])
    monkeypatch.setattr(executor_link.Thread, 'start', lambda _: None)

    def offline(*_):
        raise OSError('Fixture IPC does not answer.')

    link = ExecutorLink(offline, tmp_path)
    link.cached.update(executor_reachable=True, heartbeat_age_s=1, lease_remaining_s=2, status_age_s=1)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
    assert (link.status()['heartbeat_age_s'], link.status()['lease_remaining_s']) == (1, 2)
    clock[0] += 500
    link._loop()
    state = link.status()
    assert state['executor_reachable'] is False
    assert state['status_age_s'] == 501
    assert (state['heartbeat_age_s'], state['lease_remaining_s']) == (None, None)


@pytest.mark.parametrize(('available', 'power_block'), (
    (True, None),
    (True, 'The UR10e program is paused.'),
    (False, None),
))
def test_ur_power_needs_an_enrolled_operator(tmp_path, monkeypatch, available, power_block):
    from anodizing_web import ipc_client

    monkeypatch.setenv('ANODIZING_STATION3_SOCKET', str(tmp_path / 'station.sock'))

    status = dict(reachable=True, mode='IDLE', program_state='STOPPED', text='Arm on, brakes locked', reason='',
                  actions=['arm_brakes'])
    if power_block is not None:
        status.update(program_state='PAUSED', block=power_block)
    requests = []

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path, payload, headers):
            self.ur = path.startswith('/v1/ur-')
            if self.ur:
                self.command = method == 'POST'
                requests.append((method, path, payload, headers.get('Authorization')))

        def getresponse(self):
            if not self.ur:
                raise OSError('IPC simulator is offline.')
            response = BytesIO(json.dumps(({} if self.command else status) if available else {'error': 'Unknown route.'}).encode())
            response.status = 200 if available else 404
            return response

        def close(self):
            pass

    key_file = tmp_path / 'operator-test.key'
    key_file.touch(mode=0o600)
    key_file.write_text('example_test_key_' * 3)
    monkeypatch.setattr(ipc_client, 'HTTPConnection', Connection)
    client = ipc_client.OperatorApp(18875, 'fixture-service-key')
    with Server(0, tmp_path / 'data', executor_client=client, operator_key_file=key_file) as server:
        with running_console(server) as call:
            assert call('/api/ur-power') == ((200, status) if available else
                                            (503, {'error': 'UR10e status is unavailable.'}))
            assert call('/api/ur-power', {'action': 'arm_off'})[0] == 403
            monkeypatch.setattr(Handler, 'operator_has_key', lambda _: True)
            assert call('/api/ur-power', {'action': 'arm_off'})[0] == (200 if available else 400)
    assert requests == [('GET', '/v1/ur-power', None, 'Bearer fixture-service-key'),
                        ('POST', '/v1/ur-power', '{"action": "arm_off"}', 'Bearer fixture-service-key')]


def test_console_instance_scopes_agv_and_variable_sequences_across_restart(tmp_path, monkeypatch):
    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)

    def offline(operation, body=None):
        raise OSError('IPC simulator is offline.')

    instances = []
    for _ in range(2):
        with Server(0, tmp_path / 'data', executor_client=offline) as server, running_console(server) as call:
            instance = call('/api/agv')[1]['console_instance']
            assert instance and instance == call('/api/state')[1]['agv']['console_instance']
            assert instance == call('/api/agv?ports=1')[1]['console_instance']
            assert instance != server.executor_link.session
            instances.append(instance)
    assert instances[0] != instances[1]


def test_console_without_gateway_identifies_each_restart_on_both_status_routes(tmp_path):
    instances = []
    for _ in range(2):
        with Server(0, tmp_path / 'data') as server, running_console(server) as call:
            state = call('/api/agv')[1]
            assert state['executor_reachable'] is False
            instance = state['console_instance']
            assert instance and instance == call('/api/state')[1]['agv']['console_instance']
            instances.append(instance)
    assert instances[0] != instances[1]


@pytest.fixture
def station(monkeypatch):
    from http.server import BaseHTTPRequestHandler
    from socketserver import ThreadingUnixStreamServer
    from threading import Event
    import tempfile

    page = SimpleNamespace(token='fixture_token', calls=[], fail=None, dev_mode=True, started=Event(), release=Event())

    class Page(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            payload = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            page.calls.append((self.path, self.headers, payload))
            code, mime, data = 200, 'application/json', b'{}'
            if self.path == '/' and page.fail and page.fail[0] == 403:
                code, mime, data = page.fail
            elif self.path == '/':
                mime = 'text/html'
                data = (f'<meta name="module-token" content="{page.token}">'
                        '<meta name="module-simulation" content="off">'
                        '<meta name="transfer-gateway" content="on">').encode()
            elif self.headers.get('X-Module-Token') != page.token:
                code = 403
            elif self.path == '/api/execution-review' and not page.dev_mode:
                code = 403
            elif page.fail == 'disconnect':
                return
            elif page.fail:
                code, mime, data = page.fail
            elif 'teacher-snapshot' in self.path:
                page.started.set()
                page.release.wait(4)
                mime, data = 'image/jpeg', b'\xff\xd8\x00'
            elif self.command == 'POST':
                code, data = 202, payload
            self.send_response(code)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_POST = do_GET

    with tempfile.TemporaryDirectory() as folder:
        path = folder + '/page'
        monkeypatch.setenv('ANODIZING_STATION3_SOCKET', path)
        with ThreadingUnixStreamServer(path, Page) as ipc:
            worker = Thread(target=ipc.serve_forever)
            worker.start()
            try:
                yield page
            finally:
                page.release.set()
                ipc.shutdown()
                worker.join()


@pytest.fixture
def enrolled(station, console):
    return enroll_browser(console)


def enroll_browser(console):
    call, stops = console
    port = call.port
    origin = f'http://dev.localhost:{port}'
    connection = HTTPConnection(str(IPv4Address(INADDR_LOOPBACK)), port, timeout=3)
    connection.request('POST', '/operator-key', 'key=' + 'example_test_key_' * 3,
                       {'Host': origin[7:], 'Origin': origin, 'Content-Type': 'application/x-www-form-urlencoded'})
    enrollment = json.loads(connection.getresponse().read())['enrollment']
    connection.close()
    headers = {'Origin': origin, 'X-Operator-Enrollment': enrollment}
    return lambda path, body=None, **kw: call(path, body, **{**headers, **kw})


SETTINGS = '/station3/api/settings'
STATUS = '/station3/api/status'
CONTROL = '/station3/api/teacher-control'
STOP = dict(action='stop', job_id='fixture-job')


def test_station_access(station, enrolled, console, monkeypatch):
    call, stops = console
    for path, body in [(SETTINGS, None), (STATUS, None), (CONTROL, STOP)]:
        assert call(path, body)[0] == 403
        assert enrolled(path, body, Origin='http://example.invalid')[0] == 403
        assert enrolled(path, body, Host='example.invalid')[0] == 403
    for path in ['/api/status', '/api/teacher-defaults', '/preview/ur10e-model.json',
                 '/station3/api/jobs/..', '/station3/api/jobs/%2fescape1', '/station3/api/jobs/short',
                 '/station3/api/agv', CONTROL, '/station3/api/../status']:
        assert enrolled(path)[0] == 404
    assert enrolled('/api/teacher-control', STOP)[0] == 404
    assert call('/api/agv', dict(action='send', command='stop', request_id='test-agv-stop'))[0] == 200
    assert stops
    monkeypatch.setattr('anodizing_web.server.time.time', lambda: 9999999999)
    assert enrolled(SETTINGS)[0] == 403
    assert station.calls == []


def test_station_full_cache_preserves_enrolled_browsers(station, enrolled, console, monkeypatch):
    import time
    from anodizing_web import server

    now = time.time()
    assert enrolled(SETTINGS)[0] == 200
    with monkeypatch.context() as short:
        short.setattr(server, 'OPERATOR_ENROLLMENT_SECONDS', 60)
        temporary = enroll_browser(console)
        assert temporary(SETTINGS)[0] == 200
    for _ in range(254):
        other = enroll_browser(console)
        assert other(SETTINGS)[0] == 200
    assert enrolled(STATUS)[0] == 200
    assert other(SETTINGS)[0] == 200
    assert enrolled(CONTROL, STOP) == (202, STOP)
    newcomer = enroll_browser(console)
    assert newcomer(SETTINGS)[0] == 503
    assert newcomer(STATUS)[0] == 403
    heartbeat = dict(STOP, action='heartbeat')
    assert enrolled(CONTROL, heartbeat) == (202, heartbeat)
    assert other(STATUS)[0] == 200
    monkeypatch.setattr(time, 'time', lambda: now + 120)
    assert temporary(STATUS)[0] == 403
    assert newcomer(SETTINGS)[0] == 200
    assert enrolled(CONTROL, STOP) == (202, STOP)


def test_station_restart(station, enrolled):
    assert enrolled(SETTINGS) == (200, dict(simulation_enabled=False, tank_transfer_configured=True))
    assert enrolled(STATUS, Cookie='fixture=1', Authorization='fixture', include_headers=True)[2]['Cache-Control'] == 'no-store'
    path, headers, _ = station.calls[-1]
    assert path == '/api/status'
    assert headers['Host'] == '127.0.0.1:18891'
    assert headers['Origin'] == 'http://127.0.0.1:18891'
    assert not {'cookie', 'authorization', 'x-operator-enrollment'} & set(k.lower() for k in headers)
    station.token = 'new_fixture'
    assert enrolled(CONTROL, STOP) == (202, STOP)
    assert [c[0] for c in station.calls[-3:]] == ['/api/teacher-control', '/', '/api/teacher-control']
    assert enrolled(STATUS)[0] == 200
    assert enrolled(SETTINGS)[0] == 200
    assert enrolled(CONTROL, STOP) == (202, STOP)


def test_refused_review_keeps_teaching_stop_in_another_tab(station, enrolled):
    station.dev_mode = False
    assert enrolled(SETTINGS)[0] == 200
    review = {'confirmed': True, 'job_ids': ['fixtureA']}
    assert enrolled('/station3/api/execution-review', review)[0] == 403
    assert [c[0] for c in station.calls[-3:]] == ['/api/execution-review', '/', '/api/execution-review']
    assert enrolled(CONTROL, STOP) == (202, STOP)
    assert station.calls[-1][0] == '/api/teacher-control'


def test_station_review_requires_confirmation(station, enrolled):
    path = '/station3/api/execution-review'
    assert enrolled(SETTINGS)[0] == 200
    assert enrolled(path, {'confirmed': 1})[0] == 409
    review = {'confirmed': True, 'job_ids': ['fixtureA']}
    assert enrolled(path, dict(review, confirmed=1))[0] == 409
    assert enrolled(path, {'confirmed': True})[0] == 409
    assert enrolled(path, review) == (202, review)


def test_station_download_does_not_delay_stop_or_heartbeat(station, enrolled):
    from concurrent.futures import ThreadPoolExecutor
    assert enrolled(SETTINGS)[0] == 200
    with ThreadPoolExecutor() as pool:
        download = pool.submit(enrolled, '/station3/api/teacher-snapshot?project=a%2Fb')
        assert station.started.wait(2)
        for action in ('heartbeat', 'stop'):
            assert enrolled(CONTROL, dict(STOP, action=action))[0] == 202
        assert not download.done()
        station.release.set()
        assert download.result() == (200, b'\xff\xd8\x00')
    assert station.calls[1][0] == '/api/teacher-snapshot?project=a%2Fb'


def test_station_no_motion_or_replay(station, enrolled):
    assert enrolled(SETTINGS)[0] == 200
    for route, action in [('teaching', 'validate_move'), ('calibration', 'collect'),
                          ('manual-pick-place', 'PICK'), ('manual-control', 'confirm'), ('tool-power', 'on')]:
        assert enrolled('/station3/api/' + route, dict(STOP, action=action))[0] == 409
    assert len(station.calls) == 1
    body = dict(action='simulate', request_id='fixture-request')
    for _ in range(2):
        assert enrolled('/station3/api/calibration', body) == (202, body)
    station.fail = 'disconnect'
    assert enrolled(CONTROL, STOP)[0] == 503
    assert len(station.calls) == 4


def test_station_rejects_html_and_redirect(station, enrolled):
    for code in (302, 200):
        assert enrolled(SETTINGS)[0] == 200
        station.fail = code, 'text/html', b'<html>private</html>'
        status, body = enrolled(STATUS)
        assert status == 503 and 'private' not in str(body)


def test_station_routes_and_body_limits(station, enrolled):
    assert enrolled(SETTINGS)[0] == 200
    for path in ['/api/jobs/fixture-job', '/api/calibration-handoff?job=fixture-job&selection=result',
                 '/api/teacher-state?job=fixture-job', '/api/teacher-file?job=fixture-job&name=result.json',
                 '/preview/ur10e-model.json']:
        assert enrolled('/station3' + path)[0] == 200
        assert station.calls[-1][0] == path
    count = len(station.calls)
    assert enrolled(CONTROL, dict(STOP, job_id='../escape'))[0] == 400
    assert enrolled(CONTROL, dict(STOP, extra='x' * 32768))[0] == 400
    assert enrolled('/station3/api/teacher-file?job=%2Fescape1')[0] == 404
    assert enrolled(STATUS, {})[0] == 404
    root = next(parent for parent in Path(__file__).parents if (parent / 'calibration').is_dir())
    dist = root / 'calibration/src/anodizing-modules/app/anodizing_web/operator_dist'
    entry = next(name for name in json.loads((dist / 'asset-allowlist.json').read_text()) if name.endswith('.js'))
    assert enrolled('/dev/' + entry)[0] == 404
    assert len(station.calls) == count


def test_station_read_only_preparation_and_transfer(station, enrolled):
    assert enrolled(SETTINGS)[0] == 200
    for action in ('prepare', 'review_repeat'):
        body = dict(action=action, request_id='fixture-' + action)
        assert enrolled('/station3/api/manual-pick-place', body) == (202, body)
    stop = dict(action='stop', stop_id='fixture-transfer')
    assert enrolled('/station3/api/tank-transfer', stop) == (202, stop)
    station.fail = 403, 'application/json', b'{}'
    assert enrolled(SETTINGS)[0] == 403
    assert enrolled(STATUS)[0] == 403
    assert station.calls[-1][0] == '/'


def test_station_requires_valid_target_and_submission_ids(station, enrolled):
    assert enrolled(SETTINGS)[0] == 200
    assert enrolled(CONTROL, dict(action='heartbeat'))[0] == 400
    assert enrolled('/station3/api/teaching', dict(action='simulate', request_id='../fixture'))[0] == 400
    assert len(station.calls) == 1


def test_bundled_editor_never_serves_ipc_code(station, enrolled, console):
    call, _ = console
    base = '/dev/editor/'
    for name in ('tool-envelope.html?view=calibration', 'editor.js', 'tool-envelope.css',
                 'three-bundle.js', 'ur10e-visual.js', 'robot-three.js'):
        assert call(base + name)[0] == 404
    for name in ('ur10e-model.json', 'collision-scene.example.json'):
        assert call(base + name)[0] == 404
        assert call('/station3/preview/' + name)[0] == 403
    assert call(base + '../index.html')[0] == 404
    assert call('/preview/tool-envelope.html')[0] == 404
    for notice in ('UR-MODEL-NOTICE.txt', 'THREE-LICENSE.txt'):
        assert call('/preview/' + notice)[0] == 200
    assert not station.calls


def test_dev_home_enrollment_and_retired_switch(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('ANODIZING_STATION3_SOCKET', str(tmp_path / 'station.sock'))
    key_file = tmp_path / 'operator-test.key'
    key_file.touch(mode=0o600)
    key_file.write_text('example_test_key_' * 3)
    path = '/api/dev-pose-bypass'
    calls = []

    def client(operation, body=None):
        calls.append((operation, body))
        return {'approved': True}

    client.tls = object()
    client.key = 'fake-private-gateway'
    root = tmp_path / 'data'
    with Server(0, root, operator_key_file=key_file) as server, running_console(server) as call:
        enrolled = enroll_browser((call, []))
        link = SimpleNamespace(client=client)
        server.executor_link = link
        try:
            body = dict(enabled=True)
            assert call(path, body, Origin=f'http://dev.localhost:{call.port}')[0] == 403
            assert enrolled(path, body, Origin='http://elsewhere.invalid')[0] == 403
            assert enrolled(path, dict(enabled=1))[0] == 400
            assert enrolled(path, body)[0] == 400
            home = dict(dev_home=dict(boot='first', stop_generation=7))
            assert call(path, home, Origin=f'http://dev.localhost:{call.port}')[0] == 403
            client.key_path = tmp_path / 'missing.key'
            assert enrolled(path, home)[0] == 403
            assert not calls
            del client.key_path
            assert enrolled(path, home) == (200, {'approved': True})
            assert calls == [('dev-pose-bypass', home)]
            assert enrolled(path, dict(beep_muted=True))[0] == 200
            assert enrolled(path, dict(stop_limits=dict(ur_gap_s=4)))[0] == 200
            move = dict(nonce='move-test', joints=[1, 2, 3, 4, 5, 6], station=3)
            assert call(path, move, Origin=f'http://dev.localhost:{call.port}')[0] == 403
            assert enrolled(path, move) == (200, {'approved': True})
            assert calls[-1] == ('dev-pose-bypass', move)
            reset = dict(reset='homing', nonce='review')
            assert call(path, reset, Origin=f'http://dev.localhost:{call.port}')[0] == 403
            assert enrolled(path, reset) == (200, {'approved': True})
            assert calls[-1] == ('dev-pose-bypass', reset)
            link.status = lambda: dict(stop_unconfirmed=True)
            assert enrolled(path, dict(reset='pause', nonce='review'))[0] == 403
            assert calls[-1] == ('dev-pose-bypass', reset)
            link.status = lambda: dict(stop_unconfirmed=False)
            assert enrolled(path, dict(reset='pause', nonce='review')) == (200, {'approved': True})
            link.dev_review = lambda request: dict(reviewed=request['nonce'])
            assert enrolled(path, dict(reset='review', nonce='current')) == (200, {'reviewed': 'current'})
        finally:
            server.executor_link = None
    output = capsys.readouterr()
    assert client.key not in output.out + output.err
    with Server(0, root) as server, running_console(server) as call:
        assert call(path, body)[0] == 403


def test_stage_enrollment_and_reply(console, monkeypatch):
    call, _ = console
    path = '/api/calibration-stage'
    body = dict(action='start', job_id='job', params=dict(stage='preview'))
    assert call(path, body)[0] == 403
    def enrolled(handler):
        from threading import Lock
        handler.server.stage_lock = Lock()
        handler.server.stages = SimpleNamespace(
            start=lambda ident, params: dict(job_id=ident, **params),
            poll=lambda ident: dict(job_id=ident),
            reply=lambda ident, prompt, value: dict(job_id=ident, **prompt, value=value))
        return True
    monkeypatch.setattr(Handler, 'operator_has_key', enrolled)
    assert call(path, body) == (200, dict(job_id='job', stage='preview'))
    assert call(path, dict(action='poll',job_id='job')) == (200, dict(job_id='job'))
    assert call(path, dict(action='reply',job_id='job',prompt=dict(step_id='step'),value=False)) == (
        200, dict(job_id='job',step_id='step',value=False))


def test_managed_body_route(station, enrolled):
    assert enrolled(SETTINGS)[0] == 200
    for body in [dict(action='collect', request_id='body-test'), dict(action='answer', job_id='body-test')]:
        assert enrolled('/station3/api/body-calibration', body) == (202, body)
    assert enrolled('/station3/api/body-calibration', dict(action='replay'))[0] == 409


def test_late_submit(tmp_path):
    from threading import Lock
    from unittest.mock import Mock
    link = Mock(lock=Lock(), loop_path=tmp_path / 'loop.json')
    link.robot_lease = lease = {'lease_id': 'fixture'}
    link.request.side_effect = [{}, TimeoutError()]
    link._apply.return_value = dict(armed=True, armed_for=ROBOT_OWNER, stop_generation=1, module_attestation=True)
    job = dict(job_id='fixture01', state='accepted', outcome=None, result={}, checkpoint=None, error=None)
    link.robot_job_snapshot.return_value = dict(job=job)
    assert ExecutorLink._start_loop(link, {'stop_generation': 1}, {'job_id': 'fixture01', 'params': {'transfers': 2}}, lease) is link.status.return_value
    assert link.loop_run['job'] == job
    link.stop.assert_not_called()


@pytest.mark.parametrize('fault, stops', [(ValueError('The item is too long.'), 0), (OSError('Lost reply'), 1), (TimeoutError(), 1), (None, 1)])
def test_only_a_doubtful_arm_reply_makes_a_stop(tmp_path, fault, stops):
    from unittest.mock import Mock
    link = Mock(loop_path=tmp_path / 'loop.json')
    link.request.side_effect = [fault or {}]
    link._apply.return_value = dict(armed=False)
    link.line_link.failure_message.return_value = 'No reply.'
    with pytest.raises(ValueError):
        ExecutorLink._start_loop(link, {'stop_generation': 1}, {'job_id': 'fixture01', 'params': {'transfers': 2}}, {'lease_id': 'fixture'})
    assert link.stop.call_count == stops
    if stops:
        link.stop.assert_called_once_with(trigger_code='dev_arm_timeout' if isinstance(fault, TimeoutError) else 'dev_arm_reply')


@pytest.mark.parametrize('pose,step', [('travel', 'place'), ('open', 'pick'), ('close', 'pick'), ('open', 'place')])
def test_return_keeps_interrupted_loop(tmp_path, pose, step):
    from threading import Lock
    from unittest.mock import Mock
    link = Mock(lock=Lock(), loop_path=tmp_path / 'loop.json')
    link.robot_lease = lease = {'lease_id': 'fixture'}
    saved = link.saved_loop = dict(job_id='last-loop', params=dict(transfers=2))
    link.loop_path.write_text(json.dumps(saved))
    job = dict(job_id='last-loop', client_name=ROBOT_OWNER, state='stopped', outcome='stopped',
               result=dict(outcome='stopped'), checkpoint=dict(loop=dict(transfers=2, step=step)), error=None)
    link.loop_run = dict(saved, job=job)
    link.request.side_effect = [{}, dict(job_id='button', state='accepted', outcome=None, result={}, checkpoint=None, error=None)]
    link._apply.return_value = dict(armed=True, armed_for=ROBOT_OWNER, stop_generation=1, module_attestation=True)
    ExecutorLink._start_loop(link, {'stop_generation': 1}, {'job_id': 'button', 'params': {'pose': pose}}, lease)
    if pose == 'open' and step == 'place':
        assert json.loads(link.loop_path.read_text())['job_id'] == 'button'
        return
    assert json.loads(link.loop_path.read_text()) == saved
    assert link.loop_run['job_id'] == 'button'
    if pose != 'travel':
        for outcome in (None, 'failed'):
            link.loop_run['job']['outcome'] = outcome
            ExecutorLink._refresh_loop(link, dict(job=link.loop_run['job'], latest_job_id='button', latest_work_id='last-loop'))
            assert link.loop_run['job_id'] == 'button'
        link.loop_run['job']['outcome'] = 'succeeded'
    ExecutorLink._refresh_loop(link, dict(job=None, latest_job_id='other', latest_work_id='last-loop'))
    assert link.loop_run['job_id'] == 'button'
    link.robot_job_snapshot.return_value = dict(job=job)
    ExecutorLink._refresh_loop(link, dict(job=None, latest_job_id='button', latest_work_id='last-loop'))
    assert link.loop_run == dict(saved, job=job)


def test_handoff_sends_each_reviewed_generation():
    from unittest.mock import Mock
    link = Mock(manual=None)
    link.pulse.return_value = dict(boot='boot', session='console')
    link.request.return_value = dict(owner='agv-page', stop_generation=3)
    link._call_ipc.side_effect = [dict(stop_generation=4), dict(stop_generation=5)]
    ExecutorLink._select_owner(link, dict(executor_owner='agv-page', stop_generation=3), 'calibration',
                               {'agv-page': link.client, 'calibration': link.calibration_client})
    assert [(op, data.get('stop_generation')) for _, op, data in
            (call.args for call in link._call_ipc.call_args_list)] == [('release', 3), ('claim', 4)]


def test_write_timeout(monkeypatch):
    from anodizing_web import ipc_client
    from unittest.mock import Mock
    conn = Mock(side_effect=TimeoutError)
    monkeypatch.setattr(ipc_client, 'HTTPConnection', conn)
    client = ipc_client.Client(1, 'fixture')
    for op in ('submit', 'arm', 'disarm', 'connect', 'claim', 'release', 'reset_ack', 'stop', 'heartbeat', 'status'):
        with pytest.raises(TimeoutError):
            client(op)
        assert conn.call_args.kwargs['timeout'] == (.8 if op in ('stop', 'heartbeat', 'status') else 5)


def test_only_served_assets_remain():
    dist = Path(__file__).parents[1] / 'anodizing_web/operator_dist'
    assert {'assets/' + p.name for p in (dist / 'assets').iterdir()} == set(json.loads((dist / 'asset-allowlist.json').read_text()))


def test_bundle_matches_its_sources():
    dist = Path(__file__).parents[1] / 'anodizing_web/operator_dist'
    root = Path(__file__).parents[4]
    old = [name for name, value in json.loads((dist / 'sources.json').read_text()).items()
           if not (root / name).is_file() or sha256((root / name).read_bytes()).hexdigest() != value]
    assert not old, f'Run "npm run build" in operator-ui. The bundle is older than {old}.'
    extra = {f'assets/{path.name}' for path in (dist / 'assets').iterdir()} - set(json.loads((dist / 'asset-allowlist.json').read_text()))
    assert not extra, f'Delete these files of an old build. {extra}'



@pytest.mark.parametrize('action,passes', [('camera', True), ('camera-preview', True), ('manual', False), ('pose', True)])
def test_station_page_can_only_read_the_camera_and_the_pose(action, passes):
    from anodizing_web.station3_proxy import safe_submission
    assert bool(safe_submission('/api/calibration', dict(action=action))) is passes


def test_log_shows_only_a_slow_request(tmp_path, monkeypatch, capsys):
    get = Handler.do_GET
    monkeypatch.setattr(Handler, 'do_GET', lambda self: (time.sleep(1.1 if 'slow' in self.path else 0), get(self)))
    with Server(0, tmp_path / 'data') as server, running_console(server) as call:
        call('/api/quick')
        call('/api/slow?key=private')
    assert re.findall('Slow request.*', capsys.readouterr().out) == ['Slow request: GET /api/slow took 1.1 s, status 404']


def test_saved_boxes_proxy():
    from anodizing_web.station3_proxy import allowed, safe_submission

    path = '/api/calibration/scenes'
    assert allowed('/api/calibration/box-view', 'input=%7B%7D', 'GET')
    assert not allowed('/api/calibration/box-view', '', 'POST')
    assert allowed('/api/calibration/files', '', 'GET') and not allowed('/api/calibration/files', '', 'POST')
    assert allowed(path, '', 'GET')
    assert not allowed(path, '', 'POST')
    assert not allowed(path + '/other', '', 'GET')
    for action in ('scene-replace', 'scene-delete', 'scene-rename', 'tank-boxes', 'tank-check', 'item-box', 'camera-save', 'camera-delete', 'tool-save', 'tool-delete'):
        assert safe_submission('/api/calibration', dict(action=action))
        assert not safe_submission('/api/teaching', dict(action=action))
    for action in ('scene-copy', 'scene-move', 'plan', 'collect'):
        assert not safe_submission('/api/calibration', dict(action=action))


def test_console_passes_teaching_reads_but_no_motion():
    from anodizing_web.station3_proxy import safe_submission
    for action in ('simulate', 'read_tcp', 'configure', 'capture', 'teach', 'locate', 'save_location', 'capture_validation', 'review_validation'):
        assert safe_submission('/api/teaching', dict(action=action))
    for action in ('validate_move', 'return_observation', 'vertical_descent', None):
        assert not safe_submission('/api/teaching', dict(action=action))
    for action in ('prepare', 'review_repeat', 'read_travel', 'save_travel'):
        assert safe_submission('/api/manual-pick-place', dict(action=action))
    for action in ('PICK', 'PLACE', 'TRAVEL', 'REPEAT'):
        assert not safe_submission('/api/manual-pick-place', dict(action=action))


def test_travel_without_a_deadline_still_uses_the_wired_route():
    from anodizing_web import executor_link
    health = dict(protocol=executor_link.PROTOCOL, manual_travel_until=None, manual_travel_unlimited=True)
    state = dict(executor_health=health, executor_control_compatible=True, controller_lease_remaining_s=3,
                 recovery_required=False)
    link = SimpleNamespace(cached=state, _remote_pending=lambda: False, identity='operator',
                           sampled=executor_link.feedback_clock(), poll_failed_at=0)
    assert ExecutorLink._motion_reason(link) is None
    health['manual_travel_unlimited'] = False
    assert 'disabled' in ExecutorLink._motion_reason(link)


def test_restarted_console_recovers_its_idle_robot_lease_for_agv():
    from unittest.mock import Mock
    link = object.__new__(ExecutorLink)
    link.manual = link.robot_lease = None
    link.pulse = Mock(return_value=dict(boot='boot', session='console'))
    link.request = Mock(return_value=dict(owner='dev-console-robot', stop_generation=3, armed=False))
    link.robot_client, link.client, link._apply, link.status = Mock(), Mock(), Mock(), Mock()
    link._call_ipc = Mock(side_effect=[dict(boot='boot', owner='dev-console-robot', lease_id='ours'),
                                      dict(stop_generation=4), dict(stop_generation=4)])
    link._select_owner(dict(executor_owner='dev-console-robot', executor_boot='boot',
                            executor_session='console', stop_generation=3), 'agv-page',
                       {'dev-console-robot': link._select_robot_owner, 'agv-page': link.client})
    assert [call.args for call in link._call_ipc.call_args_list] == [
        (link.robot_client.request, 'claim', {}),
        (link.robot_client.request, 'release', dict(lease_id='ours')),
        (link.client, 'claim', dict(boot='boot', session='console', stop_generation=4))]


@pytest.mark.parametrize('failure', ['dev_job_save', 'dev_job_reply', 'dev_teaching_lost'])
def test_automatic_stop_cause(tmp_path, failure):
    from threading import Lock
    from unittest.mock import Mock
    link = Mock(lock=Lock(), teacher_lock=Lock(), loop_path=tmp_path / 'loop.json')
    if failure == 'dev_teaching_lost':
        link.teacher_supervision = dict(deadline=0, job_id='fixture')
        link.closing.is_set.return_value = False
        ExecutorLink._watch_teacher(link, link.teacher_supervision)
        link.stop.assert_called_once_with({'job_id': 'fixture'}, trigger_code=failure)
        return
    if failure == 'dev_job_save':
        link.loop_path = tmp_path / 'missing' / 'file'
    link.robot_lease = lease = {'lease_id': 'fixture'}
    link.request.side_effect = [{}, TimeoutError()]
    link.robot_job_snapshot.side_effect = OSError()
    link._apply.return_value = dict(armed=True, armed_for=ROBOT_OWNER, stop_generation=1, module_attestation=True)
    with pytest.raises(OSError):
        ExecutorLink._start_loop(link, {'stop_generation': 1}, {'job_id': 'fixture01', 'params': {}}, lease)
    link.stop.assert_called_once_with(trigger_code=failure)


def test_teacher_hidden_stop():
    from unittest.mock import Mock
    from anodizing_web.gateway_adapter import GatewayAdapter
    link, offline = Mock(), Mock()
    offline.owner.jobs = {}
    link.stop.return_value = dict(received=True, confirmed=True)
    body = dict(job_id='fixture', action='stop', supervision_lost=True)
    GatewayAdapter(link, offline).stop('/api/teacher-control', body)
    link.stop.assert_called_once_with(body, trigger_code='dev_teaching_lost')

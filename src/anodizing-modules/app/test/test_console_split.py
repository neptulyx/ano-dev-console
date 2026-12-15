from contextlib import contextmanager
from http.cookies import SimpleCookie
from http.client import HTTPConnection
from io import BytesIO
from ipaddress import IPv4Address
import json
from pathlib import Path
from socket import INADDR_LOOPBACK
from threading import Thread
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


def test_serves_the_three_pages_from_the_pinned_bundle(console):
    call, _ = console
    root = next(parent for parent in Path(__file__).parents if (parent / 'calibration').is_dir())
    dist = root / 'calibration/src/anodizing-modules/app/anodizing_web/operator_dist'
    entry = next(name for name in json.loads((dist / 'asset-allowlist.json').read_text())
                 if name.endswith('.js'))
    for path in ['/calibration', '/teaching', '/pick-place']:
        status, page = call(path)
        assert status == 200
        assert f'/dev/{entry}'.encode() in page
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


def test_simulated_agv_status_issues_browser_enrollment(tmp_path, monkeypatch):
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
def test_ur_power_is_read_only_even_for_an_enrolled_operator(tmp_path, monkeypatch, available, power_block):
    from anodizing_web import ipc_client

    status = dict(reachable=True, mode='IDLE', program_state='STOPPED')
    if power_block is not None:
        status.update(program_state='PAUSED', block=power_block)
    requests = []

    class Connection:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path, payload, headers):
            self.ur = path.startswith('/v1/ur-')
            if self.ur:
                requests.append((method, path, payload, headers.get('Authorization')))

        def getresponse(self):
            if not self.ur:
                raise OSError('IPC simulator is offline.')
            response = BytesIO(json.dumps(status if available else {'error': 'Unknown route.'}).encode())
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
            assert call('/api/ur-power', {'action': 'shutdown'})[0] == 403
            monkeypatch.setattr(Handler, 'operator_has_key', lambda _: True)
            assert call('/api/ur-power', {'action': 'shutdown'})[0] == 404
    assert requests == [('GET', '/v1/ur-power', None, 'Bearer fixture-service-key')]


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

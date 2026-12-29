"""Explicit offline pair checks. Set PYTHONPATH to the console app and executor src."""
from contextlib import closing
from secrets import token_bytes, token_hex
from threading import Event, Thread

import pytest

from anodizing_executor import operator_approval
from anodizing_executor.executor import Executor, FakeDevices
from anodizing_executor.executor_http import control_listener
from anodizing_web.executor_link import ExecutorLink
from anodizing_web.ipc_client import OperatorApp


def test_operator_lease_over_loopback(tmp_path):
    calls = []
    polled = Event()

    class Probe(OperatorApp):
        def __call__(self, operation, *args, **kwargs):
            calls.append(operation)
            reply = super().__call__(operation, *args, **kwargs)
            if operation == 'status' and calls.count('status') >= 2:
                polled.set()
            return reply

    token = token_hex(32)
    with closing(Executor(tmp_path / 'ipc', FakeDevices())) as ipc, control_listener(0, ipc, token) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with closing(ExecutorLink(Probe(server.server_port, token), tmp_path / 'console')) as link:
                assert polled.wait(6), calls
                assert calls.count('heartbeat') >= 2, calls
                assert link.pulse()['boot'] == ipc.boot
        finally:
            server.shutdown()
            thread.join()


def test_staff_signature_covers_robot_observation(monkeypatch):
    monkeypatch.setattr(operator_approval, 'time', lambda: 100)
    key = token_bytes(32)
    review = dict(protocol=2, boot='boot', session='session', stop_generation=1, request_id='fixture-review',
                  stop_id='fixture-ticket', ticket_generation=1, confirmed=True)

    def sign(observed):
        return operator_approval.seal(key, dict(review, robot_observed_stopped=observed),
                                      'nonce', 'a' * 32, operation='staff_stop')

    if sign(True) == sign(False):
        pytest.fail('The signature does not cover the robot observation.')


def test_stop_lookup_has_its_own_sequence(tmp_path):
    with closing(Executor(tmp_path, FakeDevices())) as ipc:
        ipc.stop({'stop_id': 'fixture-ticket'})
        first = ipc.status()
        lookup = ipc.status(stop_id='fixture-ticket')
        assert lookup['requested_stop']['stop_id'] == 'fixture-ticket'
        assert lookup['snapshot_seq'] > first['snapshot_seq'] > 0
        assert ipc.status()['snapshot_seq'] > lookup['snapshot_seq']


def test_controller_sequence_and_boot(tmp_path):
    now = 10

    def clock():
        return now

    with closing(Executor(tmp_path, FakeDevices(clock=clock), clock=clock)) as ipc:
        meta = ipc.health()
        assert (meta['heartbeat_s'], meta['lease_s']) == (1, 3)
        identity = dict(session='fixture-first', boot=ipc.boot, protocol=meta['protocol'])
        assert ipc.heartbeat(dict(identity, sequence=1))['lease_valid']
        ipc.control('connect', identity)
        assert ipc.control('arm', dict(identity, stop_generation=ipc.generation))['armed']
        now += 1
        assert ipc.heartbeat(dict(identity, sequence=2))['lease_valid']
        now += 2
        for sequence in (2, 1):
            assert ipc.heartbeat(dict(identity, sequence=sequence))['lease_valid']
        with pytest.raises(ValueError):
            ipc.heartbeat(dict(identity, session='fixture-second', sequence=3))
        now += 1
        assert not ipc.heartbeat(dict(identity, sequence=2))['lease_valid']
        assert not ipc.status()['armed']
    with closing(Executor(tmp_path, FakeDevices(clock=clock), clock=clock)) as restarted:
        assert restarted.boot != identity['boot']
        with pytest.raises(ValueError):
            restarted.heartbeat(dict(identity, sequence=4))


@pytest.mark.parametrize('blocked', ['device', 'history'])
def test_stop_interrupts_capture_and_late_arm_cannot_restore_control(tmp_path, monkeypatch, blocked):
    from concurrent.futures import ThreadPoolExecutor
    from time import monotonic, sleep
    from anodizing_web.executor_link import feedback_clock

    devices = FakeDevices()
    entered, release = Event(), Event()

    def pause():
        if not entered.is_set():
            entered.set()
            assert release.wait(5)

    class History(dict):
        def values(self):
            pause()
            return super().values()

    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)
    root = tmp_path / 'console'
    root.mkdir()
    with closing(Executor(tmp_path / 'ipc', devices)) as ipc, closing(ExecutorLink(ipc.dispatch, root)) as link:
        identity = dict(boot=ipc.boot, protocol=ipc.health()['protocol'], session=link.session)
        ipc.heartbeat(dict(identity, sequence=1))
        ipc.control('connect', identity)
        armed = ipc.control('arm', dict(identity, stop_generation=ipc.generation))
        assert link._apply(armed, identity, ipc.health())['armed']
        read = devices.status

        def delayed():
            sample = read()
            pause()
            return sample

        if blocked == 'device':
            monkeypatch.setattr(devices, 'status', delayed)
        else:
            ipc.gateway.raw_access.snapshots = History()
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = pool.submit(ipc.status, recent=True)
            try:
                assert entered.wait(2)
                delivery = pool.submit(link.stop, dict(stop_id='fixture-interrupt'))
                deadline = monotonic() + 1
                while devices.armed and monotonic() < deadline:
                    sleep(.01)
                assert not devices.armed and not pending.done()
            finally:
                release.set()
            delivery.result(timeout=2)
            stopped = pending.result(timeout=2)
        assert stopped['snapshot_seq'] > armed['snapshot_seq']
        assert not stopped['armed']
        # The device pause holds a pre-Stop sample. The history pause delays sampling.
        assert stopped['device']['armed'] is (blocked == 'device')
        assert stopped['stop']['stop_id'] == 'fixture-interrupt'
        link._apply(stopped, identity, ipc.health())
        assert link._apply(armed, acquired_at=feedback_clock()) is None
        assert not link.status()['armed']
        link._poll_failed()
        with pytest.raises(ValueError):
            link.pulse()
        with pytest.raises(ValueError):
            link._apply(dict(stopped, device=None, snapshot_seq=stopped['snapshot_seq'] + 1),
                        acquired_at=feedback_clock() + .1)
        fresh = ipc.status()
        assert fresh['device']['armed'] is False
        assert link._apply(fresh, acquired_at=feedback_clock() + .2) is None
        state = link.status()
        assert not state['executor_reachable'] and not state['armed']
        assert state['lease_remaining_s'] is None
        assert state['executor_stop_delivery']['stop_id'] == 'fixture-interrupt'
        assert state['stop_unconfirmed']


def test_priority_stop_and_signed_review_over_loopback(tmp_path):
    from time import monotonic, sleep
    from anodizing_executor.executor_http import Loopback, control_handler
    from anodizing_executor.executor_lan import HttpsListener

    class PriorityLoopback(Loopback):
        peer = None
        admit_stop = HttpsListener.admit_stop

    def wait_for(read):
        end = monotonic() + 6
        while monotonic() < end:
            if value := read():
                return value
            sleep(.01)
        pytest.fail('Timed out waiting for the fake IPC or its console poll.')

    devices = FakeDevices()
    devices.stop_robot = lambda: False
    key, token = token_bytes(32), token_hex(32)
    with closing(Executor(tmp_path / 'ipc', devices, approval_key=key)) as ipc, \
            control_listener(0, ipc, token) as main, \
            PriorityLoopback(0, control_handler(ipc, token, stop_only=True)) as priority:
        servers = [main, priority]
        threads = [Thread(target=s.serve_forever) for s in servers]
        for thread in threads:
            thread.start()
        try:
            client = OperatorApp(main.server_port, token)
            urgent = OperatorApp(priority.server_port, token)
            root = tmp_path / 'console'
            root.mkdir()
            with closing(ExecutorLink(client, root, stop_client=urgent, approval_key=key)) as link:
                wait_for(lambda: link.status().get('executor_session'))
                identity = link.pulse()
                state = link.request('connect', identity)
                assert link.request('arm', dict(identity, stop_generation=state['stop_generation']))['armed']
                ticket = link.stop({'stop_id': 'fixture-priority'})
                assert ticket['received'] and link.stop_primary_failure is None
                wait_for(lambda: link.status().get('staff_stop_available'))
                review = link.status()
                assert review['stop_unconfirmed'] and not review['armed']
                assert review['executor_stop']['devices']['robot']['required']
                body = dict(action='staff_stop', request_id='fixture-review', confirmed=True,
                            executor_session=review['executor_session'], executor_boot=review['executor_boot'],
                            stop_generation=review['stop_generation'], stop_id=ticket['stop_id'],
                            ticket_generation=ticket['generation'])
                with pytest.raises(ValueError):
                    link.submit(body, browser_enrollment='a' * 32, approval_key=key)
                assert link.status()['stop_unconfirmed']
                link.submit(dict(body, request_id='fixture-both', robot_observed_stopped=True),
                            browser_enrollment='a' * 32, approval_key=key)
                wait_for(lambda: not link.status()['stop_unconfirmed'])
                assert link.status()['executor_stop']['devices']['robot']['confirmed']
            with closing(ExecutorLink(client, root, stop_client=urgent, approval_key=key)) as restarted:
                report = restarted.stop_intent['report']
                assert report['confirmed'] and report['stop_id'] == ticket['stop_id']
        finally:
            for server in servers:
                server.shutdown()
            for thread in threads:
                thread.join()


def test_retired_boot_cannot_restore_arm_or_replace_stop_lookup(tmp_path, monkeypatch):
    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)
    root = tmp_path / 'console'
    root.mkdir()
    with closing(ExecutorLink(None, root)) as link:
        with closing(Executor(tmp_path / 'ipc', FakeDevices())) as old:
            meta = old.health()
            identity = dict(session=link.session, boot=old.boot, protocol=meta['protocol'])
            old.heartbeat(dict(identity, sequence=1))
            old.control('connect', identity)
            armed = old.control('arm', dict(identity, stop_generation=old.generation))
            assert link._apply(armed, identity, meta)['armed']
            old.stop(dict(stop_id='old-ticket'))
            delayed = old.status(stop_id='old-ticket')
        with closing(Executor(tmp_path / 'ipc', FakeDevices())) as current:
            assert current.boot != old.boot
            devices = current.devices
            devices.stop_robot = lambda: False
            current.stop(dict(stop_id='current-ticket'))
            lookup = current.status(stop_id='current-ticket')
            assert lookup['requested_stop']['stop_id'] == 'current-ticket'
            link._apply(lookup, None, current.health(), stop_lookup='current-ticket')
            for reply, ticket in [(armed, None), (delayed, 'old-ticket')]:
                state = link._apply(reply, identity, meta, stop_lookup=ticket)
                assert state['executor_boot'] == current.boot
                assert state['executor_stop']['stop_id'] == 'current-ticket'
                assert state['stop_unconfirmed'] and not state['armed']
                with pytest.raises(ValueError):
                    link.pulse()


@pytest.mark.parametrize('fault', [None, 'reply', 'arm', 'submit', 'continue'])
def test_loop_claim_arm_submit_and_reload(tmp_path, monkeypatch, fault):
    from types import SimpleNamespace
    from anodizing_executor import pick_place_loop
    from anodizing_executor.module_tokens import ModulePrincipal
    from anodizing_web.executor_link import ROBOT_OWNER

    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)
    monkeypatch.setattr(pick_place_loop, 'adapter', lambda *_: SimpleNamespace(
        recipe=SimpleNamespace(summary={'recipe_sha256': 'fixture'})))
    ran = Event()

    def sequence(ipc, handle, plan, checkpoint, guard):
        guard()
        checkpoint['loop'].update(step='done', completed=2, reply='Open')
        ipc._checkpoint(handle.job_id, checkpoint)
        ran.set()

    monkeypatch.setattr(pick_place_loop, 'sequence', sequence)
    with closing(Executor(tmp_path / 'ipc', FakeDevices(), gateway_enabled=True)) as ipc:
        principal = ModulePrincipal(ROBOT_OWNER, 'fixture', frozenset({'jobs', 'read', 'robot'}))
        ipc.devices.tank_stations = {'1': 2, '2': 3}

        submissions = []
        lookups = []

        def controller(operation, body=None):
            reply = ipc.gateway(operation, body)
            if operation == 'arm' and fault == 'arm':
                raise OSError('Lost Arm reply')
            return reply

        class Robot:
            def request(self, operation, body=None):
                if operation.startswith('status?'):
                    body = dict(job_id=operation.split('=')[1])
                    operation = 'status'
                    lookups.append(body['job_id'])
                if operation == 'submit':
                    submissions.append(body['job_id'])
                    if fault == 'submit':
                        raise OSError('Lost submission')
                reply = ipc.gateway(operation, body, principal=principal)
                if operation == 'submit' and fault == 'reply':
                    raise OSError('Lost submit reply')
                return reply

        root = tmp_path / 'console'
        root.mkdir()
        with closing(ExecutorLink(controller, root, robot_client=Robot())) as link:
            link.job_gateway = True
            meta = dict(ipc.health(), simulated=False)
            identity = dict(session=link.session, boot=ipc.boot, protocol=meta['protocol'])
            ipc.gateway('heartbeat', dict(identity, sequence=1))
            ipc.gateway('connect', identity)
            state = link._apply(ipc.gateway('status'), identity, meta)
            assert state['stop_auto_confirm'] is False
            assert state['loop_available'] and not state['robot_step_available']
            review = dict(executor_boot=ipc.boot, executor_session=link.session,
                          executor_owner=None, stop_generation=ipc.generation)
            state = link.select_owner(dict(review, owner=ROBOT_OWNER))
            link.heartbeat_sequence = 2
            link._renew_robot_lease(link.robot_lease)
            params = dict(project='A', place_project='B', station_a=2, station_b=3,
                          tank_a=1, tank_b=2, transfers=2)
            review.update(stop_generation=state['stop_generation'], executor_owner=ROBOT_OWNER, action='arm', armed=True,
                          module_attestation=dict(owner=ROBOT_OWNER, confirmed=True, operator='operator',
                                                  lease_id=state['module_lease_id'],
                                                  loop=dict(job_id='fixture-loop', params=params, tanks_clear_equipment_off=True)))
            with pytest.raises(ValueError, match='Select Sign in'):
                link.submit(review)
            with monkeypatch.context() as stale:
                stale.setattr(link, 'feedback_sampled', link.feedback_sampled - 10)
                with pytest.raises(ValueError, match='idle state'):
                    link.submit(review, browser_enrollment='a' * 32)
            assert not ipc.armed and not ran.is_set()
            if fault in ('arm', 'submit', 'continue'):
                if fault == 'continue':
                    params['continue_from'] = 'stale'
                with pytest.raises((OSError, ValueError)):
                    link.submit(review, browser_enrollment='a' * 32)
                assert submissions == ([] if fault == 'arm' else ['fixture-loop'])
                assert not ipc.accepted and not ran.is_set()
                assert not ipc.armed
                assert ipc.gateway('status')['stop']['stop_id'] == link.stop_intent['id']
                for number in range(3, 7):
                    if ipc.gateway('status')['owner'] == ROBOT_OWNER:
                        link.heartbeat_sequence = number
                        link._renew_robot_lease(link.robot_lease)
                    assert not ipc.armed
                assert link.loop_run is None
                return
            if fault == 'reply':
                with pytest.raises(OSError):
                    link.submit(review, browser_enrollment='a' * 32)
            else:
                link.submit(review, browser_enrollment='a' * 32)
            assert submissions == ['fixture-loop']
            if fault == 'reply':
                assert lookups == ['fixture-loop']
                assert link.loop_run['job']['job_id'] == 'fixture-loop'
                assert link.stop_intent is None
            assert ran.wait(2)
            for _ in range(100):
                if not ipc.gateway('status')['active_job_id']:
                    break
                Event().wait(.01)
            link._apply(ipc.gateway('status'), identity, meta)
            link._refresh_loop(ipc.gateway('status'))
            record = link.status()['pick_place_loop']
            assert record['params'] == params
            assert record['job']['checkpoint']['loop']['completed'] == 2
            assert record['job']['outcome'] == 'succeeded'
            with pytest.raises(ValueError):
                link.submit(review, browser_enrollment='a' * 32)
            assert ipc.accepted.count('fixture-loop') == 1


@pytest.mark.parametrize('action', ['staff_stop', 'clear_stop', 'take_back_control'])
def test_console_seals_reviewed_hold_for_executor(action, tmp_path, monkeypatch):
    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)
    key = token_bytes(32)
    identity = dict(protocol=2, boot='test-boot', session='test-session')
    request = dict(action=action, request_id='fixture-request', dev_reset='fixture-hold', confirmed=True,
                   connection_id=3, stop_generation=7, executor_boot=identity['boot'], executor_session=identity['session'],
                   executor_owner='module', module_lease_id='fixture-lease', operator='Dev console',
                   stop_id='fixture-stop', ticket_generation=7, robot_observed_stopped=True)
    status = dict(**identity, device=dict(connection_id=5), stop_generation=7, control_approval_nonce='nonce',
                  staff_stop_approval_nonce='nonce', stop=dict(stop_id='fixture-stop', generation=7))
    calls = []

    def send(op, body=None):
        if op != 'status':
            calls.append(op)
            assert body['dev_reset'] == 'fixture-hold'
            operator_approval.verify(key, body, ['nonce'], operation=action)
        return status

    with closing(ExecutorLink(None, tmp_path)) as link:
        link.job_gateway = True
        link.cached['executor_control_compatible'] = True
        link.connection_id, link.device_identity = 3, ('test-boot', 5)
        monkeypatch.setattr(link, 'pulse', lambda: dict(identity))
        monkeypatch.setattr(link, 'request', send)
        monkeypatch.setattr(link, '_apply', lambda *a, **kw: status)
        link.submit(request, browser_enrollment='a' * 32, approval_key=key)
    assert calls == [action]


def test_console_drops_stops_from_earlier_power_cycles(tmp_path, monkeypatch):
    """The console list of old Stops must empty before homing. A Stop of this boot must stay."""
    from time import monotonic, sleep
    from anodizing_web.executor_link import StopReceipt
    host = '33333333-3333-4333-8333-333333333333'
    monkeypatch.setattr('anodizing_executor.module_tokens._boot_id', lambda: host)
    (tmp_path / 'console').mkdir()
    token = token_hex(32)
    with closing(Executor(tmp_path / 'ipc', FakeDevices())) as ipc, control_listener(0, ipc, token) as server:
        ipc.host_boot = host
        old = [dict(stop_id=f'earlier-power-cycle-stop-{i}', boot=f'{i:032x}', source=None) for i in range(12)]
        for i, identity in enumerate(old):
            ipc.stop_records[i] = dict(identity, ipc_boot=None, generation=None, vehicle_id=None, state='retired')
        ipc.stop_records['now'] = dict(stop_id='this-power-cycle-stop', boot='f' * 32, source=None, ipc_boot=host, generation=1, vehicle_id=1, state='pending')
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with closing(ExecutorLink(OperatorApp(server.server_port, token), tmp_path / 'console')) as link:
                link._update_receipts([StopReceipt(r['stop_id'], r['boot'], None, None) for r in old])
                deadline = monotonic() + 8
                while any(r.stop_id.startswith('earlier') for r in link.unresolved or ()) and monotonic() < deadline:
                    sleep(.1)
                assert {r.stop_id for r in link.unresolved} == {'this-power-cycle-stop'}
        finally:
            server.shutdown()
            thread.join()


def test_console_accepts_a_visit_that_the_ipc_started(tmp_path):
    """Release Pause starts a visit on the IPC. The console has no record of it and must not send a Stop."""
    from time import monotonic, sleep
    (tmp_path / 'console').mkdir()
    token = token_hex(32)
    with closing(Executor(tmp_path / 'ipc', FakeDevices())) as ipc, control_listener(0, ipc, token) as server:
        ident = 'c' * 32
        ipc.owner.jobs[ident] = dict(id=ident, module='executor', state='done', result=dict(outcome='unknown'), executor_payload=dict(
            type='station_visit', version=1, params=dict(station=1), client_name='agv-page', resume=True))
        ipc.accepted.append(ident)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            with closing(ExecutorLink(OperatorApp(server.server_port, token), tmp_path / 'console')) as link:
                deadline = monotonic() + 8
                while link.status().get('executor_manual_job_id') != ident and monotonic() < deadline:
                    sleep(.05)
                sleep(.3)
                assert link.status()['executor_manual_job_id'] == ident
                assert not link.journal_fault and not ipc.stop_result
        finally:
            server.shutdown()
            thread.join()

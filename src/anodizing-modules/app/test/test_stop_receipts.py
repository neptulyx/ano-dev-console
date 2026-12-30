"""Stop recovery with a fake IPC transport."""
from contextlib import closing
from secrets import token_bytes
from threading import Event, Thread
from itertools import count

import pytest

from anodizing_web.executor_link import ExecutorLink
from anodizing_web.ipc_protocol import HEARTBEAT_S, PROTOCOL, STOP_PROOF_VERSION, stop_binding


def idle_link(tmp_path, monkeypatch, transport):
    for worker in ('_loop', '_write_stop_witnesses', '_retry_stops'):
        monkeypatch.setattr(ExecutorLink, worker, lambda self: None)
    sequence = count(2)

    def client(operation, body=None):
        response = transport(operation, body)
        if operation == 'status':
            return dict(response, snapshot_seq=next(sequence), session=link.session)
        return response

    link = ExecutorLink(client, tmp_path)
    return link


def staffed(ticket, operator):
    evidence = dict(stop_binding(ticket), operator=operator)
    return dict(ticket, confirmed=True, stop_proof='staffed', operator=operator, devices={
        'agv': dict(required=True, confirmed=True, evidence=evidence),
        'robot': dict(required=False),
    })


def status_transport_state(*, simulated=True, generation=0, receipt=None):
    device = dict(simulated=simulated, status_monotonic=11, connected=True, armed=False,
                  status_age_s=0, stale=False, status={'actual_speed_m_h': 0})
    meta = dict(boot='ipc-boot', protocol=PROTOCOL, job_types={'station_visit': 1}, simulated=simulated,
                motion_enabled=True, heartbeat_s=HEARTBEAT_S, lease_s=5, operator_snapshots=True)
    status = dict(boot='ipc-boot', session='test-session', armed=False, lease_valid=True,
                  stop_generation=generation, stop=receipt, job=None, active_job_id=None,
                  recovery_required=False, device=device, snapshot_seq=1, arming=False, position_lost=False,
                  operator_check=None, controller_lease_remaining_s=5, lease_remaining_s=5,
                  low_battery_override_remaining_s=0, arm_confirmation_remaining_s=None,
                  evidence_faults={}, wired_link_managed=False)
    if simulated:
        status['stop_proof_version'] = meta['stop_proof_version'] = STOP_PROOF_VERSION
    return status, meta


@pytest.mark.parametrize('contradiction', [
    'none', 'missing-proof', 'wrong-id', 'wrong-boot', 'wrong-source', 'missing-source',
    'newer-stop', 'recovery-required', 'position-lost', 'unidentified-source',
    'malformed-matching-boot', 'robot-uncertain',
])
def test_poll_reconciles_only_the_exact_retired_native_stop(tmp_path, monkeypatch, contradiction):
    tick = ExecutorLink._loop
    receipt = dict(boot='a' * 32, generation=1, stop_id='original-stop',
                   received=True, halt_attempted=True, confirmed=False)
    if contradiction == 'malformed-matching-boot':
        receipt['boot'] = 'not-a-valid-executor-boot'
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], stop_receipt_lookup=True, position_lost=False)
    health['boot'] = status['boot']
    lookups = []
    reply_fields = {} if contradiction == 'unidentified-source' else {'requested_stop': receipt}

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        if body is None:
            return dict(status)
        lookups.append(body)
        return dict(status, **reply_fields)

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())

    def poll():
        link.closing.clear()
        tick(link)
        return link.status()

    try:
        assert poll()['stop_unconfirmed']
        health['boot'] = 'b' * 32
        status.update(boot=health['boot'], stop_generation=0, stop=None)
        proof = dict(stop_id=receipt['stop_id'], boot=receipt['boot'], source=None)
        reply_fields = {'retired_stop': dict(proof)}
        if contradiction == 'missing-proof':
            reply_fields.clear()
        elif contradiction == 'wrong-id':
            reply_fields['retired_stop']['stop_id'] = 'different-stop'
        elif contradiction == 'wrong-boot':
            reply_fields['retired_stop']['boot'] = 'c' * 32
        elif contradiction == 'wrong-source':
            reply_fields['retired_stop']['source'] = 'm' * 16
        elif contradiction == 'missing-source':
            del reply_fields['retired_stop']['source']
        elif contradiction == 'newer-stop':
            newer = dict(receipt, boot=health['boot'], generation=1, stop_id='newer-stop')
            status.update(stop=newer, stop_generation=1)
            reply_fields['requested_stop'] = newer
        elif contradiction == 'recovery-required':
            status['recovery_required'] = True
        elif contradiction == 'position-lost':
            status['position_lost'] = True
        elif contradiction == 'robot-uncertain':
            status['robot_stop_uncertain'] = True

        if contradiction == 'malformed-matching-boot':
            assert poll()['stop_unconfirmed']
            return
        if contradiction != 'none':
            blocked = poll()
            assert blocked['stop_unconfirmed']
            assert blocked['armed'] is False
            if contradiction == 'newer-stop':
                assert blocked['executor_stop'] == newer
                assert poll()['stop_unconfirmed']
                proof = dict(stop_id=newer['stop_id'], boot=newer['boot'], source=None)
                health['boot'] = 'c' * 32
            elif contradiction == 'unidentified-source':
                # A current receipt is necessary to establish its namespace.
                status.update(boot=health['boot'], stop=receipt, stop_generation=1)
                old_boot = receipt['boot']
                receipt = dict(receipt, boot=health['boot'])
                status['stop'] = receipt
                reply_fields = {'requested_stop': receipt}
                assert poll()['stop_unconfirmed']
                proof['boot'] = receipt['boot']
                assert proof['boot'] != old_boot
                health['boot'] = 'c' * 32

        status.update(boot=health['boot'], stop=None, stop_generation=0,
                      recovery_required=False, position_lost=False, robot_stop_uncertain=False)
        reply_fields = {'retired_stop': proof}
        recovered = poll()
        earlier_unresolved = contradiction in ('newer-stop', 'unidentified-source')
        assert recovered['stop_unconfirmed'] is earlier_unresolved
        assert recovered['executor_stop'] is None
        assert recovered['armed'] is False
        assert bool(recovered['motion_block']) is earlier_unresolved
        assert lookups[0] == {'stop_id': 'original-stop'}
        assert {'stop_id': proof['stop_id']} in lookups[1:]
    finally:
        link.close()


def test_new_confirmed_stop_does_not_clear_retained_stop_when_position_lost(tmp_path, monkeypatch):
    tick = ExecutorLink._loop
    original = dict(boot='a' * 32, generation=1, stop_id='original-stop',
                    received=True, halt_attempted=True, confirmed=False)
    status, health = status_transport_state(generation=1, receipt=original)
    status.update(boot=original['boot'], stop_receipt_lookup=True, position_lost=False)
    health['boot'] = status['boot']

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        return dict(status, **({'requested_stop': status['stop']} if body else {}))

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())

    def poll():
        link.closing.clear()
        tick(link)
        return link.status()

    try:
        assert poll()['stop_unconfirmed']
        health['boot'] = 'b' * 32
        newer = staffed(dict(original, boot=health['boot'], stop_id='newer-stop'), 'IPC panel')
        status.update(boot=health['boot'], stop=newer, position_lost=True, recovery_required=True)
        assert poll()['stop_unconfirmed']
        status.update(position_lost=False, recovery_required=False)
        assert poll()['stop_unconfirmed']
    finally:
        link.close()


def test_service_restart_preserves_original_stop_retirement_identity(tmp_path, monkeypatch):
    tick = ExecutorLink._loop
    original = dict(boot='a' * 32, generation=1, stop_id='original-stop',
                    received=True, halt_attempted=True, confirmed=False)
    status, health = status_transport_state(generation=1, receipt=original)
    status.update(boot=original['boot'], stop_receipt_lookup=True, position_lost=False)
    health['boot'] = status['boot']
    identity = dict(stop_id=original['stop_id'], boot=original['boot'], source=None)
    reply_fields = {'requested_stop': original, 'stop_receipt_identity': identity}

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        return dict(status, **(reply_fields if body else {}))

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())

    def poll():
        link.closing.clear()
        tick(link)
        return link.status()

    try:
        assert poll()['stop_unconfirmed']
        health['boot'] = 'b' * 32
        restarted = dict(original, boot=health['boot'])
        status.update(boot=health['boot'], stop=restarted)
        reply_fields = {'requested_stop': restarted, 'stop_receipt_identity': identity}
        assert poll()['stop_unconfirmed']
        health['boot'] = 'c' * 32
        status.update(boot=health['boot'], stop=None, stop_generation=0,
                      recovery_required=False, position_lost=False)
        reply_fields = {'retired_stop': dict(stop_id=original['stop_id'], boot=original['boot'], source=None)}
        assert poll()['stop_unconfirmed'] is False
    finally:
        link.close()


@pytest.mark.parametrize('mismatch', ['id', 'boot', 'generation', 'source', 'missing', 'none', 'reviewed',
                                      'absent', 'same-boot', 'host-boot', 'known', 'record', 'lost', 'lost-proven', 'recovery', 'armed'])
def test_saved_receipts_need_exact_proof_after_console_restart(tmp_path, monkeypatch, mismatch):
    receipt = dict(boot='a' * 32, generation=1, stop_id='missing-stop',
                   received=True, halt_attempted=True, confirmed=False)
    identity = [receipt['stop_id'], receipt['boot'], receipt['generation'], None]
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], arming=False, stop_receipt_lookup=True, position_lost=False,
                  stop_lifecycle=dict(ipc_boot='first-boot', unconfirmed=True, pending=[identity]))
    health.update(boot=receipt['boot'], stop_lifecycle_version=1)
    tick = ExecutorLink._loop
    first = idle_link(tmp_path, monkeypatch, None)
    try:
        assert first._apply(status, meta=health)['stop_unconfirmed']
    finally:
        first.close()

    health['boot'] = 'b' * 32
    status.update(boot=health['boot'], stop_generation=0, stop=None,
                  stop_lifecycle=dict(ipc_boot='next-boot', unconfirmed=False, pending=[]))
    if mismatch == 'reviewed':
        status["stop_lifecycle"]["has_reviews"] = True
        status.update(position_lost=True)
    if mismatch == 'same-boot':
        status['boot'] = health['boot'] = receipt['boot']
        status['stop_generation'] = receipt['generation']
    if mismatch == 'host-boot':
        status['stop_lifecycle']['ipc_boot'] = receipt['boot']
    if mismatch in ('lost', 'lost-proven'):
        status.update(position_lost=True)
    if mismatch == 'recovery':
        status.update(recovery_required=True)
    if mismatch == 'armed':
        status.update(armed=True)
    proof = identity.copy()
    if mismatch in ('id', 'boot', 'generation', 'source'):
        index = ('id', 'boot', 'generation', 'source').index(mismatch)
        proof[index] = ('other-stop', 'c' * 32, 2, 'e' * 64)[index]

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        if body:
            assert body == {'stop_id': receipt['stop_id']}
            if mismatch == 'missing':
                return status
            if mismatch in ('absent', 'same-boot', 'host-boot', 'known', 'record', 'lost', 'recovery', 'armed'):
                reply = dict(status, stop_lifecycle=dict(status['stop_lifecycle'], reviewed=[], proven=[]))
                if mismatch == 'known':
                    reply['stop_lifecycle']['known'] = True
                if mismatch == 'record':
                    reply['stop_record'] = receipt
                return reply
            return dict(status, stop_lifecycle=dict(status['stop_lifecycle'],
                                                    reviewed=[proof] if mismatch == 'reviewed' else [], proven=[] if mismatch == 'reviewed' else [proof]))
        return status

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
    try:
        tick(link)
        assert link.status()['executor_reachable']
        # An open Operator check or a lost position does not make a proven Stop doubtful (12-23: the page hid the check until the Stop was closed).
        assert link.status()['stop_unconfirmed'] is (mismatch not in ('none', 'reviewed', 'absent', 'recovery', 'lost-proven'))
    finally:
        link.close()


def test_invalid_stop_receipt_journal_blocks_control(tmp_path, monkeypatch):
    (tmp_path / 'executor-stop-receipts.json').write_text('[["bad-record"]]')
    link = idle_link(tmp_path, monkeypatch, None)
    try:
        assert link.status()['stop_unconfirmed']
        assert link.journal_fault and 'executor-stop-receipts.json' in link.journal_fault
    finally:
        link.close()


@pytest.mark.parametrize('proof', [
    'group', 'wrong-id', 'wrong-boot', 'missing', 'lost-position', 'recovery', 'missing-robot-proof',
])
def test_prior_legacy_stop_needs_its_own_group_proof(tmp_path, monkeypatch, proof):
    tick = ExecutorLink._loop
    first = dict(boot='a' * 32, generation=1, stop_id='first-stop', received=True, halt_attempted=True, confirmed=False)
    second = dict(first, stop_id='second-stop', generation=2)
    state, health = status_transport_state(generation=1, receipt=first)
    health['boot'] = first['boot']
    state.update(boot=first['boot'], stop_receipt_lookup=True, position_lost=False, arming=False)

    def client(op, body=None):
        if op == 'health':
            return health
        if op == 'heartbeat':
            return dict(boot=state['boot'], lease_valid=True)
        assert op == 'status'
        if not body:
            return dict(state)
        if body['stop_id'] == state['stop']['stop_id']:
            return dict(state, requested_stop=state['stop'])
        assert body['stop_id'] == 'first-stop'
        earlier = dict(first, resolved_by={key: second[key] for key in ('boot', 'generation', 'stop_id')})
        if proof == 'wrong-id':
            earlier['stop_id'] = 'unrelated'
        if proof == 'wrong-boot':
            earlier['boot'] = 'b' * 32
        if proof == 'missing':
            earlier.pop('resolved_by')
        return dict(state, requested_stop=earlier)

    with closing(idle_link(tmp_path, monkeypatch, client)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())

        def poll():
            link.closing.clear()
            tick(link)
            return link.status()['stop_unconfirmed']

        assert poll()
        state.update(stop=second, stop_generation=2)
        assert poll()
        state.update(stop=staffed(second, 'IPC panel'),
                     position_lost=proof == 'lost-position', recovery_required=proof == 'recovery')
        if proof == 'missing-robot-proof':
            state['stop']['devices']['robot'] = dict(required=True, confirmed=False)
        assert poll() is (proof != 'group')


def test_new_stop_reaches_peer_while_prior_receipt_removal_waits_for_disk(tmp_path, monkeypatch):
    from anodizing_web import executor_link

    boot = 'a' * 32
    writing, release, second_sent = Event(), Event(), Event()
    write = executor_link.atomic_json

    def delayed_write(path, value, **kwargs):
        if path.name == 'executor-stop-receipts.json' and value == []:
            writing.set()
            assert release.wait(5)
        write(path, value, **kwargs)

    def transport(op, body):
        assert op == 'stop'
        if body['stop_id'] == 'second-stop':
            second_sent.set()
        return dict(body, boot=boot, generation=2 if second_sent.is_set() else 1,
                    received=True, halt_attempted=True, confirmed=False)

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        status, health = status_transport_state(generation=1)
        status.update(boot=boot, position_lost=False, stop_receipt_lookup=True)
        link._apply(status, dict(boot=boot, session=status['session']), dict(health, boot=boot))
        first = link.stop({'stop_id': 'first-stop'})
        proof = staffed(first, 'Dev console')
        status.update(stop=proof, requested_stop=proof)
        monkeypatch.setattr(executor_link, 'atomic_json', delayed_write)
        save = Thread(target=link._observe_stop_status, args=(link._pending_stop(), status))
        send = Thread(target=link.stop, args=({'stop_id': 'second-stop'},))
        save.start()
        try:
            assert writing.wait(2)
            send.start()
            assert second_sent.wait(1), 'Receipt storage blocked the next Stop'
        finally:
            release.set()
            save.join(5)
            if send.ident is not None:
                send.join(5)
        assert link.status()['stop_unconfirmed']
        assert link._pending_stop()['id'] == 'second-stop'


def test_staffed_confirmation_keeps_the_console_stop_warning_when_position_is_lost(tmp_path, monkeypatch):
    boot = 'a' * 32
    status, health = status_transport_state()
    status.update(boot=boot, position_lost=True, stop_receipt_lookup=True)
    health['boot'] = boot

    def transport(operation, body=None):
        if operation == 'stop':
            return dict(body, boot=boot, generation=1, received=True, halt_attempted=True, confirmed=False)
        assert operation == 'status'
        if body:
            assert body == {'stop_id': 'console-stop'}
            return dict(status, requested_stop=status['stop'])
        return status

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        status['session'] = link.session
        link._apply(status, dict(boot=boot, session=link.session), health)
        assert link.status()['position_lost']
        first = link.stop({'stop_id': 'console-stop'})
        assert not first['confirmed']
        status.update(stop=staffed(first, 'Dev console'), stop_generation=1)
        state = link._reconnect_stop()
        assert state['position_lost'] and state['stop_unconfirmed']
        with pytest.raises(ValueError, match='Stop is unconfirmed'):
            link.request('arm', {})


def test_dev_mode_follows_current_ipc_sample_only(tmp_path, monkeypatch):
    from anodizing_web import executor_link

    clock = [100.]
    monkeypatch.setattr(executor_link, 'feedback_clock', lambda: clock[0])
    status, meta = status_transport_state()
    status.update(dev_mode=True, dev_pose_bypass=dict(enabled=True, revision=1, reason='development'))
    sequence = count(1)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        def apply(**changes):
            return link._apply(dict(status, snapshot_seq=next(sequence), **changes), meta=meta)

        assert 'dev_pose_bypass' not in apply()
        assert 'dev_bypass_allowed' not in apply(dev_bypass_allowed=True)
        holds = dict(items=[dict(id='homing')], events=[], nonce='review')
        assert apply(dev_mode=True, dev_holds=holds)['dev_holds'] == holds
        assert apply(dev_mode=False, dev_holds=holds)['dev_holds'] == holds
        progress = 'taki-dev · transfer 3 of 9 · waiting for client'
        state = apply(dev_mode=False, tank_permit='arm', transfer_progress=progress)
        assert state['transfer_progress'] == progress and state['tank_permit'] == 'arm'
        clock[0] += 2
        assert link.status()['ipc_status_age_s'] == 2
        clock[0] += 1
        assert link.status()['dev_mode'] is None
        assert link.status()['transfer_progress'] is link.status()['tank_permit'] is None
        assert apply(device=dict(status['device'], stale=True, status_age_s=10))['dev_mode'] is True
        link._poll_failed()
        assert link.status()['dev_mode'] is None
        clock[0] += 1
        assert apply()['dev_mode'] is True
        restarted = dict(status, boot='next-boot', dev_mode=False)
        assert link._apply(restarted, meta=dict(meta, boot='next-boot'))['dev_mode'] is False
        assert link._apply(status, meta=meta, acquired_at=clock[0] - 1) is None
        assert link.status()['dev_mode'] is False


@pytest.mark.parametrize('change', [
    pytest.param(None, id='missing-operator-snapshots'),
    {'operator_snapshots': False},
    {'stop_proof_version': 1},
])
def test_incompatible_page_executor_cannot_renew(tmp_path, monkeypatch, change):
    tick = ExecutorLink._loop
    status, health = status_transport_state()
    status.update(wired_link_managed=True, staff_stop_ready=True)
    health['staff_stop_key_check'] = True
    if change is None:
        del health['operator_snapshots']
    else:
        health.update(change)
    calls = []

    def transport(operation, body=None):
        calls.append(operation)
        return health if operation == 'health' else status

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert 'status' in calls and 'heartbeat' not in calls
        assert not link.status()['executor_control_compatible']
        assert link.status()['executor_staff_stop_ready'] is False
        with pytest.raises(ValueError, match='control lease is unavailable'):
            link.pulse()


def test_console_staff_approval_binds_robot_observation(monkeypatch):
    from anodizing_web import operator_approval

    monkeypatch.setattr(operator_approval, 'time', lambda: 100)
    key = token_bytes(32)
    review = dict(protocol=PROTOCOL, boot='ipc-boot', session='test-session', stop_generation=1,
                  request_id='fixture-review', stop_id='fixture-ticket', ticket_generation=1, confirmed=True,
                  robot_observed_stopped=True)
    review['browser_approval'] = operator_approval.seal(key, review, 'nonce', 'a' * 32, operation='staff_stop')
    operator_approval.verify(key, review, ['nonce'], operation='staff_stop')
    review['dev_reset'] = 'another-review'
    with pytest.raises(ValueError):
        operator_approval.verify(key, review, ['nonce'], operation='staff_stop')
    del review['dev_reset']
    review['robot_observed_stopped'] = False
    with pytest.raises(ValueError):
        operator_approval.verify(key, review, ['nonce'], operation='staff_stop')


def test_stop_lookup_needs_a_new_snapshot_sequence(tmp_path, monkeypatch):
    receipt = dict(boot='a' * 32, generation=1, stop_id='fixture-ticket', received=True, halt_attempted=True, confirmed=False)
    status, health = status_transport_state(generation=1, receipt=receipt)
    health['boot'] = receipt['boot']
    status.update(boot=receipt['boot'], stop_receipt_lookup=True)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        assert link._apply(status, meta=health)['stop_unconfirmed']
        confirmed = staffed(receipt, 'IPC panel')
        lookup = dict(status, stop=confirmed, requested_stop=confirmed)
        del lookup['snapshot_seq']
        with pytest.raises(ValueError):
            link._apply(lookup, stop_lookup=receipt['stop_id'])
        assert link.status()['stop_unconfirmed']
        assert link._apply(dict(lookup, snapshot_seq=1), stop_lookup=receipt['stop_id'])['stop_unconfirmed']
        assert not link._apply(dict(lookup, snapshot_seq=2), stop_lookup=receipt['stop_id'])['stop_unconfirmed']


@pytest.mark.parametrize('confirmed', [True, False])
def test_v1_stop_remains_unconfirmed_after_console_restart(tmp_path, monkeypatch, confirmed):
    tick = ExecutorLink._loop
    receipt = dict(boot='a' * 32, generation=1, stop_id='original-stop',
                   received=True, halt_attempted=True, confirmed=confirmed, stop_proof='staffed')
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], stop_receipt_lookup=True, stop_proof_version=1)
    health.update(boot=receipt['boot'], stop_proof_version=1, operator_snapshots=False)

    def transport(operation, body=None):
        if operation == 'health':
            return health
        assert operation == 'status'
        return dict(status, requested_stop=receipt) if body else status

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert link.status()['stop_unconfirmed']
        assert not link.status()['executor_stop']['confirmed']
        assert not link.status()['executor_control_compatible']
    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        assert link.status()['stop_unconfirmed']
        assert ('original-stop', receipt['boot'], None, None) in link.unresolved


@pytest.mark.parametrize('confirmed', [True, False])
def test_v1_stop_without_lifecycle_survives_lost_lookup_and_upgrade(tmp_path, monkeypatch, confirmed):
    tick = ExecutorLink._loop
    receipt = dict(boot='a' * 32, generation=1, stop_id='original-stop',
                   received=True, halt_attempted=True, confirmed=confirmed, stop_proof='staffed')
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], stop_receipt_lookup=True, stop_proof_version=1)
    health.update(boot=receipt['boot'], stop_proof_version=1, operator_snapshots=False)

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            assert health['stop_proof_version'] == STOP_PROOF_VERSION
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        if body and status['stop_proof_version'] == 1:
            assert body == {'stop_id': receipt['stop_id']}
            raise OSError('Lost Stop lookup')
        return status

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert not link.status()['executor_reachable']
        assert not link.status().get('executor_control_compatible')
        assert link.status()['stop_unconfirmed']

    health.update(boot='b' * 32, stop_proof_version=STOP_PROOF_VERSION, operator_snapshots=True)
    status.update(boot=health['boot'], stop=None, stop_generation=0, stop_proof_version=STOP_PROOF_VERSION)
    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert link.status()['executor_reachable']
        assert link.status()['stop_unconfirmed']
        assert link.unresolved == {('original-stop', receipt['boot'], 1, 'unknown')}
        assert link.status()['motion_block']


@pytest.mark.parametrize('retry', [None, 'lost', 'missing'])
def test_v1_panel_stop_needs_original_lifecycle_proof_after_upgrade(tmp_path, monkeypatch, retry):
    tick = ExecutorLink._loop
    receipt = dict(boot='a' * 32, generation=1, stop_id='original-stop', stop_lifecycle_version=1,
                   received=True, halt_attempted=True, confirmed=True, stop_proof='staffed', operator='IPC panel')
    identity = [receipt['stop_id'], receipt['boot'], receipt['generation'], None]
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], stop_receipt_lookup=True, stop_proof_version=1,
                  stop_lifecycle=dict(ipc_boot='first-boot', unconfirmed=False, pending=[]))
    health.update(boot=receipt['boot'], stop_lifecycle_version=1, stop_proof_version=1, operator_snapshots=False)
    proven = [identity]
    lookups = count()

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            assert health['stop_proof_version'] == STOP_PROOF_VERSION
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        if body:
            assert body == {'stop_id': receipt['stop_id']}
            reply = dict(status, stop_lifecycle=dict(status['stop_lifecycle'], proven=proven))
            if status['stop_proof_version'] == 1:
                if retry and next(lookups) < (2 if retry == 'lost' else 1):  # A lost read is repeated once.
                    if retry == 'lost':
                        raise OSError('Lost Stop lookup')
                    return status
                record = dict(stop_id=receipt['stop_id'], boot=receipt['boot'], generation=1,
                              ipc_boot='first-boot', source=None, state='confirmed')
                reply.update(requested_stop=receipt, stop_record=record)
            return reply
        return status

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert link.status()['stop_unconfirmed']
        if retry:
            assert link.status()['executor_reachable'] is (retry != 'lost')
            assert link.unresolved
            link.closing.clear()
            tick(link)
            assert link.status()['stop_unconfirmed']
        assert link.status()['executor_reachable']
        assert not link.status()['executor_stop']['confirmed']
        assert not link.status()['executor_control_compatible']

    health.update(boot='b' * 32, stop_proof_version=STOP_PROOF_VERSION, operator_snapshots=True)
    status.update(boot=health['boot'], stop=None, stop_generation=0, stop_proof_version=STOP_PROOF_VERSION,
                  stop_lifecycle=dict(ipc_boot='next-boot', unconfirmed=False, pending=[]))
    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        assert link.status()['stop_unconfirmed']
        assert link.unresolved == {tuple(identity)}
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        proven = []
        tick(link)
        assert link.status()['stop_unconfirmed']
        proven = [identity]
        link.closing.clear()
        tick(link)
        assert not link.status()['stop_unconfirmed']


def test_uncertain_robot_blocks_staffed_and_empty_stop_proof():
    from anodizing_web.executor_link import clear_stop_status
    from anodizing_web.ipc_client import stop_corroborated

    receipt = staffed(dict(boot='ipc-boot', generation=1, stop_id='current-stop', received=True), 'IPC panel')
    state, _ = status_transport_state(generation=1, receipt=receipt)
    assert stop_corroborated(state, receipt)
    state['robot_stop_uncertain'] = True
    assert not stop_corroborated(state, receipt)
    assert not clear_stop_status(dict(state, stop=None))


def test_restarted_v1_ticket_retires_only_under_original_identity(tmp_path, monkeypatch):
    tick = ExecutorLink._loop
    original = ['original-stop', 'a' * 32, 7, None]
    restored = dict(stop_id=original[0], boot='b' * 32, generation=1, received=True,
                    halt_attempted=True, confirmed=False, stop_lifecycle_version=1)
    status, health = status_transport_state(generation=1, receipt=restored)
    health.update(boot=restored['boot'], stop_lifecycle_version=1, stop_proof_version=1, operator_snapshots=False)
    status.update(boot=restored['boot'], stop_proof_version=1, recovery_required=True,
                  operator_check=dict(reason='Review Stop'), stop_receipt_lookup=True,
                  stop_lifecycle=dict(ipc_boot='first-boot', unconfirmed=True, pending=[original]))

    def transport(operation, body=None):
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            assert health['stop_proof_version'] == STOP_PROOF_VERSION
            return dict(boot=health['boot'], lease_valid=True)
        assert operation == 'status'
        if not body:
            return status
        assert body == dict(stop_id=original[0])
        identity = dict(stop_id=original[0], boot=original[1], source=None)
        if health['stop_proof_version'] == 1:
            return dict(status, requested_stop=restored, stop_receipt_identity=identity)
        return dict(status, retired_stop=identity, stop_lifecycle=dict(status['stop_lifecycle'], proven=[original]))

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert link.status()['stop_unconfirmed']
        restored.update(confirmed=True, stop_proof='feedback')
        status['stop_lifecycle'].update(unconfirmed=False, pending=[])
        link.closing.clear()
        tick(link)
        assert link.status()['stop_unconfirmed']
        assert link.unresolved == {tuple(original)}

    health.update(boot='c' * 32, stop_proof_version=STOP_PROOF_VERSION, operator_snapshots=True)
    status.update(boot=health['boot'], stop=None, stop_generation=0, stop_proof_version=STOP_PROOF_VERSION,
                  operator_check=None, recovery_required=False, position_lost=False,
                  stop_lifecycle=dict(ipc_boot='next-boot', unconfirmed=False, pending=[]))
    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        assert link.status()['stop_unconfirmed']
        monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
        tick(link)
        assert not link.status()['stop_unconfirmed']


@pytest.mark.parametrize('lookup_first', [False, True])
def test_obstacle_follows_poll_time_and_stop_follows_snapshot_sequence(tmp_path, monkeypatch, lookup_first):
    clock = [100.]
    monkeypatch.setattr('anodizing_web.executor_link.feedback_clock', lambda: clock[0])
    status, health = status_transport_state()
    binding = dict(session=status['session'], boot=status['boot'], protocol=PROTOCOL)
    receipt = dict(boot=status['boot'], generation=1, stop_id='current-stop', received=True, confirmed=False)
    clear = dict(status['device'], status=dict(obstacle_stop=False))
    obstacle = dict(status['device'], status=dict(obstacle_stop=True), trip=dict(elapsed_s=1),
                    settings=dict(mode='wired'))
    # The lookup starts first but captures the Stop after the poll captures control.
    lookup = dict(status, snapshot_seq=3, stop_generation=1, stop=receipt, requested_stop=receipt,
                  device=clear, controller_lease_remaining_s=1, lease_remaining_s=1)
    poll = dict(status, snapshot_seq=2, armed=True, device=obstacle, ack_attribution_lost=True,
                active_job_id='earlier-job', job=dict(job_id='earlier-job'))
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        link._apply(status, binding, health)
        clock[0] = 101.
        replies = [(lookup, 100.25, receipt['stop_id']), (poll, 100.75, None)]
        if not lookup_first:
            replies.reverse()
        for reply, started, ident in replies:
            link._apply(reply, binding, health, acquired_at=started, stop_lookup=ident)
        state = link.status()
        assert state['status']['obstacle_stop'] is True
        assert state['ack_attribution_lost'] is True
        assert state['status_age_s'] == .25 and state['trip']['elapsed_s'] == 1.25
        assert state['stop_unconfirmed'] and state['executor_stop'] == receipt
        assert state['executor_job'] is None and not state['armed']
        assert state['lease_remaining_s'] == .25
        assert link.pulse() == binding
        clock[0] += .25
        with pytest.raises(ValueError, match='lease'):
            link.pulse()
        link._poll_failed()
        clock[0] += .25
        assert link._apply(dict(poll, device=clear), acquired_at=clock[0]) is None
        assert link.status()['status']['obstacle_stop'] is True
        assert not link.status()['executor_reachable']


def test_one_lost_read_is_repeated_but_a_command_is_not(tmp_path, monkeypatch):
    calls, losses = [], [1]

    def transport(operation, body=None):
        calls.append(operation)
        if len(calls) <= losses[0]:
            raise OSError('Lost packet')
        return {}

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        link._call_ipc(link.client, 'status')
        assert calls == ['status', 'status'] and link.poll_failed_at == float('-inf')
        for operation, sent in (('status', 2), ('hold', 1)):
            calls.clear(); losses[0] = 9; link.poll_failed_at = float('-inf')
            with pytest.raises(OSError):
                link._call_ipc(link.client, operation, {})
            assert len(calls) == sent and link.poll_failed_at > 0


def test_poll_with_old_control_after_loss_can_show_obstacle_but_cannot_renew_lease(tmp_path, monkeypatch):
    clock = [100.]
    monkeypatch.setattr('anodizing_web.executor_link.feedback_clock', lambda: clock[0])
    status, health = status_transport_state()
    binding = dict(session=status['session'], boot=status['boot'], protocol=PROTOCOL)
    clear = dict(status['device'], status=dict(obstacle_stop=False))
    obstacle = dict(status['device'], status=dict(obstacle_stop=True))
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        link._apply(dict(status, snapshot_seq=2, device=clear), binding, health)
        link._poll_failed()
        clock[0] += .25
        reply = dict(status, armed=True, device=obstacle)
        assert link._apply(reply, binding, health, acquired_at=clock[0]) is None
        state = link.status()
        assert state['status']['obstacle_stop'] is True
        assert not state['executor_reachable'] and not state['armed']
        assert state['lease_remaining_s'] is None
        with pytest.raises(ValueError):
            link.pulse()


@pytest.mark.parametrize('operator', ['IPC automatic', 'IPC panel'])
def test_robot_evidence_after_unblock(operator):
    from anodizing_web.ipc_client import stop_corroborated
    ticket = dict(stop_id='fixture', boot='ipc-boot', generation=1, received=True, halt_attempted=True)
    proof = staffed(ticket, operator)
    state, _ = status_transport_state(generation=1, receipt=proof)
    assert stop_corroborated(state, proof)
    robot = proof['devices']['robot']
    robot.update(required=True, confirmed=True, evidence=proof['devices']['agv']['evidence'])
    assert stop_corroborated(state, proof) is (operator == 'IPC panel')
    robot['evidence'] = dict(robot['evidence'], stop_id='old')
    assert not stop_corroborated(state, proof)
    robot.update(halt_attempted=True, evidence=dict(stop_binding(ticket), halt_monotonic=1, observed_monotonic=2))
    assert stop_corroborated(state, proof)
    robot['evidence']['generation'] = 2
    assert not stop_corroborated(state, proof)

@pytest.mark.parametrize('case', ['success', 'recovered', 'mismatch', 'fault', 'failed', 'aborted'])
def test_station_result_reconciliation(tmp_path, monkeypatch, case):
    holds, calls = [], []
    job = dict(job_id='visit', state='done', outcome='succeeded',
               result=dict(outcome='succeeded', hold=dict(station=2, stopped=True)),
               checkpoint=dict(confirmed=[dict(effect='station', value=2,
                                               evidence=dict(station=2, stopped=True))]))
    observed = job
    if case in ('failed', 'aborted'):
        observed = dict(job, outcome=case, error='Check the AGV station.')
    elif case == 'mismatch':
        observed = dict(job, error='Changed')

    def transport(operation, body):
        if operation == 'hold':
            holds.append(body)
            return {}
        assert operation == 'status'
        return dict(identity, stop_generation=1, job=observed,
                    evidence_faults={'visit': 'Invalid'} if case == 'fault' else {})

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        identity = dict(boot='test', session=link.session)
        intent = dict(identity, id='visit', station=2, stop_generation=1, result=None)
        link._begin_manual(intent)
        if case in ('recovered', 'mismatch', 'fault'):
            link._record_manual(intent, job)
        monkeypatch.setattr(link, 'pulse', lambda: identity)
        monkeypatch.setattr(link, '_apply', lambda *args, **kwargs: None)
        monkeypatch.setattr(link, 'status', lambda: dict(armed=True, stop_generation=1, motion_block=None,
                                                        executor_health=dict(simulated=True, motion_enabled=True)))
        link._refresh_manual({})
        next_call = dict(value=3, stop_generation=1, executor_boot='test', executor_session=link.session)
        if case in ('success', 'recovered'):
            assert link.manual is None and not holds
            history = link._load(link.manual_history_directory / 'visit.json')
            assert history['result'] == job and history['automatic'] is True
            assert link._load(link.manual_path) is None

            def submit(operation, body):
                assert operation == 'submit'
                calls.append(body['params']['station'])
                return dict(job_id=body['job_id'], state='running', outcome=None)

            monkeypatch.setattr(link, 'request', submit)
            link._manual_visit(next_call)
            assert calls == [3]
        else:
            assert link.manual['doubt'] and link.manual_history is None
            assert len(holds) == 1 and holds[0]['manual'] and holds[0]['job_id'] == 'visit'
            if case in ('fault', 'mismatch'):
                assert 'differs' in holds[0]['reason']
            with pytest.raises(ValueError, match='retained station visit'):
                link._manual_visit(next_call)


def test_remote_sample_and_recovery_fields(tmp_path, monkeypatch):
    from anodizing_web import executor_link

    clock = [100.]
    monkeypatch.setattr(executor_link, 'feedback_clock', lambda: clock[0])
    status, meta = status_transport_state()
    status.update(hand_remote=dict(ready=True, reason=None), display_pattern='ready',
                  panel=dict(action='confirm_home', approval='omit'), homing=dict(step='search'),
                  stop_latched=False)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        state = link._apply(status, meta=meta)
        assert state['hand_remote'] == status['hand_remote']
        assert state['panel'] == dict(action='confirm_home')
        assert state['homing'] == status['homing']
        assert state['display_pattern'] == 'ready'
        assert state['stop_latched'] is False
        clock[0] += 3
        assert not link.status()['hand_remote']
        assert not link._apply(dict(status, snapshot_seq=2), meta=dict(meta, stop_proof_version=1))['hand_remote']


def test_remote_does_not_survive_mixed_snapshots_or_replay(tmp_path, monkeypatch):
    status, meta = status_transport_state()
    status.update(snapshot_seq=2, hand_remote=dict(ready=True, reason=None))
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        assert link._apply(status, meta=meta)['hand_remote']['ready']
        late = dict(status, snapshot_seq=1, device=dict(status['device'], connection_id=3))
        assert not link._apply(late, meta=meta)['hand_remote']
        assert not link._apply(dict(status, snapshot_seq=3, hand_remote=None), meta=meta)['hand_remote']
        assert not link._apply(status, meta=meta)['hand_remote']


@pytest.mark.parametrize('doubt', [None, 'Check the AGV station.'])
@pytest.mark.parametrize('error', ['power cycle', 'Stop'])
def test_a_visit_that_the_ipc_closed_at_its_start_does_not_come_back(tmp_path, monkeypatch, doubt, error):
    holds = []

    def transport(operation, body):
        if operation == 'hold':
            holds.append(body['job_id'])
            return {}
        return dict(identity, boot='after', stop_generation=1, evidence_faults={},
                    job=dict(job_id='visit', state='stopped', outcome='stopped', error=error, result={}, checkpoint=None))

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        identity = dict(boot='before', session=link.session)
        link._begin_manual(dict(identity, id='visit', station=2, stop_generation=1, result=None))
        if doubt:
            link.manual = dict(link.manual, doubt=doubt)
        monkeypatch.setattr(link, 'pulse', lambda: identity)
        monkeypatch.setattr(link, '_apply', lambda *args, **kwargs: None)
        link._refresh_manual({})
        if error == 'power cycle':
            assert link.manual is None and not holds and link._load(link.manual_path) is None
            assert link._load(link.manual_history_directory / 'visit.json')['result']['error'] == error
        else:
            assert link.manual['doubt'] and holds == ['visit']


@pytest.mark.parametrize('manual', [False, True])
def test_dev_review_survives_poll(tmp_path, monkeypatch, manual):
    calls = []
    ident = 'visit' if manual else None
    check = dict(job_id=ident, run_id=None, reason='Review work.', manual=True)

    def transport(operation, body):
        calls.append(operation)
        assert operation == 'dev-pose-bypass'
        return dict(approved=True, reviewed=check)

    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        if manual:
            link._begin_manual(dict(id=ident, result=None, doubt=check['reason']))
        else:
            link.flag_storage_failure(check['reason'])
        assert link.dev_review(dict(reset='review', nonce='test'))['approved']
        state = dict(operator_check=None, stop_generation=0)
        link._sync_storage_check(state, {'boot': 'test'})
        link._refresh_manual(state)
        assert calls == ['dev-pose-bypass']
        assert link.manual is None and not link.storage_check
        if manual:
            assert link.manual_history['acknowledged']


@pytest.mark.parametrize('dev', [True, False])
@pytest.mark.parametrize('fault', ['journal', 'stop', None])
def test_local_answer(tmp_path, monkeypatch, dev, fault):
    calls = []
    identity = dict(boot='test', session='session', protocol=PROTOCOL)
    check = dict(job_id=None, location='station 2', run_id=None, reason='Check.')
    state = dict(identity, stop_generation=1, operator_check=check, dev_mode=dev,
                 panel_request=dict(id='local', job_id=None, action='confirm_hold'))
    def transport(operation, body):
        if operation == 'status':
            return state
        calls.append((operation, body))
        return dict(state, approved=True, reviewed=check, lease_valid=True, armed=False,
                    recovery_required=False, operator_check=None)
    with closing(idle_link(tmp_path, monkeypatch, transport)) as link:
        monkeypatch.setattr(link, 'pulse', lambda: identity)
        monkeypatch.setattr(link, '_apply', lambda *a, **k: state)
        if fault == 'journal':
            link.journal_fault = 'Journal failed.'
        if fault == 'stop':
            link.stop_latch['pending'] = {'id':'stop'}
        if fault:
            with pytest.raises(ValueError):
                link._panel_answer(state)
            assert not calls
        else:
            link._panel_answer(state)
            assert calls == [('operator_check', dict(identity, panel_id='local', stop_generation=1))]


def test_restart_matches_loop_without_replaying_arm(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from anodizing_web.executor_link import ROBOT_OWNER
    params = dict(project='A', place_project='B', transfers=2)
    job = dict(job_id='fixture-loop', client_name=ROBOT_OWNER, state='interrupted', outcome='unknown',
               checkpoint=dict(loop=dict(step='place', transfers=2)), result={}, error=None)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        link.robot_client = SimpleNamespace(request=None)
        link.robot_lease = dict(lease_id='fixture')
        monkeypatch.setattr(link, 'request', lambda *args, **kw: job)
        monkeypatch.setattr(link, '_apply', lambda *args, **kw: dict(
            armed=True, armed_for=ROBOT_OWNER, stop_generation=1, module_attestation=True))
        link._start_loop(dict(stop_generation=1), dict(job_id='fixture-loop', params=params,
                         tanks_clear_equipment_off=True), link.robot_lease)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        link._refresh_loop(dict(job=dict(job, client_name='other'), latest_job_id='fixture-loop'))
        assert link.loop_run is None
        link._refresh_loop(dict(job=job, latest_job_id='fixture-loop'))
        assert link.loop_run == dict(job_id='fixture-loop', params=params, job=job)
        assert link.robot_lease is None


@pytest.mark.parametrize('listed', [True, False])
def test_a_pending_stop_closes_after_the_ipc_reviewed_it(tmp_path, monkeypatch, listed):
    tick = ExecutorLink._loop
    receipt = dict(boot='a' * 32, generation=1, stop_id='reviewed-stop', received=True, halt_attempted=True, confirmed=False)
    status, health = status_transport_state(generation=1, receipt=receipt)
    status.update(boot=receipt['boot'], stop_receipt_lookup=True)
    health['boot'] = status['boot']
    reply = {'requested_stop': receipt}

    def transport(operation, body=None):
        if operation == 'status':
            return dict(status, **(reply if body else {}))
        if operation == 'stop':
            return dict(receipt)
        return health if operation == 'health' else dict(boot=health['boot'], lease_valid=True)

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
    try:
        tick(link)
        link.stop(dict(stop_id=receipt['stop_id']))
        assert link._pending_stop()
        health.update(boot='b' * 32, stop_lifecycle_version=1)
        view = dict(ipc_boot='next-boot', unconfirmed=False, pending=[])
        status.update(boot=health['boot'], stop=None, stop_generation=0, stop_lifecycle=view)
        rows = [[receipt['stop_id'], receipt['boot'], 1, None]] if listed else []
        reply = {'stop_lifecycle': dict(view, reviewed=rows, proven=[], known=True)}
        for _ in range(3):
            link.closing.clear()
            tick(link)
        assert bool(link._pending_stop()) is not listed
        assert (link.stop_intent['report'].get('record_state') == 'reviewed') is listed
    finally:
        link.close()


def test_review_after_an_ipc_restart_closes_the_console_stop(tmp_path, monkeypatch):
    """12-23: the console refused the review because of its Stop copy, and the copy waited for the review."""
    tick = ExecutorLink._loop
    old, new, host = 'a' * 32, 'b' * 32, '33333333-3333-4333-8333-333333333333'
    receipt = dict(boot=old, generation=10, stop_id='c' * 32, received=True, halt_attempted=True, confirmed=False,
                   stop_lifecycle_version=1)
    status, health = status_transport_state(generation=10, receipt=receipt)
    row = [receipt['stop_id'], old, 10, None]
    status.update(boot=old, stop_receipt_lookup=True, stop_lifecycle=dict(ipc_boot=host, unconfirmed=True, pending=[row]))
    health.update(boot=old, stop_lifecycle_version=1)
    record = dict(stop_id=receipt['stop_id'], boot=old, source=None, ipc_boot=host, generation=10, state='confirmed')
    restarted, reviews = [], []

    def transport(operation, body=None):
        if operation == 'dev-pose-bypass':
            reviews.append(body)
            status.update(recovery_required=False, operator_check=None)
            return dict(approved=True, reviewed=dict(job_id='visit', reason='Check.', run_id=None, manual=True))
        if operation == 'stop':
            return dict(receipt)
        if operation == 'health':
            return health
        if operation == 'heartbeat':
            return dict(boot=health['boot'], lease_valid=True)
        if not restarted or not body:
            return dict(status, **({'requested_stop': receipt} if body else {}))
        proven = [] if status['recovery_required'] else [row]
        extra = {} if status['recovery_required'] else dict(stop_record=record)
        return dict(status, stop_lifecycle=dict(status['stop_lifecycle'], known=True, reviewed=[], proven=proven), **extra)

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())

    def poll():
        for _ in range(3):
            link.closing.clear()
            tick(link)
        return link.status()['stop_unconfirmed']

    try:
        poll()
        link.stop(dict(stop_id=receipt['stop_id']))
        restarted.append(True)
        health['boot'] = new
        evidence = dict(stop_id=receipt['stop_id'], generation=11, boot=new, halt_monotonic=1.)
        proof = dict(required=True, halt_attempted=True, halt_failed=False, confirmed=True)
        stop = dict(receipt, boot=new, generation=11, confirmed=True, stop_proof='feedback', automatic=False, vehicle_id=1,
                    halt_monotonic=1., observed_monotonic=2., confirmed_at='2026-12-23T08:12:30.325+00:00',
                    devices=dict(agv=dict(proof, evidence=dict(evidence, observed_monotonic=2.)),
                                 robot=dict(proof, evidence=dict(evidence, observed_monotonic=2., link_id='link'))))
        status.update(boot=new, stop=stop, stop_generation=11, recovery_required=True, wired_link_managed=True,
                      operator_check=dict(job_id='visit', reason='Check.', run_id=None, manual=True),
                      stop_lifecycle=dict(ipc_boot=host, unconfirmed=False, pending=[]))
        assert poll() and link._pending_stop()
        assert {tuple(r) for r in link.unresolved} == {tuple(row)}  # The same entry as in the saved list of 12-23.
        assert link.dev_review(dict(reset='review', nonce='test'))['approved'] and len(reviews) == 1
        assert poll() is False and not link._pending_stop()
    finally:
        link.close()


@pytest.mark.parametrize('seconds', [14400, 0])
def test_four_hour_list_status(tmp_path, monkeypatch, seconds):
    from anodizing_web.ipc_client import _validate_reply
    status, meta = status_transport_state()
    status.update(owner='taki-dev', armed=True, armed_for='taki-dev', quality_alarm=None, recovery_ids=[],
                  module_lease_id='lease-review', module_attestation_expired=False,
                  transfer_progress='taki-dev · transfer 3 of 9 · running', active_job_id='transfer-3',
                  arm_confirmation_remaining_s=seconds,
                  module_attestation=dict(owner='taki-dev', expires_at=15000, remaining_s=seconds))
    status['device'].update(armed=True, settings=dict(mode='wired'), log=[], results={}, connection_id=1)
    with pytest.raises(ValueError, match='confirmation'):
        _validate_reply('status', dict(status, transfer_progress=None))
    if not seconds:
        with pytest.raises(ValueError, match='confirmation'):
            _validate_reply('status', dict(status, active_job_id=None))
    _validate_reply('status', status)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        link.job_gateway = True
        state = link._apply(status, meta=meta)
        assert state['armed'] and not state['module_attestation_expired']
        assert state['transfer_progress'] == status['transfer_progress']


def test_arm_fault_survives_stop_validation():
    from anodizing_web.ipc_client import _validate_stop
    for code in ('ur_protective_stop', 'ur_emergency_stop', 'ur_feedback_lost', 'unknown'):
        trigger = dict(code=code, client='ur10e-rtde', station=2, utc='2026-01-02T03:04:05.000+00:00')
        stop = dict(received=True, halt_attempted=True, confirmed=False, boot='boot', generation=1,
                    stop_id='stop', trigger=trigger)
        _validate_stop(stop)
        assert stop.get('trigger') == (None if code == 'unknown' else trigger)

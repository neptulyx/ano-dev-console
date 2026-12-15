"""Stop recovery with a fake IPC transport."""
from contextlib import closing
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
    'malformed-matching-boot',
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
                      recovery_required=False, position_lost=False)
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


@pytest.mark.parametrize('mismatch', ['id', 'boot', 'generation', 'source', 'missing', 'none'])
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
            return dict(status, stop_lifecycle=dict(status['stop_lifecycle'],
                                                    proven=[] if mismatch == 'missing' else [proof]))
        return status

    link = idle_link(tmp_path, monkeypatch, transport)
    monkeypatch.setattr(link.line_link, 'sample', lambda *_: link.closing.set())
    try:
        tick(link)
        assert link.status()['executor_reachable']
        assert link.status()['stop_unconfirmed'] is (mismatch != 'none')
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


@pytest.mark.parametrize('proof', ['group', 'wrong-id', 'wrong-boot', 'missing', 'lost-position', 'recovery'])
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


def test_dev_pose_bypass_follows_current_ipc_sample_only(tmp_path, monkeypatch):
    from anodizing_web import executor_link

    clock = [100.]
    monkeypatch.setattr(executor_link, 'feedback_clock', lambda: clock[0])
    status, meta = status_transport_state()
    on = dict(enabled=True, revision=1, reason='development')
    off = dict(enabled=False, revision=0, reason='startup')
    sequence = count(1)
    with closing(idle_link(tmp_path, monkeypatch, None)) as link:
        def apply(**changes):
            return link._apply(dict(status, snapshot_seq=next(sequence), **changes), meta=meta)

        assert link.status().get('dev_pose_bypass') is None
        assert apply()['dev_pose_bypass'] is None
        status['dev_pose_bypass'] = dict(on, private='omit')
        assert apply()['dev_pose_bypass'] == on
        clock[0] += 2
        assert link.status()['dev_pose_bypass_age_s'] == 2
        clock[0] += 1
        assert link.status()['dev_pose_bypass'] is None
        for invalid in (None, dict(on, enabled='false'), dict(on, enabled=1),
                        dict(on, revision=True), dict(on, revision=-1), dict(on, reason={})):
            assert apply(dev_pose_bypass=invalid)['dev_pose_bypass'] is None
        assert apply(device=dict(status['device'], stale=True, status_age_s=10))['dev_pose_bypass'] == on
        link._poll_failed()
        assert link.status()['dev_pose_bypass'] is None
        clock[0] += 1
        assert apply()['dev_pose_bypass'] == on
        restarted = dict(status, boot='next-boot', dev_pose_bypass=off)
        assert link._apply(restarted, meta=dict(meta, boot='next-boot'))['dev_pose_bypass'] == off
        assert link._apply(status, meta=meta, acquired_at=clock[0] - 1) is None
        assert link.status()['dev_pose_bypass'] == off

"""Guard the Katana wording against changes in deployed refusal sources."""
import ast
from pathlib import Path

import pytest

from anodizing_web import agv, agv_feedback


SOURCE = Path(__file__).resolve().parents[1] / 'anodizing_web'
# Include the service, adapter and IPC failures the two pages can encounter.
SCOPES = {
    'agv_ble': None, 'executor_link': None, 'ipc_protocol': None,
    'operator_actions': None, 'operator_approval': {'verify'},
    'executor_link_status': {'_motion_reason'},
    'server': {'_bluetooth_write_block', 'bluetooth_status', '_executor_status',
               '_executor_action', 'read_body', 'do_POST'},
}
RAISES = {'ValueError', 'PermissionError', 'OSError', 'FileNotFoundError',
          'AdmissionRefused', 'JobEvidenceError', 'ReceiveError'}


def examples(node, constants):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.Name) and node.id in constants:
        yield from examples(constants[node.id], {})
    elif isinstance(node, ast.JoinedStr) and not any(
            isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Name) and part.value.id == 'exc'
            for part in node.values):
        if any(isinstance(part, ast.FormattedValue) and
               ast.unparse(part.value) in ('self.owner.storage_error', 'PORT_RETRY') for part in node.values):
            return  # These replies wrap dynamic storage details or the existing port guidance.
        yield ''.join(
            part.value if isinstance(part, ast.Constant) else
            '07' if part.format_spec else '7' for part in node.values
        )
    elif isinstance(node, (ast.IfExp, ast.BoolOp)):
        for value in ([node.body, node.orelse] if isinstance(node, ast.IfExp) else node.values):
            yield from examples(value, constants)


def source_reasons():
    for name, scope in SCOPES.items():
        tree = ast.parse((SOURCE / f'{name.removesuffix('_status')}.py').read_text())
        constants = {node.targets[0].id: node.value for node in tree.body
                     if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}
        roots = tree.body if scope is None else [
            node for node in ast.walk(tree) if isinstance(node, (ast.ClassDef, ast.FunctionDef))
            and node.name in scope
        ]
        reasons = set()
        for root in roots:
            for node in ast.walk(root):
                if (isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call)
                        and isinstance(node.exc.func, ast.Name) and node.exc.func.id in RAISES
                        and node.exc.args):
                    reasons.update(examples(node.exc.args[-1 if node.exc.func.id == 'AdmissionRefused' else 0], constants))
                if isinstance(node, ast.Return) and (name.endswith('_status') or name == 'travel_pose'):
                    reasons.update(reason for reason in examples(node.value, constants) if reason)
                if isinstance(node, ast.Call):
                    if isinstance(node.func, ast.Attribute) and node.func.attr in {'_hold', '_manual_hold'}:
                        index = int(node.func.attr == '_manual_hold')
                        if len(node.args) > index:
                            reasons.update(examples(node.args[index], constants))
                    for keyword in node.keywords:
                        if keyword.arg in {'error', 'motion_block', 'programme_motion_block', 'doubt'}:
                            reasons.update(examples(keyword.value, constants))
                    if (name == 'server' and isinstance(node.func, ast.Attribute)
                            and node.func.attr == '_reply_action_error' and len(node.args) == 3):
                        reasons.update(examples(node.args[2], constants))
                if isinstance(node, ast.Assign) and name in {'server', 'agv_ble'}:
                    if any(ast.unparse(target) in {'blocker', 'self.route_error'} for target in node.targets):
                        reasons.update(examples(node.value, constants))
                if isinstance(node, ast.Dict):
                    for key, value in zip(node.keys, node.values):
                        if isinstance(key, ast.Constant) and key.value in (
                                'error', 'motion_block', 'programme_motion_block', 'doubt'):
                            reasons.update(examples(value, constants))
        yield name, reasons


def test_every_known_refusal_has_operator_text():
    missing = {name: sorted(reason for reason in reasons if agv_feedback.describe(reason)['code'] == reason)
               for name, reasons in source_reasons()}
    assert not any(missing.values()), '\n'.join(f'{name}: {reason}' for name, reasons in missing.items()
                                               for reason in reasons)


def test_unknown_code_is_visible_with_technician_guidance():
    for error in ('future_ipc_code', 'bluetooth_calibration'):
        assert agv_feedback.describe(error) == {
            'code': error, 'message': f'Unknown cause: {error}.',
            'hint': 'Select Machine details & log. Check the last report.',
        }


def test_managed_wire_loss_points_to_fresh_feedback_and_operator_check():
    state = {'executor_health': {'wired_link_managed': True}}
    feedback = agv_feedback.describe(agv.LINK_LOST, state)
    assert feedback['code'] == 'wired_feedback_lost'
    assert 'IPC has no current report from the AGV cable' in feedback['message']
    assert 'Operator check' in feedback['hint']


@pytest.mark.parametrize(('error', 'code', 'message'), [
    ('The module owner or lease changed. Review the AGV page.', 'wired_action_changed',
     'The module owner or lease changed. Review the AGV page.'),
    ('Check the loop lease and idle state.', 'loop_review', 'Check the loop lease and idle state.'),
    ('The controller lease or staffed Stop approval expired.', 'lease_unavailable',
     'The controller lease or staffed Stop approval expired.'),
    ('The hold or lease changed. Check status.', 'stop_changed', 'The hold or lease changed. Check status.'),
    ('The executor control lease is unavailable.', 'lease_unavailable',
     'The IPC cannot give you a lease.'),
    ('The module owner or lease changed. Confirm and Arm again.', 'owner_changed',
     'The module owner or lease changed. Confirm and Arm again.'),
    ('Stop or lease expiry cancelled the reviewed Arm generation.', 'stop_changed',
     'Stop, Pause, Disarm or lease expiry cancelled the previous review.'),
])
def test_arm_refusal_uses_lease(error, code, message):
    feedback = agv_feedback.describe(error)
    assert feedback['code'] == code
    assert feedback['message'] == message
    assert feedback['hint']


@pytest.mark.parametrize(('error', 'code', 'values'), [
    ('AGV battery reading is 17. Verify at least 20% before travel.', 'battery_floor', ['17%', '20%']),
    ('Clear AGV fault 61 before manual travel.', 'agv_fault', ['61']),
    ('The IPC could not confirm that Pause cleared. Check the AGV at the e-stop.',
     'delivery_unconfirmed', ['Pause cleared', 'e-stop']),
    ('The AGV moved or left the station marker during Resume. Check the AGV at the e-stop.',
     'hold_unverified', ['station marker', 'e-stop']),
    ('Choose a station in the learned range (1 to 2) with station-call mode enabled. '
     'The request was for station 4, mode 2.', 'station_range', ['station 4', '1 learned leg', '1 to 2']),
])
def test_executor_refusal_keeps_values(error, code, values):
    feedback = agv_feedback.describe(error, {'status': {'max_stations': 1}})
    assert feedback['code'] == code
    assert all(value in feedback['message'] for value in values)
    assert feedback['hint']


@pytest.mark.parametrize(('connected', 'age', 'stale'), [(True, 0.2, False), (True, 4, True), (False, 0.2, True)])
def test_both_pages_can_use_the_same_wired_reading(connected, age, stale):
    report = dict(value=1, current_station=2, observed_at='2026-11-26T14:45:06Z')
    state = dict(executor_link=True, connected=connected, stale=False, status_age_s=age,
                 status_time=report['observed_at'] if connected else None)
    assert agv_feedback.station_snapshot(report, state) == dict(report, stale=stale)
    assert agv_feedback.station_snapshot(None, state) is None


@pytest.mark.parametrize(('reason', 'code', 'text'), [
    ('The AGV page has control. Wait for it to release control.', 'owner_changed', 'AGV page'),
    ('The IPC has no current tank clearance and equipment-off report. Check the tank and equipment signals.',
     'track_interlocks', 'tank'),
    ('The operator took back control. Check the job result before you request control again.',
     'wired_action_blocked', 'job result'),
    ('The travel period has ended. Check the travel period on the IPC.', 'travel_window_closed', 'travel period'),
    ('Check the IPC screen. Complete the station 1 steps before you request control.', 'position_lost', 'station 1'),
])
def test_ipc_instructions_keep_their_meaning_on_the_console(reason, code, text):
    answer = agv_feedback.describe(reason)
    assert answer['code'] == code
    assert text in answer['message'] + answer['hint']
    assert 'Reason reported' not in answer['message']
    assert 'supervisor' not in answer['hint']

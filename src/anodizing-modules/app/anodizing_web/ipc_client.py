"""Katana client for the IPC job and priority Stop endpoints."""
from concurrent.futures import Future
from http.client import HTTPConnection, HTTPSConnection, HTTPException
from ipaddress import IPv4Address
import json
import math
import re
from socket import INADDR_LOOPBACK
from ssl import create_default_context
from threading import Event, Thread

from . import agv
from .battery_history import read_history
from .ipc_protocol import (AdmissionRefused, LIST_ARM_S, LOW_BATTERY_OVERRIDE_S, MODULE_ATTESTATION_S,
                           STOP_PROOF_VERSION, finite, stop_binding,
                           stopped, valid_stop_trigger, validate_measured_rows)
from .job_client import Client as JobClient, calibration_key, READ_OPERATIONS as READS
from .calibration_package import jobs

ID = jobs.ID
LOOPBACK = str(IPv4Address(INADDR_LOOPBACK))

CONTROLS = {'connect', 'disconnect', 'status_read', 'arm', 'disarm', 'submit', 'reply', 'heartbeat',
            'stop', 'hold', 'operator_check', 'claim', 'release', 'raw', 'raw/undo', 'low_battery_override', 'staff_stop',
            'bms-sample', 'wired_speed', 'take_back_control', 'reset_ack', 'clear_stop', 'bluetooth_speed',
            'ur-power'}


def _reply_fields(value, **fields):
    if not isinstance(value, dict) or any(key not in value or type(value[key]) not in types
                                          for key, types in fields.items()):
        raise ValueError('Malformed executor response.')


def _reply_float(raw):
    result = float(raw)
    if not math.isfinite(result):
        raise ValueError('Executor response contains a non-finite number.')
    return result


def _reply_int(raw):
    result = int(raw)
    if abs(result) >= 2**53:
        raise ValueError('Executor response integer is outside the interoperable range.')
    return result


class JobEvidenceError(ValueError):
    pass


class StopEvidenceError(ValueError):
    def __init__(self, status):
        super().__init__('Stop confirmation conflicts with current executor evidence.')
        self.status = status


def stop_proof_compatible(status):
    return type(status.get('stop_proof_version')) is int and status['stop_proof_version'] == STOP_PROOF_VERSION


def stop_corroborated(status, report):
    current = status.get('stop') or {}
    generation = status.get('stop_generation')
    device = status.get('device') or {}
    if not stop_proof_compatible(status) or status.get('robot_stop_uncertain', False) is not False:
        return False
    if not (report.get('confirmed') is True and report.get('received') is True
            and current.get('confirmed') is True and current.get('received') is True
            and isinstance(report.get('boot'), str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', report['boot'])
            and report['boot'] == current.get('boot') == status.get('boot')
            and type(generation) is int and type(report.get('generation')) is int
            and type(current.get('generation')) is int and 0 < report['generation'] <= current['generation'] <= generation
            and isinstance(report.get('stop_id'), str) and bool(report['stop_id'])
            and isinstance(current.get('stop_id'), str) and bool(current['stop_id'])
            and status.get('armed') is False and device.get('armed', False) is False
            and 'active_job_id' in status and status['active_job_id'] is None
            and 'job' in status and (status['job'] or {}).get('state') not in ('waiting', 'accepted', 'running')):
        return False
    reference = report.get('covered_by')
    covered = (isinstance(reference, dict) and type(reference.get('generation')) is int
               and reference == stop_binding(current))
    if report['generation'] == current['generation'] and not covered and (
            'covered_by' in report or report['stop_id'] != current['stop_id']):
        return False
    proof = current.get('stop_proof')
    operator = current.get('operator')
    devices = current.get('devices')
    if not isinstance(devices, dict) or set(devices) != {'agv', 'robot'}:
        return False
    for name, device_proof in devices.items():
        if not isinstance(device_proof, dict):
            return False
        if name == 'robot' and device_proof.get('required') is False:
            continue
        evidence = device_proof.get('evidence')
        if (device_proof.get('required') is not True
                or device_proof.get('confirmed') is not True or not isinstance(evidence, dict)
                or any(type(evidence.get(key)) is not type(value) or evidence[key] != value
                       for key, value in stop_binding(current).items())):
            return False
        if (proof == 'staffed' and evidence.get('operator') == operator
                and (operator in ('Dev console', 'IPC panel') or name == 'agv' and operator == 'IPC automatic')):
            continue
        if (device_proof.get('halt_attempted') is not True
                or not all(finite(evidence.get(key)) for key in ('halt_monotonic', 'observed_monotonic'))
                or not 0 <= evidence['halt_monotonic'] < evidence['observed_monotonic']):
            return False
    if proof == 'staffed':
        return (not covered and device.get('armed') is False and operator in ('Dev console', 'IPC panel', 'IPC automatic')
                and report.get('stop_proof') == 'staffed' and report.get('operator') == operator
                and stop_binding(report) == stop_binding(current))
    if proof == 'feedback':
        observed = current.get('observed_monotonic')
        return (status.get('wired_link_managed') is True and report.get('stop_proof') == 'feedback'
                and current.get('halt_attempted') is True and device.get('armed') is False
                and finite(observed) and finite(current.get('halt_monotonic'))
                and 0 <= current['halt_monotonic'] < observed
                and isinstance(current.get('confirmed_at'), str) and not status.get('position_lost'))
    if status.get('wired_link_managed') is not False or proof != 'device' or report.get('stop_proof') != 'device':
        return False
    sample = device.get('status') or {}
    age = device.get('status_age_s')
    halt_at, observed_at = current.get('halt_monotonic'), device.get('status_monotonic')
    return (current.get('halt_attempted') is True
            and (report['generation'] < current['generation'] or covered or report.get('halt_attempted') is True)
            and finite(halt_at) and finite(observed_at) and 0 <= halt_at < observed_at
            and (device.get('connected') is True or device.get('simulated') is True)
            and device.get('stale') is False and type(age) in (int, float)
            and 0 <= age < agv.RECIPE_STALE_S and stopped(sample)
            and sample.get('fault_code') == 0 and sample.get('obstacle_stop') is False)


def corroborate_stop_resolution(status, report):
    current = status.get('stop') or {}
    requested = status.get('requested_stop')
    if requested and status.get('stop_resolution') and all(
            requested.get(key) == report.get(key) for key in ('boot', 'generation', 'stop_id', 'resolved_by')):
        current = status['stop_resolution']
    return (report.get('received') is True and report.get('stop_proof') != 'staffed'
            and isinstance(report.get('resolved_by'), dict)
            and report['resolved_by'] == {key: current.get(key) for key in ('boot', 'generation', 'stop_id')}
            and report.get('boot') == current.get('boot')
            and type(report.get('generation')) is int and type(current.get('generation')) is int
            and 0 < report['generation'] <= current['generation']
            and current.get('stop_proof') == 'staffed'
            and stop_corroborated(dict(status, stop=current), current))


def _validate_stop(value):
    _reply_fields(value, received=(bool,), halt_attempted=(bool,), confirmed=(bool,),
                  boot=(str,), generation=(int,), stop_id=(str,))
    if (value['generation'] < 1 or not value['received'] or not value['boot'] or not value['stop_id']):
        raise ValueError('Invalid Stop evidence.')
    if 'resolved_by' in value:
        reference = value['resolved_by']
        _reply_fields(reference, boot=(str,), generation=(int,), stop_id=(str,))
        if (reference['boot'] != value['boot'] or not reference['stop_id']
                or reference['generation'] < value['generation']):
            raise ValueError('Invalid Stop resolution reference.')
    if 'trigger' in value and not valid_stop_trigger(value['trigger']):
        value.pop('trigger')


def _validate_job(job):
    empty = type(None)
    _reply_fields(job, job_id=(str,), state=(str,), outcome=(str, empty),
                  result=(dict,), checkpoint=(dict, empty), error=(str, empty))
    if job['state'] not in ('waiting', 'accepted', 'running', 'done', 'failed', 'interrupted', 'stopped', 'refused'):
        raise ValueError('Malformed executor job state.')
    if job['outcome'] not in (None, 'succeeded', 'held', 'unknown', 'stopped', 'failed'):
        raise ValueError('Malformed executor job outcome.')
    result = job['result']
    hold = result.get('hold')
    if hold is not None:
        _reply_fields(hold, location=(str,))
    if job['state'] not in ('waiting', 'accepted', 'running'):
        validate_measured_rows(result, job['checkpoint'])
    if job['state'] == 'done' and (job['outcome'] is None or job['outcome'] != result.get('outcome')):
        raise ValueError('The executor job outcomes conflict.')
    if job['state'] in ('waiting', 'accepted', 'running') and job['outcome'] is not None:
        raise ValueError('The executor returned an outcome for an unfinished job.')
    exposure = result.get('open_air')
    if exposure is not None:
        _reply_fields(exposure, job_id=(str,), basket=(str,), run_id=(str,), lift_s=(int, float),
                      air_limit=(int, float))
        if (exposure['job_id'] != job['job_id'] or not result.get('steps') or
                (exposure['lift_s'], exposure['air_limit']) != (
                    result['steps'][-1]['lift_s'], result['steps'][-1]['limits']['air'])):
            raise ValueError('Malformed executor open-air evidence.')


def _validate_job_evidence(job):
    try:
        _validate_job(job)
    except ValueError as exc:
        raise JobEvidenceError(str(exc)) from exc


def validate_operator_snapshot(value):
    number = (int, float)
    empty = type(None)
    if 'active_job_id' not in value:
        raise ValueError('The IPC snapshot has no active job field for the Stop check.')
    _reply_fields(value, snapshot_seq=(int,), boot=(str,), device=(dict,), stop=(dict, empty),
                  stop_generation=(int,), active_job_id=(str, empty), job=(dict, empty),
                  session=(str, empty), armed=(bool,), arming=(bool,), lease_valid=(bool,),
                  controller_lease_remaining_s=number, lease_remaining_s=number,
                  low_battery_override_remaining_s=number, arm_confirmation_remaining_s=number + (empty,),
                  recovery_required=(bool,), operator_check=(dict, empty), evidence_faults=(dict,),
                  position_lost=(bool,), wired_link_managed=(bool,))
    if value['snapshot_seq'] <= 0 or any(
            value[key] is not None and (not finite(value[key]) or value[key] < 0) for key in
            ('controller_lease_remaining_s', 'lease_remaining_s', 'arm_confirmation_remaining_s',
             'low_battery_override_remaining_s')):
        raise ValueError('The IPC snapshot is invalid.')
    if 'owner' in value:
        _reply_fields(value, owner=(str, empty), armed_for=(str, empty), module_lease_id=(str, empty),
                      module_attestation=(dict, empty), module_attestation_expired=(bool,))


def _validate_reply(operation, value):
    empty = type(None)
    _reply_fields(value)
    if operation == 'health':
        _reply_fields(value, protocol=(int,), job_types=(dict,), simulated=(bool,), motion_enabled=(bool,),
                      boot=(str,), heartbeat_s=(int, float), lease_s=(int, float))
        if not all(type(version) is int for version in value['job_types'].values()):
            raise ValueError('Malformed executor job versions.')
        if 'manual_travel_isolated_track' in value:
            _reply_fields(value, manual_travel_isolated_track=(bool,))
        if 'manual_travel_missing_evidence' in value:
            _reply_fields(value, manual_travel_missing_evidence=(bool,))
        if 'wired_link_managed' in value:
            _reply_fields(value, wired_link_managed=(bool,))
        if 'manual_travel_unlimited' in value:
            _reply_fields(value, manual_travel_unlimited=(bool,))
        if value.get('manual_travel_until') is not None or value.get('manual_travel_unlimited'):
            deadline = (empty,) if value.get('manual_travel_unlimited') else (int, float)
            _reply_fields(value, manual_travel_until=deadline, manual_travel_min_battery=(int, float))
            if not 0 <= value['manual_travel_min_battery'] <= 100:
                raise ValueError('Malformed manual travel battery floor.')
    elif operation == 'heartbeat':
        _reply_fields(value, lease_valid=(bool,), boot=(str,))
    elif operation == 'ur-power':
        if not value:
            return
        _reply_fields(value, reachable=(bool,), mode=(str, empty), program_state=(str, empty))
        if 'block' in value:
            _reply_fields(value, block=(str,))
    elif operation == 'bms-sample':
        _reply_fields(value, recorded=(bool,))
    elif operation == 'bluetooth_speed':
        _reply_fields(value, boot=(str,), request_id=(str,), phase=(str,))
    elif operation == 'wired_speed':
        _reply_fields(value, boot=(str,), speed_m_h=(int,))
        if not 0 <= value['speed_m_h'] <= 0xffff:
            raise ValueError('Invalid wired speed read-back.')
    elif operation == 'stop':
        _validate_stop(value)
    elif operation == 'submit':
        _validate_job_evidence(value)
    elif operation == 'robot-joints':
        _reply_fields(value, pose=(dict, empty))
    elif operation == 'jobs':
        _reply_fields(value, jobs=(list,))
        for job in value['jobs']:
            _validate_job_evidence(job)
    elif operation in READS | CONTROLS:
        if 'snapshot_seq' in value:
            validate_operator_snapshot(value)
        _reply_fields(value, device=(dict,), boot=(str,), lease_valid=(bool,), armed=(bool,),
                      session=(str, empty), stop_generation=(int,), stop=(dict, empty),
                      recovery_required=(bool,), recovery_ids=(list,), quality_alarm=(dict, empty),
                      job=(dict, empty), operator_check=(dict, empty))
        if 'wired_link_managed' in value:
            _reply_fields(value, wired_link_managed=(bool,))
        if 'arming' in value:
            _reply_fields(value, arming=(bool,))
        remaining = value.get('low_battery_override_remaining_s', 0)
        if not finite(remaining) or not 0 <= remaining <= LOW_BATTERY_OVERRIDE_S:
            raise ValueError('Invalid low-battery override duration.')
        if value['stop_generation'] < 0:
            raise ValueError('Invalid executor generation.')
        if 'owner' in value:
            _reply_fields(value, owner=(str, empty), armed_for=(str, empty))
            if value['armed_for'] != (value['owner'] if value['armed'] else None) or (
                    value['armed'] and value['owner'] is None):
                raise ValueError('The executor Arm and owner do not agree.')
        if 'module_attestation' in value:
            _reply_fields(value, module_attestation=(dict, empty), module_attestation_expired=(bool,))
            if 'module_lease_id' in value:
                _reply_fields(value, module_lease_id=(str, empty))
            attestation = value['module_attestation']
            if attestation is not None:
                _reply_fields(attestation, owner=(str,), expires_at=(int, float), remaining_s=(int, float))
                listing = value.get('transfer_progress')
                if (attestation['owner'] != value.get('armed_for') or value['module_attestation_expired']
                        or not finite(attestation['expires_at']) or not finite(attestation['remaining_s'])
                        or not 0 <= attestation['remaining_s'] <= (LIST_ARM_S if listing else MODULE_ATTESTATION_S)
                        or not attestation['remaining_s'] and not (listing and value.get('active_job_id'))):
                    raise ValueError('Invalid executor module Arm confirmation.')
        check = value['operator_check']
        if check is not None:
            _reply_fields(check, reason=(str,), location=(str, empty), basket=(str, empty),
                          job_id=(str, empty), step=(int, empty), technician=(bool,))
            if 'run_id' in check:
                _reply_fields(check, run_id=(str, empty))
            if value['armed']:
                raise ValueError('The executor is armed during an operator check.')
        device = value['device']
        _reply_fields(device, connected=(bool,), status=(dict, empty), status_age_s=(int, float, empty),
                      settings=(dict, empty), results=(dict,), log=(list,), connection_id=(int,), stale=(bool,))
        if device['connected']:
            _reply_fields(device['settings'], mode=(str,))
        for name in ('log', 'events'):
            entries = device.get(name, [])
            if not isinstance(entries, list):
                raise ValueError('Malformed executor event stream.')
            for entry in entries:
                _reply_fields(entry, id=(int,))
                if entry['id'] < 1:
                    raise ValueError('Malformed executor event ID.')
                for key in ('timestamp', 'direction', 'hex', 'field', 'reason'):
                    if key in entry:
                        _reply_fields(entry, **{key: (str,)})
                if 'decode' in entry:
                    _reply_fields(entry, decode=(dict,))
        if not all(isinstance(ident, str) for ident in value['recovery_ids']):
            raise ValueError('Malformed executor recovery IDs.')
        if 'evidence_faults' in value and (not isinstance(value['evidence_faults'], dict)
                or not all(isinstance(reason, str) for reason in value['evidence_faults'].values())):
            raise ValueError('Malformed executor evidence faults.')
        for key in ('active_job_id', 'latest_job_id', 'latest_manual_job_id', 'latest_work_id'):
            if key in value:
                _reply_fields(value, **{key: (str, empty)})
                if value[key] is not None and not ID.fullmatch(value[key]):
                    raise ValueError('Malformed executor job ID.')
        if 'latest_panel_visit_station' in value:
            _reply_fields(value, latest_panel_visit_station=(int, empty))
            station = value['latest_panel_visit_station']
            if not value.get('latest_manual_job_id') or (station is not None and not 1 <= station <= 255):
                raise ValueError('Invalid IPC panel station visit.')
        if value['quality_alarm'] is not None:
            _reply_fields(value['quality_alarm'], job_id=(str,), reason=(str,))
        if value['job'] is not None:
            _validate_job_evidence(value['job'])
        for name in ('requested_stop', 'stop_resolution'):
            if name in value:
                receipt = value[name]
                _validate_stop(receipt)
                if receipt['boot'] != value['boot'] or receipt['generation'] > value['stop_generation']:
                    raise ValueError('Invalid Stop evidence.')
        if value['stop'] is not None:
            _validate_stop(value['stop'])
            if value['stop']['boot'] != value['boot'] or value['stop']['generation'] > value['stop_generation']:
                raise StopEvidenceError(value)
            if value['stop']['confirmed'] and not stop_corroborated(value, value['stop']):
                raise StopEvidenceError(value)


def legacy_display_status(value, boot):
    _reply_fields(value, boot=(str,))
    if value['boot'] != boot:
        raise ValueError('The legacy status boot does not match health.')
    projected = dict(value, lease_valid=False, session=None, job=None, stop=None, operator_check=None)
    for key in ('snapshot_seq', 'active_job_id', 'latest_job_id', 'latest_manual_job_id',
                'latest_panel_visit_station'):
        projected.pop(key, None)
    _validate_reply('status', projected)
    return projected


def _validate_reply_identity(operation, request, reply):
    if operation == 'ur-power' and not request and not reply:
        raise ValueError('The UR10e status is empty.')
    if 'boot' in request and 'boot' in reply and request['boot'] != reply['boot']:
        raise ValueError('Executor response boot does not match the request.')
    if operation == 'stop' and 'stop_id' in request and request['stop_id'] != reply['stop_id']:
        raise ValueError('Executor Stop identity does not match the request.')
    if operation == 'bluetooth_speed' and any(reply[key] != request.get(key) for key in ('request_id', 'phase')):
        raise ValueError('Executor response does not match the Bluetooth maintenance request.')
    if operation == 'status' and 'requested_stop' in reply:
        if reply['requested_stop']['stop_id'] != request.get('stop_id'):
            raise ValueError('Executor Stop identity does not match the request.')
    if operation in ('status', 'submit'):
        job = reply['job'] if operation == 'status' else reply
        if job is not None and 'job_id' in request and job['job_id'] != request['job_id']:
            raise JobEvidenceError('Executor job identity does not match the request.')


def deliver_priority_stop(request, body, persist):
    if isinstance(request, Client):
        return request('stop', body, after_send=persist)
    # Injected transports can block inside the call without exposing their send boundary.
    entered, reply = Event(), Future()

    def deliver():
        entered.set()
        try:
            reply.set_result(request('stop', body))
        except BaseException as exc:
            reply.set_exception(exc)

    Thread(target=deliver, name='priority-stop', daemon=True).start()
    entered.wait()
    persist()
    return reply.result()


class Client(JobClient):
    def __init__(self, port, token, *, host=LOOPBACK, certificate=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError('Choose a fixed executor port.')
        if certificate is None and host != LOOPBACK:
            raise ValueError('The line-LAN executor requires a pinned HTTPS certificate.')
        super().__init__(token)
        self.port, self.host, self.certificate = port, host, certificate
        self.tls = create_default_context(cafile=certificate) if certificate is not None else None

    def read_legacy_status(self, boot):
        return self('status', legacy_boot=boot)

    def for_owner(self, owner):
        if owner == self.owner_id:
            return self
        if self.owner_id == 'calibration':
            raise ValueError('Calibration may use only its own key.')
        if owner == 'agv-page':
            cls, key = OperatorApp, self.key
        elif owner == 'calibration':
            cls, key = CalibrationModule, calibration_key(self.key)
        else:
            raise ValueError('Choose agv-page or calibration as the built-in owner.')
        return cls(self.port, key, host=self.host, certificate=self.certificate)

    def __call__(self, operation, body=None, *, legacy_boot=None, after_send=None):
        from urllib.parse import urlencode
        path = f'/v1/{operation}'
        headers = {'Authorization': 'Bearer ' + self.key}
        if self.owner_id is not None:
            headers['X-Client-Owner'] = self.owner_id
        method = 'GET' if operation in READS or operation == 'ur-power' and not body else 'POST'
        payload = None
        if method == 'POST':
            payload = json.dumps(body or {}, allow_nan=False)
            headers['Content-Type'] = 'application/json'
        elif body:
            path += '?' + urlencode(body)
        writes = {'submit', 'arm', 'disarm', 'connect', 'claim', 'release', 'reply', 'operator_check',
                  'staff_stop', 'take_back_control', 'reset_ack', 'clear_stop', 'low_battery_override'}
        timeout = 5 if operation in writes else {'status_read': 5, 'wired_speed': 17, 'bluetooth_speed': 12, 'ur-power': 15 if body else 2}.get(operation, .8)
        conn = (HTTPSConnection(self.host, self.port, timeout=timeout, context=self.tls) if self.tls is not None
                else HTTPConnection(self.host, self.port, timeout=timeout))
        try:
            try:
                conn.request(method, path, payload, headers)
            finally:
                if after_send is not None:
                    after_send()
            reply = conn.getresponse()
            if reply.status >= 500:
                raise OSError('IPC executor unavailable.')
            try:
                if operation == 'battery-history' and reply.status == 200:
                    return read_history(reply)
                value = json.load(reply, parse_int=_reply_int, parse_float=_reply_float, parse_constant=_reply_float)
                _reply_fields(value)
                if reply.status == 200:
                    if operation == 'status' and legacy_boot is not None:
                        value = legacy_display_status(value, legacy_boot)
                    else:
                        _validate_reply(operation, value)
                    _validate_reply_identity(operation, body or {}, value)
                elif 'admitted' in value:
                    _reply_fields(value, admitted=(bool,), error=(str,), job_id=(str,))
                    if (operation != 'submit' or reply.status != 409 or value['admitted'] is not False
                            or value['job_id'] != (body or {}).get('job_id')):
                        raise ValueError('Malformed IPC preadmission refusal.')
            except (JobEvidenceError, StopEvidenceError):
                raise
            except (ValueError, RecursionError) as exc:
                raise OSError('Invalid IPC executor response.') from exc
            if reply.status != 200:
                if value.get('admitted') is False:
                    raise AdmissionRefused(value['job_id'], value['error'])
                error = ValueError(value.get('error', 'IPC executor refused the request.'))
                error.blocked = value.get('blocked')
                raise error
            return value
        except HTTPException as exc:
            raise OSError('Interrupted IPC executor response.') from exc
        finally:
            conn.close()


class OperatorApp(Client):
    owner_id = 'agv-page'
    scopes = frozenset({'operator'})


class CalibrationModule(Client):
    owner_id = 'calibration'
    scopes = frozenset({'read', 'jobs'})

    def __call__(self, operation, body=None, **options):
        if operation not in READS | {'claim', 'release', 'submit', 'heartbeat', 'stop'}:
            raise ValueError('This operation requires the operator app key.')
        return super().__call__(operation, body, **options)

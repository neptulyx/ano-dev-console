"""Katana's AGV and robot job link to the IPC."""
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
import json
import re
from threading import Event, Lock, RLock, Thread, Timer
from time import monotonic, time
from typing import NamedTuple
from uuid import uuid4

from . import agv, operator_approval
from .agv import RECIPE_STALE_S, STALE_AFTER, feedback_clock
from .agv_feedback import station_snapshot
from .ipc_protocol import (JOB_FIELDS, PICK_PLACE_FIELDS, TEACHING_FIELDS, TOOL_JOBS, WINDOW_S, AdmissionRefused, HEARTBEAT_S, PROTOCOL, RESUME_SCOPE_REQUIRED, check_manual_attestation,
                       LOW_BATTERY_HARD_FLOOR, STOP_PROOF_VERSION, check_manual_feedback, heartbeat_interval)
from .ipc_client import (
    JobEvidenceError, StopEvidenceError, _validate_job_evidence, _validate_reply_identity,
    corroborate_stop_resolution, deliver_priority_stop,
    legacy_display_status, stop_corroborated, stop_proof_compatible, validate_operator_snapshot,
)
from .calibration_package import jobs
from .line_link import LineLink, line_carrier


ID, atomic_json = jobs.ID, jobs.atomic_json

PENDING_STATES = {"accepted", "running", "waiting"}
ROBOT_OWNER = 'dev-console-robot'
TEACHER_HEARTBEAT_TIMEOUT = 2
SUPERVISED_TEACHING = ('return_observation', 'validate_move')
NO_STOP_RECEIPT = dict(received=False, halt_attempted=False, confirmed=False)
UNKNOWN_STOP_SOURCE = 'unknown'
LEGACY_EXECUTOR_BOOT = re.compile(r'[0-9a-f]{32}')


class StopReceipt(NamedTuple):
    stop_id: str
    boot: str
    generation: int | None
    source: str | None

    @classmethod
    def parse(cls, value):
        if isinstance(value, list) and len(value) == 4:
            ident, boot, generation, source = value
            if (isinstance(ident, str) and ID.fullmatch(ident)
                    and isinstance(boot, str) and ID.fullmatch(boot)
                    and (generation is None or type(generation) is int and generation > 0)
                    and (source is None or isinstance(source, str) and re.fullmatch('[0-9a-f]{64}', source))):
                return cls(*value)
        raise ValueError('The Stop receipt is invalid.')


def receipt_set(values, *, journal=False):
    if not isinstance(values, list):
        raise ValueError('The Stop receipt list is invalid.')
    return frozenset(
        StopReceipt.parse(value[:3] + [None])._replace(source=UNKNOWN_STOP_SOURCE)
        if journal and isinstance(value, list) and len(value) == 4 and value[3] == UNKNOWN_STOP_SOURCE
        else StopReceipt.parse(value) for value in values
    )


def legacy_stop_history(status):
    version = status.get('stop_proof_version')
    return type(version) is int and version == 1 and status.get('stop_receipt_lookup') is True


def stop_lifecycle(status):
    view = status.get('stop_lifecycle')
    if (isinstance(view, dict) and isinstance(view.get('ipc_boot'), str)
            and ID.fullmatch(view['ipc_boot']) and type(view.get('unconfirmed')) is bool
            and isinstance(view.get('pending'), list)):
        return view
    return None


def clear_stop_status(status):
    return (stop_proof_compatible(status) and status.get('robot_stop_uncertain', False) is False
            and status.get('position_lost') is False and status.get('recovery_required') is False
            and status.get('armed') is False
            and (status.get('device') or {}).get('armed') is False
            and 'stop' in status and (status['stop'] is None or stop_corroborated(status, status['stop'])))


def can_resolve_receipts(status, view):
    # An open Operator check or a lost position is a separate block. It does not make a confirmed Stop doubtful.
    return (view is not None and not view['unconfirmed'] and not view['pending']
            and status.get('arming') is False and clear_stop_status(dict(status, recovery_required=False, position_lost=False)))


def legacy_retirement(status, stop_id):
    retired = status.get('retired_stop')
    if (status.get('stop') is None and clear_stop_status(status) and status.get('arming') is not True
            and isinstance(retired, dict) and isinstance(retired.get('boot'), str)
            and LEGACY_EXECUTOR_BOOT.fullmatch(retired['boot'])
            and retired == dict(stop_id=stop_id, boot=retired['boot'], source=None)):
        return StopReceipt(stop_id, retired['boot'], None, None)
    return None


def disconnected():
    return dict(connected=False, armed=False, stale=True, status_age_s=None, status=None,
                executor_link=True, executor_reachable=False, wired_port='IPC executor',
                sequence=0, connection_id=0, log=[], events=[], results={}, ports=[], commands=[],
                recipe_active=False, motion_block='The IPC job gateway is unavailable.')


def _same_stop(first, second):
    return bool(first and second and all(first.get(key) == second.get(key)
                                        for key in ('boot', 'stop_id', 'generation')))


class ExecutorLink:
    def __init__(self, client, root, *, bluetooth=None, route_address=None, stop_client=None, approval_key=None, robot_client=None):
        self.client = client
        self.stop_client = stop_client
        self.approval_key = approval_key
        self.job_gateway = getattr(client, 'tls', None) is not None
        self.calibration_client = client.for_owner('calibration') if self.job_gateway else client
        self.robot_client, self.robot_lease = robot_client, None
        self.loop_run = None
        self.loop_path = root / 'executor-loop.json'
        try:
            self.saved_loop = self._load(self.loop_path)
        except (ValueError, OSError):
            self.saved_loop = None
        self.teacher_lock = Lock()
        self.teacher_supervision = None
        self.bluetooth = bluetooth
        self.line_link = LineLink(line_carrier(route_address))
        self.last_rs485_station_count = None
        self.session = uuid4().hex
        # Scope browser sequence numbers independently of the IPC control lease.
        self.console_instance = uuid4().hex
        self.sequence = self.heartbeat_sequence = self.connection_id = 0
        self.device_identity = self.identity = None
        self.stop_path = root / 'executor-stop.json'
        self.manual_path = root / 'executor-manual-visit.json'
        self.manual_witness = self.manual_path.with_name('executor-manual-active.json')
        self.manual_history_directory = root / 'executor-manual-history'
        self.stop_latch = {}
        self.stop_primary_failure = None
        self.journal_fault = None
        self.stop_witness = self.stop_path.with_name('executor-stop-witness.json')
        self.storage_check = None
        self.stop_intent = self._load_checked(self.stop_path)
        witness = self._load_checked(self.stop_witness)
        self.stop_written = witness
        primary = (self.stop_intent or {}).get('id')
        if not self.journal_fault and not witness and not self.stop_path.exists():
            try:
                atomic_json(self.stop_path, None, sync_directory=True)
            except OSError as exc:
                self.storage_check = f'{self.stop_path.name}: {exc}'
        if witness and witness['id'] != primary:
            if primary in witness.get('previous', ()) and self.stop_path.is_file():
                self.storage_check = f'{self.stop_path.name}: Stop publication was interrupted.'
            else:
                self.journal_fault = f'{self.stop_path.name} is missing or inconsistent. Check the saved records.'
            self.stop_latch['pending'] = witness
        elif self.stop_intent:
            if not witness:
                self.journal_fault = f'{self.stop_witness.name} is missing. Check the saved records.'
            if witness and witness.get('revision') != self.stop_intent.get('revision'):
                self.stop_latch['pending'] = witness
            elif not self.stop_intent['report']['confirmed']:
                self.stop_latch['pending'] = self.stop_intent
        if witness and witness['id'] != primary and witness.get('storage_check'):
            self.storage_check = witness['storage_check']
        if self.stop_intent and self.stop_intent.get('storage_check'):
            self.storage_check = self.stop_intent['storage_check']
        recovery_stop = self._pending_stop() or self.stop_intent or {}
        self.storage_context = dict(run_id=recovery_stop.get('run_id'), job_id=recovery_stop.get('job_id'))
        self.manual = self._load_checked(self.manual_path)
        active = self.manual_marker = self._load_checked(self.manual_witness)
        self.manual_history = None
        if active:
            self._verify_manual_history()
            archives = active.get('archives', {})
            if archives:
                self.manual_history = self._load_checked(self.manual_history_directory / (next(reversed(archives)) + '.json'))
            if self.manual and any(self.manual.get(key) != active['intent'].get(key)
                                   for key in ('id', 'station', 'boot', 'session', 'stop_generation', 'request_id',
                                               'attestation', 'attested_at')):
                self.journal_fault = f'{self.manual_path.name} conflicts with its intent. Check the saved records.'
            elif active['id'] not in archives and not active['committed']:
                self.manual = dict(self.manual or active['intent'], doubt='Station submission was interrupted.')
            elif active['id'] not in archives and not self.manual:
                self.journal_fault = f'{self.manual_path.name} is missing or inconsistent. Check the saved records.'
        elif self.manual or self.manual_history_directory.exists():
            self.journal_fault = f'{self.manual_witness.name} is missing. Check the saved records.'
        self.stop_lock, self.stop_receipts, self.manual_lock = Lock(), Lock(), RLock()
        self.stop_send_lock = Lock()
        self.bluetooth_stop_epoch = 0
        self.stop_observation = self.stop_retry_report = None
        self.closing = Event()
        self.stop_witness_ready = Event()
        self.lock = RLock()
        self.stop_boot_lock = Lock()
        self.stop_boot = None
        self.remote_stop_pending = None
        # Delivery has one priority slot. Evidence must survive replacement of that slot.
        self.receipt_path = self.stop_path.with_name('executor-stop-receipts.json')
        self.receipt_lock = Lock()
        try:
            self.unresolved = receipt_set(self._load(self.receipt_path), journal=True) if (
                self.receipt_path.exists() or self.receipt_path.is_symlink()) else frozenset()
            if self.stop_intent:
                self._remember_delivery(self.stop_intent['report'], self.stop_intent)
        except (OSError, ValueError):
            self.unresolved = None
            self.journal_fault = f'{self.receipt_path.name} is unreadable. Check the saved records.'
        self.snapshot_seq = 0
        self.retired_boots = set()
        self.local_status = disconnected()
        self.local_status.update(serial_available=True, commands=agv.commissioning_commands(),
                                 motion_block='Waiting for executor capabilities.')
        self.cached = dict(self.local_status)
        self.sampled = self.feedback_sampled = feedback_clock()
        self.control = {}
        self.feedback = {}
        self.poll_failed_at = float('-inf')
        self.read_only_native_arm = False
        self.last_panel_id = None
        self.worker = Thread(target=self._loop, daemon=True, name='agv-executor-heartbeat')
        self.stop_witness_worker = Thread(target=self._write_stop_witnesses, daemon=True, name='agv-stop-witness')
        self.stop_retry_worker = Thread(target=self._retry_stops, daemon=True, name='agv-stop-retry')
        self.stop_witness_worker.start()
        self.stop_retry_worker.start()
        self.worker.start()

    @staticmethod
    def _load(path):
        if path.is_symlink():
            raise ValueError('Executor intents require regular journal files.')
        if path.exists():
            return json.loads(path.read_text())

    def _load_checked(self, path):
        try:
            value = self._load(path)
            if value is not None and (not isinstance(value, dict) or
                                      not isinstance(value.get('id'), str) or not ID.fullmatch(value['id'])):
                raise ValueError('The executor journal has no valid ID.')
            if path in (self.stop_path, self.stop_witness) and value is not None and (
                    not isinstance(value.get('report'), dict) or any(type(value['report'].get(key)) is not bool
                    for key in NO_STOP_RECEIPT)):
                raise ValueError('The Stop journal has no valid report.')
            if path in (self.stop_path, self.stop_witness) and value is not None and 'legacy_origin' in value:
                origin = StopReceipt.parse(value['legacy_origin'])
                if (origin.stop_id != value['id'] or origin.generation is None or origin.source is not None
                        or not LEGACY_EXECUTOR_BOOT.fullmatch(origin.boot)):
                    raise ValueError('The Stop journal has no valid report.')
            if path == self.manual_witness and value is not None and (
                    type(value.get('committed')) is not bool or not isinstance(value.get('intent'), dict)
                    or value['intent'].get('id') != value['id']
                    or not isinstance(value.get('archives'), dict)
                    or any(not ID.fullmatch(ident) or not isinstance(digest, str) or len(digest) != 64
                           for ident, digest in value['archives'].items())):
                raise ValueError('The manual visit witness has no valid intent.')
            if path == self.manual_path and value is not None and (
                    'result' not in value or type(value.get('station')) is not int):
                raise ValueError('The manual visit journal has no valid intent.')
            return value
        except (OSError, ValueError):
            self.journal_fault = f'{path.name} is unreadable. Check the saved records.'

    def _pending_stop(self):
        return self.stop_latch.get('pending')

    def _remote_pending(self):
        return self.remote_stop_pending is not None or self.unresolved is None or bool(self.unresolved)

    def _update_receipts(self, pending, proven=()):
        with self.receipt_lock:
            if self.unresolved is None:
                return
            updated = self.unresolved.difference(proven).union(pending)
            if updated == self.unresolved:
                return
            # Publish additions before I/O. Only release a warning after a durable write.
            self.unresolved = self.unresolved.union(pending)
            try:
                atomic_json(self.receipt_path, sorted(updated, key=repr), sync_directory=True)
            except OSError:
                self.journal_fault = f'Cannot save {self.receipt_path.name}. Check the saved records.'
            else:
                self.unresolved = updated

    def _remember_delivery(self, report, intent):
        if not report.get('received') or report.get('confirmed'):
            return
        identity = [report.get('stop_id'), report.get('boot'), report.get('generation'), None]
        if report.get('stop_lifecycle_version') == 1 or report.get('record_state'):
            receipt = StopReceipt.parse(report.get('receipt', identity))
        elif isinstance(identity[1], str) and LEGACY_EXECUTOR_BOOT.fullmatch(identity[1]):
            ticket = StopReceipt.parse(identity)
            previous = intent['report']
            changed = previous.get('received') and any(
                previous.get(key) != report.get(key) for key in ('boot', 'generation'))
            if changed:
                # A restored legacy ticket can have a new boot or generation.
                receipt = ticket._replace(source=UNKNOWN_STOP_SOURCE)
            elif 'legacy_origin' in intent:
                return
            else:
                receipt = ticket._replace(generation=None)
        else:
            return
        self._update_receipts([receipt])

    def _publish_stop(self, intent):
        self.bluetooth_stop_epoch += 1
        intent = dict(intent, storage_check=self.storage_check, revision=uuid4().hex)
        self.stop_latch['pending'] = intent
        return intent

    def _persist_stop_witness(self, intent):
        with self.stop_receipts:
            current = self._pending_stop()
            if current is None or current.get('revision') != intent.get('revision'):
                return
            if self.stop_written and self.stop_written.get('revision') == intent.get('revision'):
                return
            previous = (self.stop_written or {}).get('id'), (self.stop_intent or {}).get('id')
            witness = dict(intent, previous=list(dict.fromkeys(previous)))
            try:
                atomic_json(self.stop_witness, witness, sync_directory=True)
                self.stop_written = witness
            except OSError as exc:
                self._stop_write_error(intent, self.stop_witness, exc)

    def _stop_write_error(self, intent, path, exc):
        self.flag_storage_failure(f'{path.name}: {exc}', run_id=intent.get('run_id'), job_id=intent.get('job_id'))

    def _write_stop_witnesses(self):
        while not self.closing.is_set():
            self.stop_witness_ready.wait()
            self.stop_witness_ready.clear()
            with self.stop_lock:
                result = self.stop_retry_report
                self.stop_retry_report = None
                intent = self._pending_stop()
            if result:
                self._save_stop_report(*result)
            elif intent:
                self._persist_stop_witness(intent)

    def _retry_stops(self):
        while not self.closing.is_set():
            started = monotonic()
            intent = self._pending_stop()
            if intent:
                self._deliver_stop(intent, retry=True)
            self.closing.wait(max(0, HEARTBEAT_S - (monotonic() - started)))

    @staticmethod
    def _check_stop_receipt(report, intent):
        if (not isinstance(report, dict) or report.get('stop_id') != intent['id'] or report.get('received') is not True
                or not isinstance(report.get('boot'), str) or type(report.get('generation')) is not int
                or report['generation'] < 1):
            raise ValueError('The Stop reply conflicts with the pending request.')

        if 'receipt' in report:
            receipt = StopReceipt.parse(report['receipt'])
            if (report.get('stop_lifecycle_version') != 1 or receipt.stop_id != intent['id']
                    or receipt.source is not None or receipt.generation is not None):
                raise ValueError('The Stop reply conflicts with the pending request.')

    def _read_stop_status(self, intent, status=None, acquired_at=None):
        if status is None:
            acquired_at = feedback_clock()
            try:
                status = self._call_ipc(self.client, 'status')
            except StopEvidenceError as exc:
                status = exc.status
            meta = self.cached.get('executor_health') if self.sampled <= self.poll_failed_at else None
            identity = self.identity if status.get('lease_valid') is True else None
            self._apply(status, identity, meta, acquired_at=acquired_at)
        if status.get('stop_receipt_lookup') is True:
            lookup_at = feedback_clock()
            try:
                return self._call_ipc(self.client, 'status', {'stop_id': intent['id']}), lookup_at
            except StopEvidenceError as exc:
                return exc.status, lookup_at
            except (OSError, ValueError):
                # Preserve the current status when the receipt lookup fails.
                pass
        return status, acquired_at

    def _verify_stop_report(self, status, report):
        historical = status.get('requested_stop')
        confirmed = stop_corroborated(status, report)
        if _same_stop(historical, report):
            confirmed = confirmed or stop_corroborated(dict(status, stop=historical), report)
        resolved = corroborate_stop_resolution(status, report)
        position_lost = status.get('position_lost', self.cached.get('position_lost'))
        verified = dict(report, confirmed=(confirmed or resolved) and position_lost is not True)
        if not resolved:
            verified.pop('resolved_by', None)
        return verified

    def _send_stop(self, intent):
        try:
            body = {'stop_id': intent['id']}
            if intent.get('trigger_code'):
                body['trigger_code'] = intent['trigger_code']
            report = None
            if self.stop_client:
                try:
                    report = self._call_ipc(self.stop_client, 'stop', body, after_send=self.stop_witness_ready.set)
                    self._check_stop_receipt(report, intent)
                except (OSError, ValueError):
                    report = None
                    with self.stop_lock:
                        if self._pending_stop() is intent:
                            self.stop_primary_failure = intent['revision']
            if report is None:
                report = self._call_ipc(deliver_priority_stop, self.client, body, self.stop_witness_ready.set)
                self._check_stop_receipt(report, intent)
            return report
        except (OSError, ValueError):
            return dict(NO_STOP_RECEIPT)

    def _deliver_stop(self, intent, *, retry=False):
        # Serialize Katana's Stop connections, without holding a persistence lock.
        with self.stop_send_lock:
            current = self._pending_stop()
            if current is None or current.get('revision') != intent.get('revision'):
                saved = self.stop_intent
                if current is None and saved and saved.get('revision') == intent.get('revision'):
                    return dict(saved['report'])
                return dict(NO_STOP_RECEIPT)
            report = self._send_stop(intent)
            if 'receipt' in report:
                # The old journal may know the generation that the IPC could not recover.
                origin = StopReceipt.parse(report['receipt'])
                previous = current['report']
                if 'legacy_origin' in current:
                    prior = StopReceipt.parse(current['legacy_origin'])
                    generation = prior.generation if prior.boot == origin.boot else None
                else:
                    generation = previous.get('generation') if previous.get('boot') == origin.boot else None
                report = dict(report, boot=origin.boot, generation=generation, confirmed=False)
            with self.stop_lock:
                self.stop_observation = intent.get('revision'), report
        status = acquired_at = None
        if 'receipt' not in report and (report.get('confirmed') or report.get('resolved_by')):
            try:
                status, acquired_at = self._read_stop_status(intent)
                report = self._verify_stop_report(status, report)
            except (OSError, ValueError):
                report = dict(report, confirmed=False)
        self._remember_delivery(report, current)
        if retry:
            with self.stop_lock:
                self.stop_retry_report = intent, report, status, acquired_at
                self.stop_witness_ready.set()
            return
        return self._save_stop_report(intent, report, status, acquired_at)

    def _save_stop_report(self, intent, report, status, acquired_at, *, retired=False):
        self._persist_stop_witness(intent)
        with self.stop_receipts:
            pending = self._pending_stop()
            current = pending or self.stop_intent
            if (current is None or current.get('revision') != intent.get('revision')
                    or not self.stop_written or self.stop_written.get('revision') != intent.get('revision')):
                return dict(report, confirmed=False)
            previous = current['report']
            lookup_proof = retired or report.get('record_state')
            if not lookup_proof and report.get('boot') in self.retired_boots:
                return dict(previous, confirmed=False)
            if not pending and not (report['confirmed'] and report.get('stop_proof') == 'staffed'
                                    and previous.get('stop_proof') != 'staffed' and _same_stop(report, previous)):
                return dict(previous)
            original_receipt = any(value.get('stop_lifecycle_version') == 1 or value.get('record_state')
                                   for value in (previous, report))
            known = previous
            if original_receipt and 'legacy_origin' in current:
                origin = StopReceipt.parse(current['legacy_origin'])
                known = dict(previous, boot=origin.boot, generation=origin.generation)
            different_receipt = any(known.get(key) != report.get(key) for key in ('boot', 'generation'))
            if previous['received'] and (not report['received'] or original_receipt and different_receipt or
                    (not report['confirmed'] and previous.get('boot') == report.get('boot') and previous['halt_attempted']
                     and not report['halt_attempted'])):
                report = dict(previous, confirmed=False)
            try:
                with self.stop_boot_lock if report['confirmed'] else nullcontext():
                    observed_boot = status['boot'] if lookup_proof and status is not None else report.get('boot')
                    if report['confirmed'] and (
                            self.stop_boot != observed_boot or acquired_at is None or acquired_at <= self.poll_failed_at
                            or previous.get('boot') == report['boot'] and not _same_stop(previous, report)
                            or lookup_proof and (acquired_at < self.feedback_sampled or
                                self.cached.get('stop_generation', -1) > status['stop_generation'])):
                        if not pending:
                            return dict(previous)
                        report = dict(report, confirmed=False)
                    updated = dict(current, report=report, storage_check=self.storage_check)
                    if (not original_receipt and 'legacy_origin' not in updated and previous['received']
                            and different_receipt and not report['confirmed'] and report['received']
                            and isinstance(previous.get('boot'), str) and LEGACY_EXECUTOR_BOOT.fullmatch(previous['boot'])
                            and type(previous.get('generation')) is int and previous['generation'] > 0):
                        updated['legacy_origin'] = [current['id'], previous['boot'], previous['generation'], None]
                    if updated != self.stop_intent:
                        atomic_json(self.stop_path, updated, sync_directory=True)
                        self.stop_intent = updated
                    if report['confirmed'] and not original_receipt and status.get('position_lost') is False:
                        native = StopReceipt(report['stop_id'], report['boot'], None, None)
                        unknown = native._replace(generation=report['generation'], source=UNKNOWN_STOP_SOURCE)
                        self._update_receipts((), [native, unknown])
                    with self.stop_lock:
                        if self._pending_stop() is not pending:
                            return dict(report, confirmed=False)
                        if pending:
                            if report['confirmed']:
                                del self.stop_latch['pending']
                            else:
                                self.stop_latch['pending'] = updated
            except OSError as exc:
                self._stop_write_error(intent, self.stop_path, exc)
                return dict(report, confirmed=False)
        return report

    def _retain_staffed_stop(self, status):
        current, saved = status.get('stop'), self.cached.get('executor_stop')
        if (current and saved and saved.get('stop_proof') == 'staffed'
                and all(current.get(key) == saved.get(key) for key in ('boot', 'stop_id', 'generation'))):
            # Request time cannot order views of the same ticket during staffed confirmation.
            witnessed = dict(status, stop=saved)
            if stop_corroborated(witnessed, saved):
                return witnessed
        return status

    def _recheck_stop(self, status):
        # Stop delivery can call this while holding the latch lock.
        if self._pending_stop():
            return
        intent = self.stop_intent
        report = (intent or {}).get('report') or {}
        current = status.get('stop')
        # Arm consumes the current receipt.
        if report.get('record_state') or not report.get('confirmed') or not current or status.get('boot') != report.get('boot'):
            return
        generation = current.get('generation')
        resolution = report.get('resolved_by')
        proof_generation = resolution.get('generation') if isinstance(resolution, dict) else report.get('generation')
        # A later ticket can contradict an older receipt only if it supplied the proof.
        if (type(generation) is int and type(proof_generation) is int and generation > proof_generation
                and (isinstance(resolution, dict) or report.get('stop_proof') == 'staffed'
                     or not current.get('confirmed') or current.get('stop_proof') != report.get('stop_proof')
                     or report.get('halt_monotonic') not in (None, current.get('halt_monotonic')))):
            return
        if (current.get('stop_id') != report.get('stop_id') and type(generation) is int
                and type(report.get('generation')) is int and generation < report['generation']):
            return
        if (_same_stop(report, current) and current.get('stop_proof') == 'staffed'
                and stop_corroborated(status, current)):
            return
        if stop_corroborated(status, report) or corroborate_stop_resolution(status, report):
            return
        with self.stop_lock:
            if self.stop_intent is intent and not self._pending_stop():
                self._publish_stop(dict(intent, report=dict(report, confirmed=False)))

    def _observe_stop_status(self, intent, status, *, acquired_at=None):
        view = stop_lifecycle(status)
        previous = intent['report']
        origin = (StopReceipt.parse(intent['legacy_origin']) if 'legacy_origin' in intent else
                  StopReceipt(intent['id'], previous.get('boot'), previous.get('generation'), None))
        if view is not None:
            # The IPC closed this Stop after a review. It has no Stop record any more.
            if ('stop_record' not in status and previous.get('boot') and can_resolve_receipts(status, view)
                    and [intent['id'], origin.boot, origin.generation, None] in view.get('reviewed', [])):
                self._save_stop_report(intent, dict(previous, confirmed=True, record_state='reviewed'), status, acquired_at)
                return True
            record = status.get('stop_record')
            if (not isinstance(record, dict) or record.get('stop_id') != intent['id']
                    or 'source' not in record or record['source'] is not None
                    or not isinstance(record.get('boot'), str) or not ID.fullmatch(record['boot'])
                    or record.get('state') not in ('pending', 'confirmed', 'retired')):
                return False
            generation = record.get('generation')
            if (generation is not None and (type(generation) is not int or generation < 1)
                    or previous.get('received') and (origin.boot != record['boot']
                        or generation is not None and origin.generation != generation)):
                return False
            canonical = [record['stop_id'], record['boot'], generation, None]
            generation = origin.generation if generation is None else generation
            confirmed = (record['state'] != 'pending' and can_resolve_receipts(status, view)
                         and canonical in view.get('proven', [])
                         and (record['state'] == 'retired' or record.get('ipc_boot') == view['ipc_boot']))
            report = dict(NO_STOP_RECEIPT, received=True, confirmed=confirmed, boot=record['boot'],
                          stop_id=record['stop_id'], generation=generation,
                          record_state=record['state'])
            if canonical[2] is None:
                report['receipt'] = canonical
            if previous.get('boot') == record['boot']:
                report['halt_attempted'] = previous['halt_attempted']
            self._save_stop_report(intent, report, status, acquired_at)
            return True
        retired = legacy_retirement(status, intent['id'])
        if (retired is not None and previous.get('received') and origin.boot == retired.boot
                and previous.get('stop_lifecycle_version') != 1 and not previous.get('record_state')):
            report = dict(previous, boot=origin.boot, generation=origin.generation, confirmed=True)
            self._save_stop_report(intent, report, status, acquired_at, retired=True)
            return True
        report = status.get('requested_stop') or status.get('stop')
        try:
            self._check_stop_receipt(report, intent)
        except ValueError:
            return False
        if report['boot'] != status.get('boot') or report['generation'] > status['stop_generation']:
            return False
        witnessed = intent['report']
        if witnessed.get('boot') == report['boot'] and not _same_stop(witnessed, report):
            return False
        if (status.get('stop_receipt_lookup') is True and 'requested_stop' not in status
                and any(report[key] != witnessed.get(key) for key in ('boot', 'generation'))):
            # A module can independently choose the same ID. Verify the console namespace first.
            return False
        verified = self._verify_stop_report(status, report)
        if not verified['confirmed'] and report != status.get('stop'):
            return False
        self._save_stop_report(intent, verified, status, feedback_clock() if acquired_at is None else acquired_at)
        return True

    def _reconnect_stop(self):
        intent = self._pending_stop()
        if intent is None:
            return self.status()
        try:
            status, acquired_at = self._read_stop_status(intent)
        except OSError as exc:
            raise ValueError(self.line_link.failure_message()) from exc
        if not self._observe_stop_status(intent, status, acquired_at=acquired_at) and self._pending_stop() is not None:
            raise ValueError('The IPC answered. Waiting for the matching Stop receipt.')
        return self.status()

    def stop(self, context=None, *, trigger_code=None):
        context = context or {}
        key = context.get('stop_id')
        with self.stop_lock:
            pending = self._pending_stop()
            if not pending or key and pending['request'] != key:
                self.stop_primary_failure = None
                job = self.cached.get('executor_job') or self.manual or {}
                ident = key if isinstance(key, str) and ID.fullmatch(key) else uuid4().hex
                intent = dict(
                    id=ident, request=key, boot=self.cached.get('executor_boot'),
                    run_id=context.get('run_id'), job_id=context.get('job_id') or job.get('job_id') or job.get('id'),
                    report=dict(NO_STOP_RECEIPT))
                if trigger_code is not None:
                    intent['trigger_code'] = trigger_code
                pending = self._publish_stop(intent)
        return self._deliver_stop(pending)

    def prepare_bluetooth_speed(self, current_enrollment, *, recovery_id=None):
        local_stop = self.bluetooth_stop_epoch
        link_failure = self.poll_failed_at
        identity = self.pulse()
        generation = self.cached.get('stop_generation')
        device = self.device_identity

        def check_stop():
            if (local_stop != self.bluetooth_stop_epoch or link_failure != self.poll_failed_at
                    or self._pending_stop() or self._remote_pending()
                    or self.cached.get('stop_generation') != generation or self.device_identity != device):
                raise ValueError('Stop or a link change cancelled the unsent Bluetooth write.')

        def begin(details):
            check_stop()
            if self.manual or self.journal_fault or self.storage_check:
                raise ValueError('Complete the retained Operator check before Bluetooth speed maintenance.')
            present = self.request('status')
            nonce = present.get('control_approval_nonce')
            if (present.get('dev_ack_reset') is not True or not isinstance(nonce, str)
                    or present.get('session') != identity['session'] or present['stop_generation'] != generation
                    or (present['boot'], present['device'].get('connection_id')) != device):
                raise ValueError('Check the IPC connection. Select Sign in before you set the speed.')
            if recovery_id is not None and present.get('bluetooth_recovery_id') != recovery_id:
                raise ValueError('Review the current Bluetooth speed recovery request.')
            ident = dict(identity, request_id=recovery_id if recovery_id is not None else uuid4().hex)
            phase = 'recover' if recovery_id is not None else 'begin'
            proof = 'bluetooth_speed_recovery' if recovery_id is not None else 'bluetooth_speed'
            reviewed = dict(ident, **details, phase=phase, stop_generation=generation, connection_id=device[1])
            reviewed['browser_approval'] = operator_approval.seal(
                self.approval_key, reviewed, nonce, current_enrollment(), operation=proof)
            expires = feedback_clock() + WINDOW_S
            check_stop()
            self.request('bluetooth_speed', reviewed)
            if recovery_id is not None:
                return

            def go():
                check_stop()
                current_enrollment()
                self.request('bluetooth_speed', dict(ident, phase='go'))
                current_enrollment()
                check_stop()
                if feedback_clock() >= expires:
                    raise ValueError('The Bluetooth maintenance window expired.')

            def finish(read_back):
                self.request('bluetooth_speed', dict(ident, phase='finish', read_back=read_back))

            return go, finish

        return begin

    def pulse(self):
        with self.lock:
            if self.sampled <= self.poll_failed_at:
                raise ValueError(self.line_link.failure_message())
            if (self.identity is None or self.cached.get('controller_lease_remaining_s', 0)
                    <= feedback_clock() - self.sampled):
                raise ValueError('The executor control lease is unavailable.')
            return dict(self.identity)

    def robot_job_snapshot(self, ident):
        if not self.robot_client or not isinstance(ident, str) or not ID.fullmatch(ident):
            raise ValueError('Choose a valid job ID.')
        snapshot = self._call_ipc(self.robot_client.request, 'status?job_id=' + ident)
        job = snapshot['job']
        if not job or job['job_id'] != ident:
            raise ValueError('Choose a valid job ID.')
        if job['result'].get('teaching_action') in SUPERVISED_TEACHING:
            self._finish_teacher_supervision(job)
        return snapshot

    def robot_job(self, operation, body, *, job_type='robot_step'):
        ident = body.get('job_id', body.get('request_id'))
        if operation == 'heartbeat':
            with self.teacher_lock:
                supervision = self.teacher_supervision
                lease = self.robot_lease
                if (supervision and lease and ident == supervision['job_id']
                        and lease['lease_id'] == supervision['lease_id']):
                    now = monotonic()
                    if now >= supervision['deadline']:
                        raise ValueError('Teaching supervision ended. Check the robot.')
                    supervision['deadline'] = now + TEACHER_HEARTBEAT_TIMEOUT
                    return {'ok': True}
            operation = 'status'
        if operation == 'status':
            result = self.robot_job_snapshot(ident)['job']
        else:
            if not self.robot_client or not isinstance(ident, str) or not ID.fullmatch(ident):
                raise ValueError('Choose a valid job ID.')
            state = self.status()
            lease = self.robot_lease
            if (not state['robot_step_available'] or not lease or lease['boot'] != state['executor_boot']
                    or state.get('armed_for') != ROBOT_OWNER):
                raise ValueError('Arm explicitly and refresh the Stop generation before submitting.')
            payload = dict(job_id=ident, lease_id=lease['lease_id'], stop_generation=state['stop_generation'])
            if operation == 'reply':
                if job_type == 'robot_calibration':
                    job = self._call_ipc(self.robot_client.request, 'status?job_id=' + ident)['job'] or {}
                    prompt = job.get('pending') or {}
                    if ('calibration_action' not in job.get('result', {})
                            or type(body.get('request_id')) is not int or body['request_id'] != prompt.get('id')):
                        raise ValueError('Reply to the current Calibration request.')
                    body = dict(body, prompt=prompt)
                payload.update(prompt=body.get('prompt'), value=body.get('value'))
                return self.request('reply', payload, client=self.robot_client.request)
            if job_type in ('robot_calibration', *TOOL_JOBS):
                body = dict(body, station=(state.get('module_attestation') or {}).get('station'))
            else:
                self._reviewed(body, self.pulse())
                if (body['stop_generation'] != state['stop_generation']
                        or body.get('module_lease_id') != state.get('module_lease_id')):
                    raise ValueError('The module owner or lease changed. Confirm and Arm again.')
            fields = ('station', 'axis', 'increment')
            if job_type == 'robot_pick_place':
                health = state.get('executor_health') or {}
                if health.get('job_types', {}).get(job_type) != 1:
                    raise ValueError('The IPC does not support managed Pick/place.')
                fields = PICK_PLACE_FIELDS
            if job_type == 'robot_teaching':
                if (state.get('executor_health') or {}).get('job_types', {}).get(job_type) != 1:
                    raise ValueError('The IPC does not support Teaching jobs.')
                fields = ('action', 'station', *TEACHING_FIELDS.get(body.get('action'), ()))
            if job_type == 'robot_calibration':
                fields = JOB_FIELDS
            if job_type in TOOL_JOBS:
                fields = ('station', 'project', 'command', 'parent') if job_type == 'robot_mcu' else (
                    'station', 'project', 'action', 'item_state')
            payload.update(type=job_type, version=1, params={key: body[key] for key in fields if key in body}
                           if job_type in ('robot_teaching', 'robot_calibration', *TOOL_JOBS) else
                           {key: body.get(key) for key in fields})
            result = self.request('submit', payload, client=self.robot_client.request)
        evidence = result['result']
        state = result['state']
        state = {'accepted': 'running', 'refused': 'failed', 'stopped': 'interrupted'}.get(state, state)
        if state == 'done' and result['outcome'] != 'succeeded':
            state = 'interrupted' if result['outcome'] in ('stopped', 'unknown') else 'failed'
        if evidence.get('tool_job') in TOOL_JOBS:
            return dict(id=ident, state=state, result=evidence, error=result.get('error') or evidence.get('reason'))
        if 'calibration_action' in evidence:
            action = evidence['calibration_action']
            return dict(id=ident, state=state, module='calibration', auto_action=None if action == 'manual' else action,
                        result=evidence, error=result.get('error') or evidence.get('reason'),
                        **{key: result[key] for key in ('pending', 'created', 'finished', 'events', 'auto_scene') if key in result})
        if job_type == 'robot_teaching' or 'teaching_action' in evidence:
            action = evidence.get('teaching_action', body.get('action'))
            manual = evidence.get('manual')
            if manual is not None:
                manual = dict(manual, prompt=result.get('pending'))
            return dict(id=ident, state=state, module='teaching', auto_action=action, result=evidence,
                        pending=result.get('pending'), manual=manual, error=result.get('error') or evidence.get('reason'))
        if 'manual_pick_place' in evidence:
            manual = dict(evidence['manual_pick_place'], prompt=result.get('pending'))
        else:
            manual = dict(evidence, operation='STEP', prompt=result.get('pending'))
            if result.get('pending'):
                manual['stage'] = 'awaiting_plan'
        return dict(id=ident, state=state, manual=manual, error=result.get('error') or evidence.get('reason'))

    def _begin_teacher_supervision(self, body):
        supervision = dict(job_id=body['job_id'], lease_id=body['lease_id'],
                           deadline=monotonic() + TEACHER_HEARTBEAT_TIMEOUT)
        with self.teacher_lock:
            previous = self.teacher_supervision
            if previous and previous['lease_id'] == supervision['lease_id']:
                raise ValueError('Check the previous Teaching motion before you start a new motion.')
            self.teacher_supervision = supervision
        self._watch_teacher(supervision)
        return supervision

    def _watch_teacher(self, supervision):
        with self.teacher_lock:
            if self.teacher_supervision is not supervision or self.closing.is_set():
                return
            remaining = supervision['deadline'] - monotonic()
            if remaining > 0:
                timer = Timer(remaining, self._watch_teacher, args=(supervision,))
                timer.daemon = True
                timer.start()
                return
            supervision['stop_started'] = True
        self.stop({'job_id': supervision['job_id']}, trigger_code='dev_teaching_lost')

    def _finish_teacher_supervision(self, job):
        if job['state'] in ('done', 'failed', 'refused', 'stopped', 'interrupted'):
            with self.teacher_lock:
                supervision = self.teacher_supervision
                if (supervision and supervision['job_id'] == job['job_id']
                        and monotonic() < supervision['deadline']):
                    self.teacher_supervision = None

    def _renew_robot_lease(self, lease):
        with self.teacher_lock:
            supervision = self.teacher_supervision
            if (supervision and supervision['lease_id'] == lease['lease_id']
                    and monotonic() >= supervision['deadline']):
                return
        self._call_ipc(self.robot_client.request, 'heartbeat',
                       dict(lease_id=lease['lease_id'], sequence=self.heartbeat_sequence))

    def tool_capability(self, job_type):
        state = self.status()
        current = state.get('executor_job') or {}
        prompt = current.get('pending') or {}
        parent = (dict(job_id=current['job_id'], prompt=prompt)
                  if job_type == 'robot_mcu' and prompt.get('phase') in ('grip', 'release') else None)
        last = pending = None
        if self.robot_client and state.get('executor_reachable'):
            try:
                jobs = self._call_ipc(self.robot_client.request, 'jobs')['jobs']
                pending = next((job['job_id'] for job in jobs if job['result'].get('tool_job') == 'robot_mcu'
                                and job['state'] in PENDING_STATES), None)
                name = TOOL_JOBS[job_type]
                last = next((dict(job['result'][name], job_id=job['job_id'], job_state=job['state'])
                             for job in jobs if job['result'].get(name)), None)
            except (OSError, ValueError):
                return dict(available=False, cached_only=True, detail='The IPC tool status is unavailable.')
        available = bool(state['robot_step_available'] and state.get('armed_for') == ROBOT_OWNER
                         and not state.get('recovery_required') and not state.get('stop_unconfirmed')
                         and state['executor_health']['job_types'].get(job_type) == 1
                         and not pending and (not current or parent))
        return dict(available=available, read_available=available, write_available=available,
                    parent=parent, last_known=last, cached_only=True, pending=pending,
                    confirmation_detail='Wait for the MCU reply.' if pending else '',
                    detail='' if available else 'Check IPC status and Arm before you start a tool job.')

    def request(self, operation, body=None, *, client=None):
        if operation == 'stop':
            return self.stop(body)
        if self.bluetooth and (operation in ('connect', 'arm')
                               or operation == 'wired_speed' and body.get('command') == 'set_speed'):
            with self.bluetooth.wired_control():
                return self._request(operation, body, client=client)
        return self._request(operation, body, client=client)

    def _request(self, operation, body, *, client=None):
        if operation in ('arm', 'submit', 'reply') or operation == 'low_battery_override' and body.get('enabled') is True:
            if not self.cached.get('executor_control_compatible'):
                raise ValueError('The IPC does not support control snapshots. Control is read-only.')
            self.pulse()
            if operation in ('submit', 'reply'):
                elapsed = feedback_clock() - self.sampled
                confirmation = self.cached.get('arm_confirmation_remaining_s')
                if self.cached['lease_remaining_s'] <= elapsed or confirmation is not None and confirmation <= elapsed:
                    raise ValueError('The IPC lease or Arm confirmation expired.')
            ipc_checks_key = (operation == 'submit' and body.get('type') == 'station_visit'
                              and client is None and self.cached.get('executor_health', {}).get('resume_admission') is True)
            if operation in ('arm', 'submit') and not ipc_checks_key and self.cached.get('executor_staff_stop_ready') is False:
                raise ValueError('Managed travel requires a working staffed Stop approval key.')
            if self._pending_stop() or self._remote_pending():
                raise ValueError('Stop is unconfirmed. Verify a safe halt before arming or submitting.')
            with self.manual_lock:
                if not self.journal_fault:
                    self._verify_manual_history()
                    if self.journal_fault:
                        self.stop(trigger_code='evidence_failure')
            if self.journal_fault or self.storage_check:
                raise ValueError(self.journal_fault or self.storage_check)
            if self.manual and self.manual.get('doubt'):
                raise ValueError('Complete the operator check for the retained station visit.')
        supervision = None
        if (operation == 'submit' and body.get('type') == 'robot_teaching'
                and body['params'].get('action') in SUPERVISED_TEACHING):
            supervision = self._begin_teacher_supervision(body)
        try:
            state = self._call_ipc(client or self.client, operation, body)
        except AdmissionRefused as exc:
            if supervision is not None and exc.job_id == supervision['job_id']:
                with self.teacher_lock:
                    if self.teacher_supervision is supervision and not supervision.get('stop_started'):
                        self.teacher_supervision = None
            raise
        if supervision is not None:
            _validate_job_evidence(state)
            _validate_reply_identity(operation, body, state)
            self._finish_teacher_supervision(state)
        if (operation == 'operator_check' and self.storage_check and body.get('run_id')
                and self._decision_applied(state, body)):
            self._clear_storage_check()
        return state

    def _call_ipc(self, call, *args, **kwargs):
        # A lost radio packet makes one read fail. The link is lost when the repeated read also fails.
        for last in (call is not self.client or args[0] not in ('health', 'heartbeat', 'status'), True):
            try:
                return call(*args, **kwargs)
            except OSError:
                if last:
                    self._poll_failed()
                    raise

    def _lookup_remote_stop(self, status, acquired_at):
        current = status.get('stop')
        stop_id = (current or {}).get('stop_id')
        if (status.get('stop_receipt_lookup') is not True
                or not (stop_proof_compatible(status) or legacy_stop_history(status))
                or not isinstance(stop_id, str) or not ID.fullmatch(stop_id)):
            return status, acquired_at, None

        lookup_at = feedback_clock()
        try:
            looked_up = self._call_ipc(self.client, 'status', {'stop_id': stop_id})
        except StopEvidenceError as exc:
            looked_up = exc.status
        except (OSError, ValueError):
            # A link failure fences the sample in _apply. Save only the warning.
            if legacy_stop_history(status):
                self._retain_v1_lifecycle(status, stop_lifecycle(status), None)
            return status, acquired_at, None
        if (looked_up['boot'] != status['boot'] or looked_up['stop_generation'] < status['stop_generation']
                or any((looked_up.get('stop') or {}).get(key) != current[key]
                       for key in ('stop_id', 'boot', 'generation'))):
            return status, acquired_at, None
        return looked_up, lookup_at, stop_id

    def _retain_legacy_receipt(self, status, stop_lookup):
        ticket = status.get('stop')
        requested = status.get('requested_stop')
        if (stop_lookup and requested and requested.get('stop_id') == stop_lookup
                and requested.get('boot') == status['boot'] and clear_stop_status(status)
                and status.get('arming') is not True and corroborate_stop_resolution(status, requested)):
            # A legacy IPC supplies group proof only on the earlier native ID's own lookup.
            self._update_receipts((), [StopReceipt(stop_lookup, status['boot'], None, None)])
        if ticket is None:
            retired = legacy_retirement(status, stop_lookup)
            if retired is not None:
                self._update_receipts((), [retired])
            return
        current = StopReceipt.parse([ticket['stop_id'], ticket['boot'], ticket['generation'], None])
        unknown = current._replace(source=UNKNOWN_STOP_SOURCE)
        confirmed = (status.get('position_lost') is False and status.get('arming') is not True
                     and stop_corroborated(status, ticket))
        if (stop_lookup == current.stop_id and status['boot'] == current.boot
                and status.get('requested_stop') == ticket):
            # Legacy IPC retirement proves the origin and source. It has no generation.
            origin = status.get('stop_receipt_identity',
                                dict(stop_id=current.stop_id, boot=current.boot, source=None))
            if (isinstance(origin, dict) and isinstance(origin.get('boot'), str)
                    and LEGACY_EXECUTOR_BOOT.fullmatch(origin['boot'])
                    and origin == dict(stop_id=current.stop_id, boot=origin['boot'], source=None)):
                native = StopReceipt(current.stop_id, origin['boot'], None, None)
                if confirmed:
                    self._update_receipts((), [unknown, native])
                else:
                    self._update_receipts([native], [unknown])
                return
        if confirmed:
            self._update_receipts((), [unknown])
        else:
            delivery = (self.stop_intent or {}).get('report', {})
            if (current._replace(generation=None) in (self.unresolved or ())
                    and all(delivery.get(key) == ticket[key] for key in ('stop_id', 'boot', 'generation'))):
                return
            self._update_receipts([unknown])

    def _retain_v1_lifecycle(self, status, view, stop_lookup):
        # Panel confirmation moves identities from pending to proven on V1.
        # Keep them as history until the IPC supplies V3 proof or retirement.
        ticket = status['stop']
        current = StopReceipt.parse([ticket['stop_id'], ticket['boot'], ticket['generation'], None])
        unknown = current._replace(source=UNKNOWN_STOP_SOURCE)
        pending = receipt_set(view['pending']) if view is not None else frozenset()
        if stop_lookup == current.stop_id:
            if view is not None:
                pending |= {r for r in receipt_set(view.get('proven', [])) if r[:3] == current[:3]}
            if status.get('requested_stop') == ticket:
                record = status.get('stop_record')
                if (isinstance(record, dict) and record.get('stop_id') == stop_lookup
                        and 'source' in record and record['source'] is None and 'generation' in record
                        and record.get('state') in ('pending', 'confirmed', 'retired')
                        and status.get('stop_receipt_identity') == dict(stop_id=stop_lookup, boot=record.get('boot'), source=None)):
                    current = StopReceipt.parse([stop_lookup, record.get('boot'), record['generation'], None])
                elif record is None and isinstance(origin := status.get('stop_receipt_identity'), dict):
                    # A service restart replaces the ticket. Only the original receipt can retire.
                    boot = origin.get('boot')
                    if (isinstance(boot, str) and LEGACY_EXECUTOR_BOOT.fullmatch(boot) and boot != current.boot
                            and origin == dict(stop_id=stop_lookup, boot=boot, source=None)):
                        candidates = pending | (self.unresolved or frozenset())
                        if view is not None:
                            candidates |= receipt_set(view.get('proven', []))
                        originals = {r for r in candidates if r.stop_id == stop_lookup
                                     and r.boot == boot and r.source is None}
                        if originals:
                            self._update_receipts(pending | originals, [unknown])
                            return
                pending |= {current}
        if any(r[:3] == current[:3] for r in pending):
            self._update_receipts(pending, [unknown])
        else:
            self._update_receipts(pending | {unknown})

    def _retain_remote_stop(self, status, stop_lookup, health):
        receipt = status.get('stop')
        retained = self.remote_stop_pending
        view = stop_lifecycle(status)
        if view is not None or health.get('stop_lifecycle_version') == 1:
            unproven = receipt is not None and not stop_corroborated(status, receipt)
            if unproven and legacy_stop_history(status):
                self._retain_v1_lifecycle(status, view, stop_lookup)
            elif view is not None:
                resolved = set(receipt_set(view.get('reviewed', [])))
                if can_resolve_receipts(status, view):
                    resolved.update(receipt_set(view.get('proven', [])))
                    # Only a direct lookup supplies both lists. Absence cannot prove a Stop.
                    if (stop_lookup and status.get('stop_receipt_lookup') is True and not self._pending_stop()
                            and status.get('position_lost') is False
                            and view.get('known', False) is False and view.get('proven') == [] and view.get('reviewed') == []
                            and (receipt or {}).get('stop_id') != stop_lookup
                            and not {'requested_stop', 'stop_record', 'stop_receipt_identity', 'retired_stop',
                                     'stop_resolution'}.intersection(status)):
                        resolved.update(r for r in self.unresolved or ()
                                        if r.stop_id == stop_lookup and r.boot not in (status['boot'], view['ipc_boot']))
                self._update_receipts(receipt_set(view['pending']), resolved)
            if view is None or view['unconfirmed'] or view['pending'] or unproven:
                self.remote_stop_pending = receipt or retained or {'confirmed': False}
            else:
                self.remote_stop_pending = None
            if unproven:
                receipt = dict(receipt, confirmed=False)
            return receipt
        if receipt and legacy_stop_history(status):
            # Persist the original identity across a console restart. V1 cannot
            # satisfy stop_corroborated or clear_stop_status.
            self._retain_legacy_receipt(status, stop_lookup)
            self.remote_stop_pending = dict(receipt, confirmed=False)
            return self.remote_stop_pending
        if status.get('stop_receipt_lookup') is True and stop_proof_compatible(status):
            self._retain_legacy_receipt(status, stop_lookup)
            self.remote_stop_pending = None
        elif receipt:
            different_boot = retained is not None and retained.get('boot') != receipt['boot']
            if stop_corroborated(status, receipt):
                if not different_boot and status.get('position_lost') is not True:
                    self.remote_stop_pending = None
            elif (different_boot and retained.get('stop_id') != receipt['stop_id']
                  and (status.get('position_lost') or status.get('recovery_required'))):
                receipt = dict(receipt, confirmed=False)
            else:
                self.remote_stop_pending = receipt = dict(receipt, confirmed=False)
        return receipt

    def _resolve_receipts(self, status):
        """Read only outstanding IDs. Each reply must prove the original receipt in a current sample."""
        if status.get('stop_receipt_lookup') is not True:
            return
        lifecycle = stop_lifecycle(status)
        for ident in sorted({r.stop_id for r in self.unresolved or ()
                             if lifecycle is not None or r.source is None}):
            if lifecycle is not None:
                if not can_resolve_receipts(status, lifecycle) and not lifecycle.get('has_reviews'):
                    break
            elif not clear_stop_status(status) or status.get('arming') is True:
                break
            acquired_at = feedback_clock()
            try:
                reply = self._call_ipc(self.client, 'status', {'stop_id': ident})
            except StopEvidenceError as exc:
                reply = exc.status
            if reply['boot'] != status['boot']:
                raise OSError('The executor boot changed during Stop verification.')
            if self._apply(reply, acquired_at=acquired_at, stop_lookup=ident) is None:
                break
            status = reply

    def _loop(self):
        while not self.closing.is_set():
            started = monotonic()
            acquired_at = feedback_clock()
            interval = HEARTBEAT_S
            stop = self._pending_stop()
            delivery = self.stop_observation
            receipt = delivery[1] if stop and delivery and delivery[0] == stop.get('revision') else None
            if stop and not (receipt or {}).get('received'):
                receipt = stop['report']
            waiting_for_stop = stop and (receipt is None or not receipt['received'])
            try:
                if waiting_for_stop:
                    raise OSError('Stop delivery is unconfirmed.')
                meta = self._call_ipc(self.client, 'health')
                if self.job_gateway and meta.get('gateway_enabled') is not True:
                    raise ValueError('The IPC HTTPS gateway is not ready.')
                interval = heartbeat_interval(meta.get('heartbeat_s'), meta.get('lease_s'))
                identity = None
                if (not self.journal_fault and meta['protocol'] == PROTOCOL and meta['job_types'].get('station_visit') == 1
                        and meta.get('operator_snapshots') is True and stop_proof_compatible(meta) and
                        (meta.get('stop_lifecycle_version') == 1 or receipt is None
                         or receipt.get('boot', meta['boot']) == meta['boot'])):
                    binding = dict(boot=meta['boot'], session=self.session, protocol=PROTOCOL)
                    self.heartbeat_sequence += 1
                    try:
                        heartbeat = dict(binding, sequence=self.heartbeat_sequence, stop_proof_version=STOP_PROOF_VERSION)
                        latest = self.cached.get('executor_manual_job_id')
                        if meta.get('resume_admission') is True and latest in (self.manual_marker or {}).get('archives', {}):
                            heartbeat['acknowledged_manual_visit'] = latest
                        if self.approval_key is not None and meta.get('staff_stop_key_check') is True:
                            heartbeat['staff_stop_key_proof'] = operator_approval.sign_staff_stop_challenge(
                                self.approval_key, heartbeat)
                        lease = self._call_ipc(self.client, 'heartbeat', heartbeat)
                        if lease.get('boot') != binding['boot']:
                            raise OSError('The executor boot changed while establishing the lease.')
                        if lease['lease_valid']:
                            identity = binding
                    except ValueError:
                        # A retiring controller's lease still fences this session.
                        pass
                acquired_at = feedback_clock()
                if meta['protocol'] == 1:
                    read_legacy = getattr(self.client, 'read_legacy_status', None)
                    status = (self._call_ipc(read_legacy, meta['boot']) if read_legacy else
                              legacy_display_status(self._call_ipc(self.client, 'status'), meta['boot']))
                else:
                    try:
                        status = self._call_ipc(self.client, 'status')
                    except StopEvidenceError as exc:
                        status = exc.status
                if status.get('boot') != meta['boot']:
                    raise OSError('The executor boot changed while sampling status.')
                stop_lookup = None
                if meta['protocol'] == PROTOCOL:
                    if (stop and status.get('stop_receipt_lookup') is True
                            and (meta.get('stop_lifecycle_version') == 1 or status.get('stop') is None
                                 or clear_stop_status(status) or 'legacy_origin' in stop)):
                        looked_up, lookup_at = self._read_stop_status(stop, status, acquired_at)
                        if (looked_up['boot'] == meta['boot']
                                and looked_up['stop_generation'] >= status['stop_generation']):
                            status, acquired_at, stop_lookup = looked_up, lookup_at, stop['id']
                    elif not stop and (meta.get('stop_lifecycle_version') != 1 or legacy_stop_history(status)):
                        status, acquired_at, stop_lookup = self._lookup_remote_stop(status, acquired_at)
                applied = self._apply(status, identity, meta, acquired_at=acquired_at, stop_lookup=stop_lookup)
                intent = stop or self.stop_intent
                if applied is not None and intent:
                    self._observe_stop_status(intent, status, acquired_at=acquired_at)
                if applied is not None and applied['executor_control_compatible']:
                    self._resolve_receipts(status)
                    with self.manual_lock:
                        status = self._sync_storage_check(status, identity)
                        self._retain_panel_visit(status)
                        self._refresh_manual(status)
                        pending = status.get('panel_request')
                        if pending and pending.get('id') != self.last_panel_id:
                            self.last_panel_id = pending['id']
                            try:
                                self._panel_answer(status)
                            except ValueError:
                                # A refusal consumes this attempt. Never retry after a fault clears.
                                pass
                    lease = self.robot_lease
                    if (lease and status.get('owner') == ROBOT_OWNER and status['boot'] == lease['boot']
                            and (applied['robot_step_available'] or applied['loop_available'])):
                        try:
                            self._renew_robot_lease(lease)
                        except (OSError, ValueError):
                            pass
                    self._refresh_loop(status)
            except JobEvidenceError as exc:
                with self.manual_lock:
                    if self.manual and not self.manual.get('doubt'):
                        try:
                            self._manual_hold(self.manual, str(exc))
                        except OSError:
                            # The write failure already requested Stop and retained the check.
                            pass
            except (OSError, ValueError):
                if acquired_at > self.poll_failed_at and (not waiting_for_stop or self._pending_stop() is stop):
                    self._poll_failed()
            with self.lock:
                reachable = self.sampled > self.poll_failed_at and self.cached.get('executor_reachable')
            self.line_link.sample(reachable, monotonic())
            self.closing.wait(max(0, interval - (monotonic()-started)))

    def _poll_failed(self):
        # A failed priority route must not wait for a snapshot or journal write before fallback.
        with self.stop_lock:
            self.poll_failed_at = feedback_clock()

    def _apply(self, status, identity=None, meta=None, *, acquired_at=None, stop_lookup=None):
        boot = status.get('boot')
        if not boot:
            raise ValueError('The IPC snapshot has no boot ID.')
        track_acquisition = acquired_at is not None
        acquired_at = feedback_clock() if acquired_at is None else acquired_at
        missing_manual = False
        with self.stop_boot_lock, self.lock:
            same_boot = self.stop_boot == boot
            if acquired_at <= self.poll_failed_at or (not same_boot and (
                    meta is None or meta.get('boot') != boot or boot in self.retired_boots
                    or self.stop_boot is not None and acquired_at < self.feedback_sampled)):
                return None if track_acquisition else self.status()
            health = self.cached.get('executor_health', {}) if meta is None else meta
            complete = health.get('protocol') == PROTOCOL and health.get('operator_snapshots') is True
            if same_boot and self.snapshot_seq and not complete:
                raise ValueError('The IPC snapshot capability changed.')
            if complete:
                if (('requested_stop' in status or 'stop_resolution' in status) and
                        (not stop_lookup or (status.get('requested_stop') or {}).get('stop_id') != stop_lookup)):
                    return None if track_acquisition else self.status()
                validate_operator_snapshot(status)
                if health.get('gateway_enabled') is True and 'owner' not in status:
                    raise ValueError('The IPC snapshot has no owner field.')
            elif acquired_at < self.feedback_sampled:
                return None if track_acquisition else self.status()
            link_lost = self.sampled <= self.poll_failed_at
            # A command reply cannot restore control after link loss.
            if complete and link_lost and meta is None:
                return None if track_acquisition else self.status()
            if complete and same_boot and status['snapshot_seq'] <= self.snapshot_seq:
                self._merge_feedback(status, acquired_at)
                return None if track_acquisition else self.status()
            compatible = (complete and stop_proof_compatible(health) and stop_proof_compatible(status)
                          and (health.get('stop_lifecycle_version') != 1 or stop_lifecycle(status) is not None))
            if not same_boot and self.stop_boot is not None:
                self.retired_boots.add(self.stop_boot)
                self.robot_lease = None
            self.stop_boot = boot
            self.snapshot_seq = status['snapshot_seq'] if complete else 0
            manual_id = status.get('latest_manual_job_id')
            archives = (self.manual_marker or {}).get('archives', {})
            if (not self.journal_fault and manual_id and not self.manual
                    and manual_id in archives  # The IPC starts visits too: its screen and Release Pause.
                    and not (self.manual_history_directory / f'{manual_id}.json').is_file()):
                self.journal_fault = f'{self.manual_path.name} is missing. Check the saved records.'
                missing_manual = True
            if meta is not None:
                self.identity = identity
            history = {key: self.cached.get(key, []) for key in ('recent_jobs', 'recent_raw', 'raw_settings')
                       if self.job_gateway and same_boot}
            cached = dict(executor_health=health, **history)
            if not compatible or self.identity and self.identity['session'] != status.get('session'):
                self.identity = None
            elapsed = feedback_clock() - acquired_at
            device = status['device']
            age = device.get('status_age_s')
            fresh = (device.get('connected') and not device.get('stale')
                     and age is not None and 0 <= age and age + elapsed < RECIPE_STALE_S)
            lease = status.get('lease_remaining_s', 0)
            confirmation = status.get('arm_confirmation_remaining_s')
            list_running = bool(status.get('transfer_progress') and status.get('active_job_id'))
            module_owner = status.get('owner') not in (None, 'agv-page')
            valid_grant = (compatible and fresh and lease > elapsed
                           and (module_owner or status.get('controller_lease_remaining_s', 0) > elapsed)
                           and (confirmation is None or confirmation > elapsed or list_running)
                           and (not module_owner or status.get('module_lease_id') and confirmation is not None))
            panel = status.get('panel') or {}
            cached.update(stop_latched=status.get('stop') is not None,
                          panel={k: panel[k] for k in ('action', 'reason') if k in panel},
                          **{k: deepcopy(status.get(k)) if compatible else None
                             for k in ('hand_remote', 'display_pattern', 'homing')})
            status = self._retain_staffed_stop(status)
            receipt = self._retain_remote_stop(status, stop_lookup, health)
            arm_known = valid_grant if status['armed'] else not status.get('arming') and device.get('armed') is False
            if receipt is None and not (compatible and fresh and arm_known):
                receipt = self.remote_stop_pending
                if same_boot and link_lost and self.cached.get('executor_stop'):
                    receipt = self.remote_stop_pending = dict(self.cached['executor_stop'], confirmed=False)
            if complete:
                self._recheck_stop(status)
            staff = bool(compatible and receipt and receipt == status.get('stop') and not receipt['confirmed']
                         and status.get('staff_stop_approval_nonce')
                         and device.get('armed') is False)
            cached.update(executor_stop=receipt, staff_stop_available=staff,
                          staff_stop_ticket=dict(stop_id=receipt['stop_id'], generation=receipt['generation'])
                          if staff else None,
                          **{key: deepcopy(status.get(key)) for key in (
                              'operator_check', 'recovery_required', 'evidence_faults', 'position_lost',
                              'stop_generation', 'controller_lease_remaining_s', 'lease_remaining_s',
                              'heartbeat_age_s', 'arm_confirmation_remaining_s')})
            self.read_only_native_arm = bool(not compatible and (
                device.get('armed') is True or health.get('protocol') == 1 and status['armed']))
            cached.update(armed=(compatible and valid_grant and status['armed']) or self.read_only_native_arm,
                               arming=compatible and status.get('arming', False),
                               low_battery_override_remaining_s=status.get('low_battery_override_remaining_s', 0)
                               if compatible else 0)
            if self.job_gateway:
                cached.update(**{key: deepcopy(status.get(key)) for key in (
                    'owner', 'armed_for', 'module_lease_id', 'module_attestation', 'module_attestation_expired')})
            staff_ready = (bool(compatible and self.identity and status.get('session') == self.identity['session']
                                and health.get('staff_stop_key_check') is True and status.get('staff_stop_ready') is True)
                           if status.get('wired_link_managed') is True else None)
            cached.update(
                low_battery_review_id=operator_approval.review_id(status.get('low_battery_approval_nonce')),
                executor_boot=boot,
                executor_control_compatible=compatible,
                executor_stop_proof_version=status.get('stop_proof_version') if compatible else None,
                executor_staff_stop_key_check=True,
                executor_staff_stop_ready=staff_ready,
                raw_settings_active=status.get('raw_settings_active', False),
                raw_review_pending=status.get('raw_review_pending', False),
                dev_holds=status.get('dev_holds'),
                tank_permit=status.get('tank_permit'), transfer_progress=status.get('transfer_progress'), list_running=list_running,
                beep_muted=status.get("beep_muted"), stop_limits=status.get("stop_limits"), arm_force=status.get("arm_force"), arm_joints=status.get("arm_joints"),
                arm_payload=status.get("arm_payload"),
                dev_review=status.get("dev_review"), dev_mode=status.get("dev_mode"), plc_reading=status.get("plc_reading"),
                dev_ack_reset=compatible and status.get('dev_ack_reset') is True,
                dev_clear_stop=compatible and status.get('dev_clear_stop') is True,
                executor_session=status.get('session') if self.identity else None,
                stop_auto_confirm=status.get('stop_auto_confirm'),
                last_auto_confirm=status.get('last_auto_confirm'),
                executor_job=status['job'], latest_job_id=status.get('latest_job_id'),
                latest_work_id=status.get('latest_work_id'),
                executor_manual_job_id=manual_id,
                **{key: status.get(key) for key in (
                    'heartbeat_interval_s', 'lease_limit_s',
                    'arm_confirmation_limit_s',
                    'feedback_active_limit_s', 'feedback_idle_limit_s', 'battery_floor')},
                quality_alarm=status.get('quality_alarm'),
                recovery_ids=status.get('recovery_ids', []),
            )
            for key in ('bluetooth_maintenance_block', 'bluetooth_recovery_id'):
                if key in status:
                    cached[key] = status[key]
            if self.job_gateway:
                cached.update(job_gateway=True,
                              recent_jobs=status.get('recent_jobs', cached.get('recent_jobs', [])),
                              recent_raw=status.get('recent_raw', cached.get('recent_raw', [])),
                              raw_settings=status.get('raw_settings', cached.get('raw_settings', [])))
            self._merge_feedback(status, acquired_at, control=cached)
        if missing_manual:
            self.stop(trigger_code='evidence_failure')
        return self.status()

    def _merge_feedback(self, status, acquired_at, *, control=None):
        # Request time orders feedback. Only the control reply can renew the lease.
        if self.device_identity is None or acquired_at >= self.feedback_sampled:
            self.feedback = self._feedback_fields(status, (control or self.control)['executor_health'])
            self.feedback_sampled = acquired_at
        if control is not None:
            self.control = control
            self.sampled = acquired_at
        self.cached = self.local_status | self.feedback | self.control

    def _feedback_fields(self, status, health):
        device = dict(status['device'])
        key = status['boot'], device.get('connection_id')
        if key != self.device_identity:
            self.connection_id += 1
            self.device_identity = key
        self.sequence += 1
        station_count = (device.get('status') or {}).get('max_stations')
        if (type(station_count) is int and device.get('status_time')
                and health.get('simulated') is False):
            self.last_rs485_station_count = dict(
                value=station_count, current_station=device['status'].get('current_station'),
                observed_at=device['status_time'], source='IPC executor RS485')
        for field in ('armed', 'stop_generation', 'motion_block'):
            device.pop(field, None)
        return dict(device, wired_port='IPC executor', connection_id=self.connection_id,
                    sequence=self.sequence, executor_observed_utc=time(), battery_bms=status.get('battery_bms'),
                    feedback_age_clock='boottime' if status.get('feedback_age_clock') == 'boottime' else None,
                    ack_attribution_lost=status.get('ack_attribution_lost') is True,
                    executor_reachable=True, error=device.get('error'))

    def _motion_reason(self):
        status = self.cached
        if status.get('evidence_faults'):
            return ' '.join(status['evidence_faults'].values())
        if status.get('executor_health', {}).get('protocol') != PROTOCOL:
            return 'The executor protocol is incompatible. Cached status is read-only and local control is unavailable.'
        if not status.get('executor_control_compatible'):
            return 'The IPC does not support control snapshots. Control is read-only.'
        if self._remote_pending():
            return 'Stop unconfirmed. Verify a safe halt first.'
        if status.get('position_lost'):
            return agv.REHOME
        if status.get('executor_staff_stop_ready') is False:
            return 'The IPC needs a working staffed Stop approval key before managed travel.'
        if (self.sampled <= self.poll_failed_at or self.identity is None
                or status['controller_lease_remaining_s'] <= feedback_clock() - self.sampled):
            return 'The executor control lease is unavailable.'
        if status['recovery_required']:
            return (status.get('operator_check') or {}).get('reason', 'Complete the operator check before arming.')
        if blocked := status.get('bluetooth_maintenance_block'):
            return blocked
        health = status.get('executor_health', {})
        if health.get('manual_travel_until') is not None:
            if time() >= health['manual_travel_until']:
                return 'The manual travel window expired.'
        elif health.get('manual_travel_missing_evidence'):
            return 'Manual travel requires qualified robot pose, battery reserve, and clear tank and equipment-off feedback.'
        elif not health.get('manual_travel_unlimited') and not health.get('motion_enabled'):
            return 'Phase 1 live travel is disabled.'
        return None

    def status(self):
        with self.lock:
            pending = self._pending_stop()
            manual = self.manual
            intent = self.stop_intent
            history = intent['report'] if intent else None
            self.sequence += 1
            age = self.cached.get('status_age_s')
            now = feedback_clock()
            elapsed = now - self.sampled
            feedback_elapsed = now - self.feedback_sampled
            remote_pending = self._remote_pending()
            state = dict(deepcopy(self.cached), sequence=self.sequence, console_instance=self.console_instance,
                         read_only_native_arm=self.read_only_native_arm,
                         status_age_s=None if age is None else age + feedback_elapsed, manual_visit=deepcopy(manual),
                         manual_visit_history=deepcopy(self.manual_history))
            if self.sampled <= self.poll_failed_at:
                receipt = state.get('executor_stop')
                remote_pending = remote_pending or bool(receipt)
                state.update(executor_reachable=False, executor_session=None,
                             executor_stop=dict(receipt, confirmed=False) if receipt else None,
                             staff_stop_available=False, staff_stop_ticket=None,
                             error='Executor unavailable. Use the AGV e-stop if needed.')
            # The IPC status and the wired AGV report have independent sample times.
            state['ipc_status_age_s'] = elapsed
            if not state.get('executor_reachable') or not 0 <= elapsed < RECIPE_STALE_S:
                state['dev_mode'] = state['tank_permit'] = state['transfer_progress'] = None
            state['stale'] = state.get('stale') or state.get('executor_reachable') is False
            state['stop_unconfirmed'] = pending is not None or remote_pending
            health = state.get('executor_health') or {}
            state['robot_step_available'] = bool(self.robot_client and self.identity and state.get('executor_reachable')
                and state.get('executor_control_compatible') and health.get('simulated') is True
                and health.get('job_types', {}).get('robot_step') == 1)
            state['loop_available'] = bool(self.job_gateway and self.robot_client and self.identity
                and state.get('executor_reachable') and state.get('executor_control_compatible')
                and health.get('job_types', {}).get('pick_place_loop') == 1)
            state['pick_place_loop'] = deepcopy(self.loop_run)
            state['review_blocked'] = getattr(self, 'review_blocked', None)
            age = state['status_age_s']
            for field, adjustment in (('heartbeat_age_s', elapsed), ('lease_remaining_s', -elapsed),
                                      ('arm_confirmation_remaining_s', -elapsed)):
                if type(state.get(field)) in (int, float):
                    state[field] = max(0, state[field] + adjustment)
            if isinstance(state.get('trip'), dict):
                for field in ('elapsed_s', 'no_progress_s'):
                    if type(state['trip'].get(field)) in (int, float):
                        state['trip'][field] += feedback_elapsed
            if type(state.get('link_display_down')) is bool:
                state['wired_link_down'] = state['link_display_down'] or (age is not None and age >= STALE_AFTER)
            fresh = (state.get('executor_reachable') and state.get('connected') and not state.get('stale')
                     and age is not None and 0 <= age < RECIPE_STALE_S)
            if not fresh or elapsed >= RECIPE_STALE_S or self.feedback_sampled != self.sampled:
                state['hand_remote'] = state['panel'] = None
            if state.get('executor_reachable') is False:
                state.update(heartbeat_age_s=None, lease_remaining_s=None)
            lease = state.get('lease_remaining_s')
            if not fresh:
                state['low_battery_review_id'] = None
            controller_expired = (state.get('owner') in (None, 'agv-page')
                                  and (state.get('controller_lease_remaining_s') or 0) <= elapsed)
            if not fresh or ((lease == 0 or controller_expired)
                             and not self.read_only_native_arm
                             and state.get('executor_health', {}).get('protocol') != 1):
                state.update(armed=False, arming=False)
            state['low_battery_override_remaining_s'] = (
                max(0, state.get('low_battery_override_remaining_s', 0) - elapsed)
                if fresh and self.identity and (state.get('controller_lease_remaining_s') or 0) > elapsed
                and not (pending or remote_pending) else 0)
            state['stop_primary_error'] = ('Primary Stop route to the IPC failed. Check the 18876 link.'
                                           if self.stop_primary_failure is not None else None)
            confirmation = state.get('module_attestation')
            if confirmation:
                confirmation['remaining_s'] = max(0, confirmation['remaining_s'] - elapsed)
            if not state.get('list_running') and (confirmation and confirmation['remaining_s'] == 0
                    or state.get('arm_confirmation_remaining_s') == 0):
                state['module_attestation_expired'] = True
                if not self.read_only_native_arm:
                    state['armed'] = False
            if self.stop_boot is not None:
                state['motion_block'] = self._motion_reason()
            state['wired_station'] = station_snapshot(self.last_rs485_station_count, state)
        if self.storage_check and not self.journal_fault:
            check = state.get('operator_check') or {}
            state.update(armed=False, motion_block=self.storage_check, operator_check=(
                dict(check, reason=self.storage_check) if check else dict(reason=self.storage_check,
                    technician=False, location=None, basket=None, step=None, run_id=self.storage_context['run_id'],
                    job_id=self.storage_context['job_id'] or (manual or {}).get('id'))))
        if self.journal_fault:
            state.update(armed=False, motion_block=self.journal_fault, operator_check=dict(
                reason=self.journal_fault, technician=True, location=None, basket=None, job_id=None, step=None))
        if pending or remote_pending:
            state.update(armed=False, motion_block='Stop unconfirmed. Verify a safe halt first.')
        if state.get('executor_stop') and not state['executor_stop']['confirmed']:
            state['executor_stop'].pop('stop_proof', None)
        state['executor_stop_delivery'] = dict(pending['report'], stop_id=pending['id']) if pending else None
        state['executor_stop_history'] = deepcopy(history) if history and history['confirmed'] and (
            history != state.get('executor_stop')) else None
        check = state.get('operator_check') or {}
        state['retained_owner_recovery'] = bool(
            self.job_gateway and manual and state.get('owner') is None and state.get('executor_session')
            and state.get('executor_boot') != manual['boot'] and state.get('armed') is False
            and not pending and (state.get('executor_stop') or {}).get('confirmed') is True
            and state.get('connected') and age is not None and 0 <= age < RECIPE_STALE_S
            and check.get('manual') is True and not check.get('technician') and check.get('job_id') == manual['id'])
        if self.job_gateway and not state.get('armed'):
            state.update(armed_for=None, module_attestation=None)
        if pending or remote_pending:
            state.update(arming=False, arm_confirmation_remaining_s=None)
        return state

    def flag_storage_failure(self, reason, *, run_id=None, job_id=None):
        self.storage_context = dict(run_id=run_id, job_id=job_id)
        self.storage_check = reason

    def storage_failure(self, reason):
        self.flag_storage_failure(reason)
        self.stop(trigger_code='evidence_failure')

    def _sync_storage_check(self, status, identity):
        if self.storage_check and identity and not self._pending_stop() and not status.get('operator_check'):
            run_id = self.storage_context['run_id']
            job_id = self.storage_context['job_id'] or (self.manual or {}).get('id')
            acquired_at = feedback_clock()
            status = self._call_ipc(self.client, 'hold', dict(
                identity, reason=self.storage_check, manual=run_id is None, run_id=run_id,
                job_id=job_id, idle=job_id is None, stop_generation=status['stop_generation']))
            self._apply(status, acquired_at=acquired_at)
        return status

    def _clear_storage_check(self):
        with self.stop_receipts:
            if self.stop_intent:
                updated = dict(self.stop_intent, storage_check=None)
                atomic_json(self.stop_path, updated, sync_directory=True)
                # Retain a staffed proof that arrived while the journal write was in progress.
                with self.stop_lock:
                    self.stop_intent = dict(self.stop_intent, storage_check=None)
            self.storage_check = None
            self.storage_context = dict(run_id=None, job_id=None)

    def _verify_manual_history(self):
        marker = self.manual_marker
        try:
            if self.manual_witness.is_symlink() or self._load(self.manual_witness) != marker:
                raise ValueError(self.manual_witness)
            if self.manual_history_directory.is_symlink():
                raise ValueError(self.manual_history_directory)
            if self.manual and marker and marker['committed'] and not self.manual_path.is_file():
                raise ValueError(self.manual_path)
            for ident, digest in (marker or {}).get('archives', {}).items():
                path = self.manual_history_directory / (ident + '.json')
                if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != digest:
                    raise ValueError(path)
        except (OSError, ValueError) as exc:
            name = getattr(exc, 'filename', None) or str(exc)
            self.journal_fault = f'{name}: retained manual evidence is missing or inconsistent. Check the saved records.'

    def _write_manual(self, path, value):
        try:
            atomic_json(path, value, sync_directory=True)
        except OSError as exc:
            self.storage_failure(f'{path}: {exc}')
            raise

    def _record_manual(self, intent, result):
        if result is None or self.manual is None or self.manual['id'] != intent['id']:
            return
        if result.get('job_id') != intent['id']:
            raise ValueError('The returned executor job does not match the manual station visit.')
        previous = self.manual['result']
        if result['outcome'] in ('succeeded', 'held'):
            terminal = result.get('result') or {}
            hold = terminal.get('hold') or {}
            effects = (result.get('checkpoint') or {}).get('confirmed') or []
            arrival = effects[-1] if effects and isinstance(effects[-1], dict) else {}
            observed = arrival.get('evidence') or {}
            if (result['state'] != 'done' or terminal.get('outcome') != result['outcome'] or terminal.get('steps')
                    or hold.get('station') != intent['station'] or hold.get('stopped') is not True
                    or arrival.get('effect') != 'station' or arrival.get('value') != intent['station']
                    or not isinstance(observed, dict) or observed.get('station') != intent['station']
                    or observed.get('stopped') is not True):
                raise ValueError('The terminal station evidence does not confirm the requested visit.')
        if result['state'] not in PENDING_STATES and result['outcome'] != 'succeeded':
            raise ValueError(result.get('error') or 'The station visit ended in an uncertain hold.')
        if previous and previous['state'] not in PENDING_STATES:
            return
        updated = dict(self.manual, result=result)
        if result['state'] not in PENDING_STATES:
            self._write_manual(self.manual_path, updated)
        self.manual = updated

    def _manual_hold(self, intent, reason):
        updated = dict(intent, doubt=reason)
        self.manual = updated
        try:
            acquired_at = feedback_clock()
            status = self._call_ipc(self.client, 'status')
            if self.sampled <= self.poll_failed_at:
                identity = self.identity if status.get('lease_valid') is True else None
                self._apply(status, identity, self.cached.get('executor_health'), acquired_at=acquired_at)
            identity = self.pulse()
            acquired_at = feedback_clock()
            state = self._call_ipc(self.client, 'hold', dict(
                identity, reason=reason, job_id=intent['id'], manual=True, stop_generation=status['stop_generation']))
            self._apply(state, acquired_at=acquired_at)
        except (OSError, ValueError):
            self.stop(trigger_code='operator_check')
        finally:
            self._write_manual(self.manual_path, updated)

    def manual_request(self, request_id):
        intent = self.manual
        if intent and intent.get('request_id') == request_id:
            return intent['id']
        for path in self.manual_history_directory.glob('*.json'):
            history = self._load(path)
            if history and history.get('request_id') == request_id:
                return history['id']
        return None

    @staticmethod
    def _same_manual_authority(intent, status):
        return all(intent.get(key) == status.get(key) for key in ('boot', 'session', 'stop_generation'))

    def _refresh_manual(self, status):
        intent = self.manual
        if intent is None:
            return
        previous = intent['result']
        doubt = intent.get('doubt')
        if doubt and status.get('operator_check'):
            return
        if not doubt and previous and previous['state'] not in PENDING_STATES:
            self._acknowledge_manual(intent['id'])
            return
        try:
            status = self._call_ipc(self.client, 'status', {'job_id': intent['id']})
        except JobEvidenceError as exc:
            with self.manual_lock:
                if self.manual is intent:
                    self._manual_hold(intent, str(exc))
            return
        with self.manual_lock:
            if self.manual is not intent:
                return
            job = status['job']
            if job and job['state'] == 'stopped' and job.get('error') == 'power cycle':
                # The IPC closed this visit when it started. Homing checks the position.
                self._archive_manual(dict(intent, result=job, acknowledged=True))
            elif doubt:
                self._manual_hold(intent, doubt)
            elif not self._same_manual_authority(intent, status) or job is None:
                self._manual_hold(intent, 'The station visit outcome is uncertain. Check the AGV station.')
            else:
                try:
                    self._record_manual(intent, job)
                except ValueError as exc:
                    self._manual_hold(intent, str(exc))
                else:
                    self._acknowledge_manual(intent['id'])

    def _retain_panel_visit(self, status):
        station = status.get('latest_panel_visit_station')
        if station is None:
            return
        ident = status['latest_manual_job_id']
        with self.manual_lock:
            if (self.manual or self.journal_fault or self.storage_check
                    or (self.manual_history_directory / f'{ident}.json').is_file()):
                return
            observed = self.request('status', {'job_id': ident})
            job = observed['job'] or {}
            if (observed.get('evidence_faults') or observed.get('latest_manual_job_id') != ident
                    or observed.get('latest_panel_visit_station') != station or job.get('job_id') != ident
                    or job.get('client_name') != 'agv-page' or job.get('token_id') != 'ipc-panel'
                    or job.get('outcome') != 'succeeded'):
                raise ValueError('The IPC panel visit evidence changed.')
            intent = dict(id=ident, station=station, result=None,
                          **{key: observed[key] for key in ('boot', 'session', 'stop_generation')})
            self._begin_manual(intent)
            try:
                self._record_manual(intent, job)
            except ValueError as exc:
                self._manual_hold(intent, str(exc))

    def _begin_manual(self, intent):
        witness = dict(id=intent['id'], intent=intent, committed=False,
                       archives=(self.manual_marker or {}).get('archives', {}))
        self._write_manual(self.manual_witness, witness)
        self.manual_marker, self.manual = witness, intent
        self._write_manual(self.manual_path, intent)
        committed = dict(witness, committed=True)
        self._write_manual(self.manual_witness, committed)
        self.manual_marker = committed

    def _manual_visit(self, body):
        station = body.get('value')
        if type(station) is not int or not 1 <= station <= 255:
            raise ValueError('Choose a station from 1 to 255.')
        if 'resume' in body and body['resume'] is not True:
            raise ValueError(RESUME_SCOPE_REQUIRED)
        with self.manual_lock:
            state = self.status()
            health = state.get('executor_health', {})
            report = state.get('status') or {}
            resume = body.get('resume') is True or (health.get('manual_resume') is True and report.get('paused') is True)
            if self.manual:
                # Preserve the record with the outstanding Dev console intent.
                raise ValueError('Review the retained station visit before starting another.')
            if resume and health.get('resume_admission') is not True:
                raise ValueError('Update the IPC before you use Resume.')
            if not resume and report.get('command_stop') is True:
                raise ValueError(agv.DEVICE_STOP)
            if not resume and self.job_gateway and state.get('armed_for') != 'agv-page':
                raise ValueError('Select the AGV page as job owner and Arm for it before calling a station.')
            identity = self.pulse()
            expires = health.get('manual_travel_until')
            attestation = None
            if expires is not None or health.get('manual_travel_unlimited'):
                now = time()
                if not resume and expires is not None and now >= expires:
                    raise ValueError('The manual travel window expired.')
                attestation = body.get('attestation')
                check_manual_attestation(attestation, station, now=now)
                if not resume:
                    floor = (LOW_BATTERY_HARD_FLOOR if state.get('low_battery_override_remaining_s')
                             else health['manual_travel_min_battery'])
                    check_manual_feedback(state, floor, station)
                if (self.manual_history_directory / (attestation['id'] + '.json')).exists():
                    raise ValueError('This station confirmation has already been used.')
            elif not health.get('motion_enabled') or not health.get('simulated'):
                raise ValueError(state['motion_block'] or 'Phase 1 live station visits are disabled.')
            self._reviewed(body, identity)
            generation = body.get('stop_generation')
            if not resume and (generation != state.get('stop_generation') or not state['armed'] or state['motion_block']):
                raise ValueError('Review the current executor status and arm before requesting a station.')
            intent = dict(id=uuid4().hex, station=station, boot=identity['boot'],
                          session=identity['session'], stop_generation=generation, result=None,
                          request_id=body.get('request_id'))
            if attestation is not None:
                intent.update(id=attestation['id'], attestation=attestation, attested_at=time())
            self._begin_manual(intent)
            payload = dict(identity, job_id=intent['id'], stop_generation=generation, type='station_visit',
                           version=1, params={'station': station})
            if resume:
                payload['resume'] = True
            if attestation is not None:
                payload['attestation'] = attestation
            try:
                result = self.request('submit', payload)
                self._record_manual(intent, result)
            except AdmissionRefused as exc:
                if attestation is not None:
                    try:
                        observed = self.request('status')
                    except (OSError, ValueError):
                        self._manual_hold(intent, str(exc))
                        raise
                    if self._same_manual_authority(intent, observed) and not observed['recovery_required']:
                        self._archive_manual(dict(intent, refused=str(exc)))
                    else:
                        self._manual_hold(intent, str(exc))
                else:
                    self._manual_hold(intent, str(exc))
                raise
            except (OSError, ValueError) as exc:
                self._manual_hold(intent, str(exc))
                raise
            return self.status()

    def _review_ready(self):
        # A review only closes a record. An open Stop stays open and still blocks Arm. After an IPC restart
        # the console copy of the Stop closes only after the review, so that copy must not block the review.
        stop = self._pending_stop()
        if self.journal_fault or stop and not (stop.get('report') or {}).get('received'):
            raise ValueError(self.journal_fault or 'Stop unconfirmed. Verify a safe halt first.')

    def _panel_answer(self, state):
        pending = state['panel_request']
        check = state.get('operator_check') or {}
        body = dict(executor_boot=state['boot'], executor_session=state['session'],
                    stop_generation=state['stop_generation'], job_id=pending['job_id'],
                    location=check.get('location'), confirmed=True, choice='abort', operator='IPC panel')
        with self.manual_lock:
            if pending['action'] != 'discard_home' and (
                    not check or pending['job_id'] != check.get('job_id')
                    or self.manual and self.manual['id'] != pending['job_id']):
                raise ValueError('Select the retained manual station visit and confirm its disposition.')
            identity = self.pulse()
            self._reviewed(body, identity)
            request = dict(identity, stop_generation=body['stop_generation'], panel_id=pending['id'])
            if pending['action'] == 'discard_home':
                self._review_ready()
                return self.request('operator_check', request)
            return self.dev_review(request, panel=True)

    def dev_review(self, body, *, panel=False):
        with self.manual_lock:
            self._review_ready()
            context, visit = self.storage_context, self.manual or {}
            reply = self.request('operator_check', body) if panel else self.client('dev-pose-bypass', body)
            if reply.get('approved') is not True or not isinstance(check := reply.get('reviewed'), dict): raise ValueError('The executor did not confirm the operator decision.')
            if visit and check.get('manual') and visit['id'] == check.get('job_id'): self._archive_manual(dict(visit, operator_check=check, acknowledged=True))
            if self.storage_check and self.storage_context is context and self.storage_check == check.get('reason') and (
                context['job_id'] or visit.get('id')) == check.get('job_id') and context['run_id'] == check.get('run_id'): self._clear_storage_check()
            return reply

    def _operator_check(self, body):
        identity = self.pulse()
        self._reviewed(body, identity)
        self._review_ready()
        payload = {key: body[key] for key in
                   ('confirmed', 'choice', 'operator', 'location', 'basket', 'job_id', 'step',
                    'stop_generation') if key in body}
        with self.manual_lock:
            intent = self.manual
            check = self.request('status').get('operator_check') or {}
            if (not check or check.get('run_id') is not None or check.get('job_id') != payload.get('job_id')
                    or (intent and check.get('job_id') is not None and intent['id'] != payload.get('job_id')) or payload.get('choice') != 'abort'
                    or payload.get('basket') is not None):
                raise ValueError('Select the retained manual station visit and confirm its disposition.')
            acquired_at = feedback_clock()
            request = dict(identity, **payload)
            state = self.request('operator_check', request)
            if not self._decision_applied(state, dict(identity, **payload)):
                raise ValueError('The executor did not confirm the operator decision.')
            if intent and intent['id'] == payload.get('job_id'):
                self._archive_manual(dict(intent, operator_check=payload, acknowledged=True))
            if self.storage_check:
                self._clear_storage_check()
        return self._apply(state, acquired_at=acquired_at) or self.status()

    @staticmethod
    def _decision_applied(status, request):
        return (all(status.get(key) == request.get(key) for key in ('boot', 'session', 'stop_generation'))
                and status.get('lease_valid') is True and status.get('armed') is False
                and 'operator_check' in status and status['operator_check'] is None
                and status.get('recovery_required') is False)

    def _acknowledge_manual(self, job_id):
        with self.manual_lock:
            intent = self.manual
            result = (intent or {}).get('result') or {}
            if (not intent or job_id != intent['id'] or intent.get('doubt')
                    or result.get('state') != 'done' or result['outcome'] != 'succeeded'):
                return
            try:
                observed = self.request('status', {'job_id': job_id})
            except JobEvidenceError as exc:
                self._manual_hold(intent, str(exc))
                raise
            if observed.get('evidence_faults') or observed.get('job') != result:
                self._manual_hold(intent, 'The saved station result differs from the IPC evidence.')
                return
            if not (observed.get('operator_check') or self.journal_fault or self.storage_check):
                self._archive_manual(dict(intent, acknowledged=True, automatic=True))

    def _archive_manual(self, history):
        if self.manual_history_directory.is_symlink():
            raise ValueError('Manual visit history requires a regular directory.')
        path = self.manual_history_directory / (history['id'] + '.json')
        try:
            self.manual_history_directory.mkdir(exist_ok=True)
        except OSError as exc:
            self.storage_failure(f'{self.manual_history_directory}: {exc}')
            raise
        self._write_manual(path, history)
        try:
            digest = sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            self.storage_failure(f'{path}: {exc}')
            raise
        archives = dict((self.manual_marker or {}).get('archives', {}))
        archives[history['id']] = digest
        marker = dict(id=history['id'], intent=self.manual, archives=archives, committed=True)
        self._write_manual(self.manual_witness, marker)
        self.manual_marker = marker
        self._write_manual(self.manual_path, None)
        self.manual_history, self.manual = history, None

    @staticmethod
    def _reviewed(body, identity):
        if body.get('executor_boot') != identity['boot']:
            raise ValueError('The executor boot changed. Review its status before arming or submitting.')
        if body.get('executor_session') != identity['session']:
            raise ValueError('The controller session changed. Review its status before arming or submitting.')
        if type(body.get('stop_generation')) is not int:
            raise ValueError('Review the Stop generation before arming or submitting.')

    def _select_robot_owner(self, operation, identity):
        if operation == 'claim':
            lease = self._call_ipc(self.robot_client.request, 'claim', {})
            if lease['owner'] != ROBOT_OWNER or lease['boot'] != identity['boot']:
                raise ValueError('The module owner or lease changed. Confirm and Arm again.')
            self.robot_lease = lease
        else:
            if not self.robot_lease:
                raise ValueError('No current module lease matches this request. Claim ownership first.')
            state = self._call_ipc(self.robot_client.request, 'release', {'lease_id': self.robot_lease['lease_id']})
            self.robot_lease = None
            return state

    def select_owner(self, body):
        requested = body.get('owner')
        built_in = {'agv-page': self.client, 'calibration': self.calibration_client}
        if self.robot_client:
            built_in[ROBOT_OWNER] = self._select_robot_owner
        if not self.job_gateway or requested is not None and (not isinstance(requested, str) or requested not in built_in):
            raise ValueError('Choose the AGV page or Calibration module as job owner.')
        with self.manual_lock:
            return self._select_owner(body, requested, built_in)

    def _select_owner(self, body, requested, built_in):
        intent = self.manual
        if intent and (requested != 'agv-page' or not self.status()['retained_owner_recovery']):
            raise ValueError('Resolve the retained station visit before changing the job owner.')
        identity = self.pulse()
        self._reviewed(body, identity)
        present = self.request('status', {'job_id': intent['id']} if intent else None)
        owner = present.get('owner')
        if body.get('stop_generation') != present['stop_generation'] or body.get('executor_owner') != owner:
            raise ValueError('The owner or Stop changed. Review the AGV page before selecting an owner.')
        if intent:
            check, job = present.get('operator_check') or {}, present.get('job') or {}
            if (owner is not None or self._pending_stop() or present['boot'] != identity['boot']
                    or present['session'] != identity['session'] or not present['lease_valid']
                    or job.get('job_id') != intent['id'] or job.get('client_name') != 'agv-page'
                    or check.get('job_id') != intent['id'] or check.get('manual') is not True or check.get('technician')
                    or not stop_corroborated(present, present.get('stop') or {})):
                raise ValueError('Resolve the retained station visit before changing the job owner.')
            acquired_at = feedback_clock()
            state = self._call_ipc(self.client, 'claim', dict(identity, stop_generation=present['stop_generation']))
            return self._apply(state, acquired_at=acquired_at) or self.status()
        if requested == ROBOT_OWNER and not (self.status()['robot_step_available'] or self.status()['loop_available']):
            raise ValueError('The IPC job gateway is unavailable for this action.')
        if owner == requested and (owner != ROBOT_OWNER or self.robot_lease):
            return self.status()
        identity = dict(identity, stop_generation=present['stop_generation'])
        if owner is not None and owner != requested:
            if owner not in built_in:
                # See docs/GATEWAY_QUICKSTART.md#when-two-modules-want-control for idle operator takeback.
                raise ValueError(f'{owner} owns the executor. Ask that client to release control or use Stop.')
            acquired_at = feedback_clock()
            if owner == ROBOT_OWNER:
                # After a console restart the IPC can still hold our idle robot lease.
                # A repeat claim returns it only to the same module key.
                if (requested == 'agv-page' and not self.robot_lease and present.get('armed') is False
                        and not present.get('arming') and not present.get('active_job_id')):
                    self._select_robot_owner('claim', identity)
                state = self._select_robot_owner('release', identity)
            else:
                state = self._call_ipc(built_in[owner], 'release', identity)
                if owner == 'agv-page':
                    self._apply(state, acquired_at=acquired_at)
            identity = dict(identity, stop_generation=state['stop_generation'])
        if requested is not None:
            acquired_at = feedback_clock()
            if requested == ROBOT_OWNER:
                self._select_robot_owner('claim', identity)
            else:
                state = self._call_ipc(built_in[requested], 'claim', identity)
                if requested == 'agv-page':
                    self._apply(state, acquired_at=acquired_at)
        if any(name in (owner, requested) for name in ('calibration', ROBOT_OWNER)):
            acquired_at = feedback_clock()
            self._apply(self.request('status'), acquired_at=acquired_at)
        return self.status()

    def submit(self, body, *, browser_enrollment=None, approval_key=None):
        loop = None
        action, command = body.get('action'), body.get('command')
        if action in ('connect', 'disconnect') and self.cached.get('executor_health', {}).get('wired_link_managed'):
            raise ValueError('The IPC manages the wired AGV link and retries automatically.')
        if action == 'reconnect_stop':
            return self._reconnect_stop()
        if action == 'send' and command == 'stop':
            self.stop({'stop_id': body.get('request_id')})
            return self.status()
        if action == 'operator_check':
            return self._operator_check(body)
        reconnect_generation = None
        with self.lock:
            connection_id, device_identity = self.connection_id, self.device_identity
            if self._pending_stop():
                if action == 'disconnect':
                    raise ValueError('Stop unconfirmed. Verify a safe halt first.')
                if action == 'connect':
                    if self.cached.get('armed') is not False or self.cached.get('connected') is not False:
                        raise ValueError('Stop unconfirmed. Verify a safe halt first.')
                    reconnect_generation = self.cached.get('stop_generation')
        if action == 'connect' and body.get('mode') != 'wired':
            raise ValueError('This installation uses the IPC executor link.')
        if action != 'connect' and body.get('connection_id', connection_id) != connection_id:
            raise ValueError('The AGV connection changed. Refresh before sending another command.')
        if action == 'send' and command == 'resume':
            raise ValueError(RESUME_SCOPE_REQUIRED)
        if action == 'send' and command == 'call_station':
            return self._manual_visit(body)
        identity = self.pulse()
        if action in ('clear_stop', 'take_back_control', 'staff_stop') and 'dev_reset' in body: identity['dev_reset'] = body['dev_reset']
        if action in ('wired_speed', 'take_back_control', 'reset_ack', 'clear_stop'):
            self._reviewed(body, identity)
            if not self.cached.get('executor_control_compatible') or not self.job_gateway:
                raise ValueError('The IPC job gateway is unavailable for this action.')
            if self._pending_stop() or self._remote_pending():
                raise ValueError('Finish the pending Stop before using this control.')
            writing = action != 'wired_speed' or command != 'read_speed'
            if writing and (not browser_enrollment or approval_key is None):
                raise ValueError('Select Sign in before you approve this action.')
            if writing and body.get('connection_id') != connection_id:
                raise ValueError('Review the current AGV connection before confirming this action.')
            if writing and (self.manual or self.journal_fault or self.storage_check):
                raise ValueError(self.journal_fault or self.storage_check or 'Review the retained station visit first.')
            identity['connection_id'] = device_identity[1]
            identity['stop_generation'] = body['stop_generation']
            if action == 'wired_speed':
                identity.update(command=command, value=body.get('value'), confirmed_at=body.get('confirmed_at'))
            elif action == 'take_back_control':
                identity.update(executor_owner=body.get('executor_owner'), module_lease_id=body.get('module_lease_id'))
            if writing:
                identity.update(confirmed=body.get('confirmed'), operator=body.get('operator'),
                                request_id=body['request_id'])
            try:
                if writing:
                    present = self.request('status')
                    nonce = present.get('control_approval_nonce')
                    if not isinstance(nonce, str):
                        raise ValueError('The IPC browser approval key is unavailable.')
                    if ((present['boot'], present['device'].get('connection_id')) != device_identity
                            or present.get('session') != identity['session']
                            or present['stop_generation'] != identity['stop_generation']):
                        raise ValueError('The AGV connection, controller or Stop changed. Review the AGV page.')
                    identity['browser_approval'] = operator_approval.seal(
                        approval_key, identity, nonce, browser_enrollment, operation=action)
                if action == 'wired_speed':
                    result = self.request(action, identity)
                    return dict(self.status(), operator_action=dict(action=action, speed_m_h=result['speed_m_h']))
                acquired_at = feedback_clock()
                status = self.request(action, identity)
                if action == 'reset_ack':
                    acquired_at = feedback_clock()
                    status = self.request('status')
                return self._apply(status, acquired_at=acquired_at) or self.status()
            except OSError as exc:
                raise ValueError(self.line_link.failure_message()) from exc
        if action == 'staff_stop':
            self._reviewed(body, identity)
            if not browser_enrollment or approval_key is None:
                raise ValueError('Select Sign in to confirm Stop.')
            present = self.request('status')
            receipt = present.get('stop') or {}
            pending = self._pending_stop()
            if (not self.cached.get('executor_control_compatible') or not present.get('staff_stop_approval_nonce')
                    or present['boot'] != identity['boot'] or present.get('session') != identity['session']
                    or present['stop_generation'] != body.get('stop_generation')
                    or receipt.get('stop_id') != body.get('stop_id')
                    or receipt.get('generation') != body.get('ticket_generation')):
                raise ValueError('Review the current IPC Stop ticket before confirming.')
            identity.update(stop_generation=body.get('stop_generation'), request_id=body.get('request_id'),
                            stop_id=body.get('stop_id'), ticket_generation=body.get('ticket_generation'),
                            confirmed=body.get('confirmed'))
            if 'robot_observed_stopped' in body:
                identity['robot_observed_stopped'] = body['robot_observed_stopped']
            identity['browser_approval'] = operator_approval.seal(
                approval_key, identity, present['staff_stop_approval_nonce'], browser_enrollment, operation='staff_stop')
            acquired_at = feedback_clock()
            status = self.request(action, identity)
            self._apply(status, acquired_at=acquired_at)
            intent = pending or self.stop_intent
            if intent:
                self._observe_stop_status(intent, status, acquired_at=acquired_at)
            return self.status()
        if action == 'low_battery_override':
            self._reviewed(body, identity)
            identity.update(stop_generation=body.get('stop_generation'), enabled=body.get('enabled'),
                            confirmed=body.get('confirmed'), battery_percent=body.get('battery_percent'))
            if identity['enabled'] is True:
                if not browser_enrollment or approval_key is None:
                    raise ValueError(operator_approval.REFUSED)
                if self._pending_stop():
                    raise ValueError('Verify the pending Stop before enabling the low-battery override.')
                try:
                    present = self.request('status')
                except OSError as exc:
                    raise ValueError(self.line_link.failure_message()) from exc
                nonce = present.get('low_battery_approval_nonce')
                if not isinstance(nonce, str):
                    raise ValueError('The IPC browser approval key is unavailable.')
                if ((present['boot'], present['device'].get('connection_id')) != device_identity
                        or present.get('session') != identity['session']
                        or present['stop_generation'] != identity['stop_generation']):
                    raise ValueError('The AGV connection, controller or Stop changed. Review the AGV page.')
                if body.get('low_battery_review_id') != operator_approval.review_id(nonce):
                    raise ValueError('The AGV feedback changed. Confirm the low-battery override again.')
                identity['request_id'] = body['request_id']
                identity['browser_approval'] = operator_approval.seal(approval_key, identity, nonce, browser_enrollment)
        if action == 'arm':
            if type(body.get('armed')) is not bool:
                raise ValueError('Choose Arm or Disarm.')
            action = 'arm' if body['armed'] else 'disarm'
            if action == 'arm':
                if self._pending_stop() or self.journal_fault:
                    raise ValueError(self.journal_fault or 'Finish the pending Stop before arming.')
                self._reviewed(body, identity)
                if self.job_gateway and body.get('executor_owner') != self.status().get('owner'):
                    raise ValueError('The job owner changed. Review the AGV page before arming.')
                identity['stop_generation'] = body['stop_generation']
                if 'module_attestation' in body or (self.job_gateway and body.get('executor_owner') not in (None, 'agv-page')):
                    confirmation = body.get('module_attestation')
                    if not browser_enrollment:
                        raise ValueError('Select Sign in to use Arm again.')
                    fields = {'confirmed', 'operator', 'owner', 'lease_id'}
                    if body.get('executor_owner') == ROBOT_OWNER:
                        state = self.status()
                        lease = self.robot_lease
                        if isinstance(confirmation, dict) and 'loop' in confirmation:
                            fields.add('loop')
                            loop = confirmation['loop']
                            report = state.get('status') or {}
                            age = state.get('status_age_s')
                            if (not state['loop_available'] or not lease or lease['boot'] != identity['boot']
                                    or not isinstance(loop, dict) or not isinstance(loop.get('params'), dict)
                                    or not state.get('connected') or state.get('stale') or age is None or not 0 <= age < RECIPE_STALE_S
                                    or report.get('stopped') is not True or report.get('actual_speed_m_h') != 0
                                    or state.get('armed') or state.get('arming') or state.get('executor_job')
                                    or state.get('operator_check') or state.get('manual_visit') or state.get('raw_review_pending')
                                    or state.get('recipe_active') or state.get('programme_motion_block')
                                    or state.get('recovery_required') or state.get('position_lost')):
                                raise ValueError('Check the loop lease and idle state.')
                        elif state['robot_step_available'] and lease:
                            fields.add('station')
                        else:
                            raise ValueError('No current module lease matches this request. Claim ownership first.')
                    if not isinstance(confirmation, dict) or set(confirmation) != fields:
                        raise ValueError('Enter the operator name and confirm at the e-stop before arming this module.')
                    identity['module_attestation'] = dict(confirmation, browser_enrollment=browser_enrollment)
        if action == 'send' and command == 'query_status':
            action = 'status_read'
        if action not in ('connect', 'disconnect', 'arm', 'disarm', 'status_read', 'low_battery_override'):
            raise ValueError('Only executor job controls are available on this installation.')
        if loop is not None:
            return self._start_loop(identity, loop, lease)
        acquired_at = feedback_clock()
        try:
            status = self.request(action, identity)
        except StopEvidenceError as exc:
            status = exc.status
            stop = status['stop']
            # A reopened link can report before the first fresh AGV sample.
            if (reconnect_generation is None or not status['device']['connected'] or status['armed']
                    or not status['lease_valid'] or status['boot'] != identity['boot']
                    or status['session'] != identity['session'] or status['stop_generation'] != reconnect_generation
                    or stop['boot'] != status['boot'] or stop['generation'] > status['stop_generation']):
                raise
        except OSError as exc:
            raise ValueError(self.line_link.failure_message()) from exc
        return self._apply(status, acquired_at=acquired_at) or self.status()

    def _start_loop(self, identity, loop, lease):
        generation = identity['stop_generation']
        payload = dict(loop, type='ur_pose' if 'pose' in loop['params'] else 'pick_place_loop', version=1, lease_id=lease['lease_id'],
                       stop_generation=generation)
        payload.pop("tanks_clear_equipment_off", None)
        acquired_at = feedback_clock()
        status = None
        try:
            self.review_blocked = None
            status = self.request('arm', identity)
            applied = self._apply(status, acquired_at=acquired_at) or self.status()
            if (not applied['armed'] or applied.get('armed_for') != ROBOT_OWNER or self.robot_lease is not lease
                    or applied['stop_generation'] != generation or not applied.get('module_attestation')):
                raise ValueError('Check the IPC Arm reply before you start the loop.')
        except Exception as exc:
            self.review_blocked = getattr(exc, 'blocked', None)
            # A plain ValueError without a status is a clear refusal: nothing is armed.
            # After any other fault, Stop also invalidates a delayed Arm request for this generation.
            if type(exc) is not ValueError or status is not None:
                self.stop(trigger_code='dev_arm_timeout' if isinstance(exc, TimeoutError) else 'dev_arm_reply')
            if isinstance(exc, OSError):
                raise ValueError(self.line_link.failure_message()) from exc
            raise
        # Journal only the reviewed inputs. Never replay the Arm or submit request.
        saved = dict(job_id=loop['job_id'], params=loop['params'])
        previous = self.loop_run
        prior_job = (previous or {}).get('job') or {}
        step = (prior_job.get('checkpoint') or {}).get('loop') or {}
        pose = saved['params'].get('pose')
        keep_loop = (step and prior_job.get('outcome') not in (None, 'succeeded')
                     and (pose == 'travel' or pose in ('open', 'close') and step.get('step') == 'pick'))
        if not keep_loop:
            try:
                atomic_json(self.loop_path, saved, sync_directory=True)
            except Exception:
                self.stop(trigger_code='dev_job_save')
                raise
        with self.lock:
            if not keep_loop:
                self.saved_loop = saved
            self.loop_run = run = dict(saved, job=None)
        try:
            job = self.request('submit', payload, client=self.robot_client.request)
            _validate_job_evidence(job)
            _validate_reply_identity('submit', payload, job)
        except Exception:
            # A missing reply can hide an accepted job. Never submit it again.
            try:
                job = self.robot_job_snapshot(payload['job_id'])['job']
                _validate_job_evidence(job)
                _validate_reply_identity('submit', payload, job)
            except Exception:
                self.stop(trigger_code='dev_job_reply')
                with self.lock:
                    if self.loop_run is run and run['job'] is None:
                        self.loop_run = previous
                raise
        with self.lock:
            if run['job'] is None:
                run['job'] = job
        return self.status()

    def _refresh_loop(self, status):
        run, saved = self.loop_run, self.saved_loop
        # Keep pending and failed gripper results visible. The IPC decides
        # whether the earlier job still owns Continue.
        pose = run and run['params'].get('pose')
        returned = pose == 'travel' or pose in ('open', 'close') and (run.get('job') or {}).get('outcome') == 'succeeded'
        if (returned and isinstance(saved, dict)
                and status.get('latest_job_id') == run['job_id']
                and status.get('latest_work_id') == saved.get('job_id') != run['job_id']):
            with self.lock:
                if self.loop_run is run:
                    self.loop_run = run = None
        if not run and isinstance(saved, dict):
            ident, params = saved.get('job_id'), saved.get('params')
            if not isinstance(ident, str) or not ID.fullmatch(ident) or not isinstance(params, dict):
                return
            job = status.get('job')
            if not job or job.get('job_id') != ident:
                if not self.robot_client or not status.get('latest_job_id'):
                    return
                try:
                    job = self.robot_job_snapshot(ident)["job"]
                except OSError:
                    return
                except ValueError:
                    self.saved_loop = None  # The IPC does not have this job.
                    return
            _validate_job_evidence(job)
            step = (job.get('checkpoint') or {}).get('loop')
            if (job['job_id'] != ident or job.get('client_name') != ROBOT_OWNER
                    or not isinstance(step, dict) or step.get('transfers') != params.get('transfers')
                    or job.get('params', params) != params):
                return
            with self.lock:
                if self.loop_run is None and self.saved_loop is saved:
                    self.loop_run = dict(job_id=ident, params=params, job=job)
            return
        if not run or (run['job'] or {}).get('outcome') is not None:
            return
        job = status.get('job')
        if not job or job['job_id'] != run['job_id']:
            if status.get('latest_job_id') != run['job_id']:
                return
            job = self.robot_job_snapshot(run['job_id'])['job']
        _validate_job_evidence(job)
        with self.lock:
            if run is self.loop_run:
                run['job'] = job

    def state_sample(self):
        state = self.status()
        now, age = monotonic(), state.get('status_age_s')
        return (state.get('status'), state.get('status_time'), None if age is None else now-age,
                state['connected'], 'wired', bool(state.get('executor_job')),
                state.get('last_confirmed_station'),
                state.get('connection_started_at'), state.get('error'), now,
                state['connection_id'], state['sequence'])

    def close(self):
        self.closing.set()
        self.stop_witness_ready.set()
        self.worker.join()
        self.stop_retry_worker.join()
        self.stop_witness_worker.join()

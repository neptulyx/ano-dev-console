"""Retain Dev console actions across reloads and interrupted requests."""
import hashlib
import json
import re
import secrets
from threading import Lock

from .calibration_package import jobs

atomic_json = jobs.atomic_json


class OperatorActions:
    def __init__(self, root, on_fault):
        self.directory = root / 'executor-operator-actions'
        if self.directory.is_symlink():
            raise ValueError('Operator actions require a regular journal directory.')
        self.directory.mkdir(exist_ok=True)
        self.cursor = secrets.token_hex(16)
        self.fault = self.write_fault = None
        self.on_fault = on_fault
        self.lock, self.dispatch = Lock(), Lock()
        self.inflight = set()

    def execute(self, route, body, run, replay, *, required=False, stop=False, retry=False):
        if stop:
            # Stop uses its dedicated retry journal. An ordinary writer may be stalled.
            self.cursor = secrets.token_hex(16)
            return run()
        with self.dispatch:
            if self.fault:
                raise ValueError(self.fault)
            recovering = self.write_fault and body.get('action') in ('operator_check', 'resume', 'abort')
            staff_stop = route == 'agv' and body.get('action') == 'staff_stop'
            if self.write_fault and not recovering and not staff_stop:
                raise ValueError(self.write_fault)
            result = self._execute(route, body, run, replay, required, retry)
            if recovering:
                self.write_fault = None
            return result

    def _file_error(self, route, path, error):
        self.fault = f'{path}: {error} Preserve the operator journal and check the saved records.'
        self.on_fault(route, self.fault, technician=True)
        return ValueError(self.fault)

    def _write(self, route, path, record):
        try:
            atomic_json(path, record, sync_directory=True)
        except OSError as exc:
            self.write_fault = f'{path}: could not save the operator action. {exc}'
            self.cursor = secrets.token_hex(16)
            self.on_fault(route, self.write_fault, technician=False)
            raise ValueError(self.write_fault) from exc
        except ValueError as exc:
            raise self._file_error(route, path, exc) from exc

    def _execute(self, route, body, run, replay, required, retry):
        request_id = body.get('request_id')
        if request_id is None and not required:
            return run()
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', request_id):
            raise ValueError('Review the current controls and supply an operator request ID.')
        signature = hashlib.sha256(json.dumps([route, body], sort_keys=True).encode()).hexdigest()
        path = self.directory / (hashlib.sha256(request_id.encode()).hexdigest() + '.json')
        with self.lock:
            try:
                if not self.directory.is_dir() or self.directory.is_symlink() or path.is_symlink():
                    raise ValueError('Expected a regular operator journal.')
                entry = json.loads(path.read_text()) if path.exists() else None
                if entry is not None and (not isinstance(entry, dict) or not isinstance(entry.get('signature'), str)
                                          or not isinstance(entry.get('result', {}), dict)):
                    raise ValueError('Invalid operator journal record.')
            except (OSError, ValueError) as exc:
                raise self._file_error(route, path, exc) from exc
            if entry is not None and entry['signature'] != signature:
                raise ValueError('This operator request ID already belongs to another action.')
            if request_id in self.inflight:
                raise ValueError('This operator action is already in progress. Check status.')
            if entry is None:
                if body.get('review_cursor') != self.cursor:
                    raise ValueError('The reviewed controls changed. Refresh before sending this action.')
                self._write(route, path, dict(signature=signature))
                self.cursor = secrets.token_hex(16)
            self.inflight.add(request_id)
        try:
            if entry is not None:
                result = replay(entry.get('result'))
                if result is not None:
                    return result
                if not retry:
                    raise ValueError('Review the outcome of the original operator action before trying again.')
            result = run()
            visit = result.get('manual_visit') or {}
            stored = result.get('operator_action') or dict(job_id=visit.get('id') or body.get('job_id'), action=body.get('action'))
            self._write(route, path, dict(signature=signature, result=stored))
            return result
        finally:
            with self.lock:
                self.inflight.discard(request_id)

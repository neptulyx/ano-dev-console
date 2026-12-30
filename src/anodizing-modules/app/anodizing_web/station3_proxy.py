"""One Unix connection per station request. Only a settings load can obtain a token."""
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
import json
import re
import socket
from threading import Lock
import time
from urllib.parse import parse_qs

from .calibration_package import adapter, jobs, server as ipc

HOST = '127.0.0.1:18891'
SETTINGS = '/api/settings'
GET = {
    SETTINGS, '/api/status', '/api/tank-transfer', '/api/manual-pick-place', *adapter.TOOL_ROUTES,
    '/api/teacher-state', '/api/calibration-defaults', '/api/calibration/scenes', '/api/calibration/box-view', '/api/calibration/files', '/api/calibration-handoff', '/api/teacher-defaults',
    '/api/teacher-project', '/api/teacher-file', '/api/teacher-snapshot', '/api/teaching-image',
    '/preview/ur10e-model.json', '/preview/collision-scene.example.json',
}
POST = {'/api/execution-review', '/api/body-calibration', *adapter.JOB_ROUTES, *adapter.STOP_ROUTES, *adapter.TOOL_ROUTES, '/api/answer', '/api/tank-transfer'}
TYPES = {'application/json', 'text/plain', 'image/jpeg', 'application/octet-stream'}


class PageConnection(HTTPConnection):
    def __init__(self, path, timeout):
        super().__init__(HOST, timeout=timeout)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Index(HTMLParser):
    def __init__(self):
        super().__init__()
        self.flags = {}

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        name = fields.get('name')
        if tag == 'meta' and name in ('module-token', 'module-simulation', 'transfer-gateway'):
            if name in self.flags:
                raise ValueError
            self.flags[name] = fields.get('content')

    def settings(self, data):
        self.feed(data.decode())
        self.close()
        token = self.flags.get('module-token')
        simulation = self.flags.get('module-simulation')
        transfer = self.flags.get('transfer-gateway', 'off')
        if (not token or not re.fullmatch('[A-Za-z0-9_-]{1,128}', token)
                or simulation not in ('on', 'off') or transfer not in ('on', 'off')):
            raise ValueError
        return token, dict(simulation_enabled=simulation == 'on', tank_transfer_configured=transfer == 'on')


def allowed(path, query, method):
    if method == 'POST':
        return path in POST
    if path.startswith('/api/jobs/'):
        return jobs.ID.fullmatch(path.removeprefix('/api/jobs/'))
    if path in ('/api/teacher-state', '/api/calibration-handoff', '/api/teacher-file'):
        ids = parse_qs(query, keep_blank_values=True).get('job', [])
        return len(ids) == 1 and jobs.ID.fullmatch(ids[0])
    return path in GET


def safe_submission(path, body):
    # DirectAdapter cannot verify a managed lease, job review or motion approval.
    # The dedicated body route exists only on the managed IPC service.
    action = body.get('action')
    if path == '/api/execution-review':
        return (set(body) == {'confirmed', 'job_ids'} and body['confirmed'] is True
                and isinstance(body['job_ids'], list) and bool(body['job_ids'])
                and all(isinstance(job, str) and jobs.ID.fullmatch(job) for job in body['job_ids']))
    if path == '/api/body-calibration':
        return action in ('plan', 'collect', 'answer')
    if path == '/api/tank-transfer':
        return True  # IPC requires a simulated executor for transfer submissions.
    if path in adapter.STOP_ROUTES:
        return (action == 'stop' or (path == '/api/teacher-control' and action == 'heartbeat')
                or (path == '/api/manual-control' and action == 'cancel-unconfirmed'))
    if path == '/api/calibration':
        # The camera and pose actions only read.
        return action in ('simulate', 'scene', 'scene-read', 'scene-replace', 'scene-delete', 'scene-rename', 'tank-boxes', 'tank-check', 'item-box', 'camera-save', 'camera-delete', 'tool-save', 'tool-delete', 'preview-calibration', 'solve', 'verify',
                          'intrinsics', 'calibrate', 'camera', 'camera-preview', 'pose')
    if path == '/api/manual-pick-place':
        return action in ('prepare', 'review_repeat', 'read_travel', 'save_travel')
    if path == '/api/teaching':
        # These actions only read the camera and the robot. The IPC refuses them during a job or while armed.
        return action in ('simulate', 'read_tcp', 'configure', 'capture', 'teach', 'locate', 'save_location',
                          'capture_validation', 'review_validation')
    return path == '/api/pick-place' and body.get('mode', 'simulation') == 'simulation'


def read_submission(handler):
    if handler.headers.get_content_type() != 'application/json' or 'Transfer-Encoding' in handler.headers:
        raise ValueError
    raw = handler.read_body(ipc.MAX_BODY)
    if len(raw) != int(handler.headers['Content-Length']):
        raise ValueError
    number = ipc.finite_json_number
    body = json.loads(raw, parse_constant=number, parse_float=number)
    if not isinstance(body, dict):
        raise ValueError
    if 'job_id' in body and (not isinstance(body['job_id'], str) or not jobs.ID.fullmatch(body['job_id'])):
        raise ValueError
    return raw, body


class StationProxy:
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.tokens = {}

    def exchange(self, target, token=None, body=None):
        headers = {'Host': HOST, 'Origin': 'http://' + HOST, 'Connection': 'close'}
        if token:
            headers['X-Module-Token'] = token
        if body is not None:
            headers['Content-Type'] = 'application/json'
        connection = PageConnection(self.path, 60 if target.startswith('/api/teacher-file?') else 8)
        try:
            connection.request('GET' if body is None else 'POST', target, body, headers)
            response = connection.getresponse()
            mime = response.headers.get_content_type()
            if response.status == 403:
                return 403, 'application/json', b'{}'
            if (300 <= response.status < 400 or mime not in (TYPES if token else {'text/html'})
                    or response.length is None or response.length > (128 << 20 if token else 1 << 20)):
                raise ValueError
            data = response.read()
            if token and token.encode() in data:
                raise ValueError
            return response.status, mime, data
        finally:
            connection.close()

    def cache_token(self, enrollment, token):
        with self.lock:
            if enrollment not in self.tokens and len(self.tokens) >= 256:
                now = time.time()
                self.tokens = {key: value for key, value in self.tokens.items() if key[1] > now}
                if len(self.tokens) >= 256:
                    return False
            self.tokens[enrollment] = token
            return True

    def serve(self, handler):
        reply = handler.reply
        if (not handler.authorized(token=False) or len(handler.headers.get_all('Origin', [])) > 1
                or (handler.command == 'POST' and 'Origin' not in handler.headers)
                or not handler.operator_key_required or not handler.operator_has_key()):
            return reply(403, {'error': 'Select Sign in to use the IPC.'})
        if not self.path:
            return reply(503, {'error': 'The IPC is not connected.'})
        target = handler.path.removeprefix('/station3')
        path, _, query = target.partition('?')
        if ('#' in target or handler.requestline.split()[1] != handler.path
                or not allowed(path, query, handler.command)):
            return reply(404, {'error': 'Not found.'})
        raw = None
        if handler.command == 'POST':
            try:
                raw, body = read_submission(handler)
            except (ValueError, RecursionError):
                return reply(400, {'error': 'Check the station request.'})
            if path in adapter.STOP_ROUTES and 'job_id' not in body:
                return reply(400, {'error': 'Select the active job.'})
            if not safe_submission(path, body):
                return reply(409, {'error': 'The IPC cannot verify managed job approval. Command blocked.'})
            if path in adapter.JOB_ROUTES:
                ident = body.get('request_id')
                if not isinstance(ident, str) or not jobs.ID.fullmatch(ident):
                    return reply(400, {'error': 'Check the request ID.'})
        enrollment = handler.operator_enrollment()
        if not enrollment:
            return reply(403, {'error': 'Access has ended. Select Sign in.'})
        # operator_enrollment verified the signature and expiry of this header.
        expires = int(handler.headers['X-Operator-Enrollment'].partition('.')[0])
        enrollment = (enrollment, expires)
        try:
            with self.lock:
                token = self.tokens.get(enrollment)
            for attempt in range(2):
                if path == SETTINGS or attempt:
                    status, _, data = self.exchange('/')
                    if status == 403:
                        break
                    if status != 200:
                        raise ValueError
                    token, flags = Index().settings(data)
                    if not self.cache_token(enrollment, token):
                        return reply(503, {'error': 'The IPC has no free sessions. Try again later.'})
                    if path == SETTINGS:
                        return reply(200, flags)
                if not token:
                    break
                status, mime, data = self.exchange(target, token, raw)
                if status != 403:
                    return reply(status, data, mime)
            # A 403 can deny one action. Other tabs still need the token for Stop.
            return reply(403, {'error': 'Reload the console to use the IPC.'})
        except (HTTPException, OSError, ValueError):
            return reply(503, {'error': 'The IPC is not connected. Check the original request.'})

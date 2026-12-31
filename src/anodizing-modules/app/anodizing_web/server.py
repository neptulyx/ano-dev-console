"""Serve the AGV Dev console and load the pinned calibration pages."""
import argparse
import hmac
from http.cookies import CookieError, SimpleCookie
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import re
import secrets
from socket import INADDR_LOOPBACK
import stat
from threading import Thread
import time
from urllib.parse import parse_qs, urlsplit

from ur_pick_place.config import vector

from . import agv, agv_ble, agv_feedback, operator_approval, operator_state, station_map
from .calibration_package import adapter, server as calibration_server
from .executor_link import ExecutorLink, disconnected
from .gateway_adapter import GatewayAdapter
from .ipc_client import Client, OperatorApp
from .ipc_protocol import KEY, SPEED, SPEED_MAX, SPEED_MIN
from .job_client import DevModule
from .operator_actions import OperatorActions
from .operator_approval import read_operator_key
from .site_profile import section
from .station3_proxy import StationProxy

WEB = Path(__file__).parent / 'web'
OPERATOR_DIST = Path(__file__).parent / 'operator_dist'
OPERATOR_TYPES = calibration_server.OPERATOR_TYPES
MAX_BODY = calibration_server.MAX_BODY
OPERATOR_PATH = calibration_server.OPERATOR_PATH
MODULE_PAGES = ('/calibration', '/teaching', '/pick-place')
LOOPBACK = str(IPv4Address(INADDR_LOOPBACK))
SIMULATOR_ENROLLMENT_COOKIE = 'anodizing_simulated_operator'
OPERATOR_ENROLLMENT_SECONDS = 12 * 60 * 60
OPERATOR_HOST = 'dev.localhost'
CAMERA_DEFAULTS = ('camera_provider', 'serial', 'intrinsics', 'camera_fps', 'camera_exposure_us', 'camera_gain_db')
CALIBRATION_DEFAULTS = CAMERA_DEFAULTS + ('session', 'manifest', 'board', 'robot_ip', 'calibration', 'verification',
                                          'collision_scene', 'views', 'tilt_deg', 'roll_deg')


def calibration_defaults(profile):
    def fields(source, names):
        return {key: value for key, value in source.items() if key in names and type(value) in (str, int, float)}

    defaults = fields(profile, CALIBRATION_DEFAULTS)
    cameras = profile.get('cameras')
    if isinstance(cameras, dict):
        for provider in ('basler', 'hikrobot'):
            preset = cameras.get(provider)
            if isinstance(preset, dict) and preset.get('camera_provider') == provider:
                defaults.setdefault('cameras', {})[provider] = fields(preset, CAMERA_DEFAULTS)
    return defaults


class Server(calibration_server.Server):
    def __init__(self, port, root, *, executor_client=None, executor_stop_client=None,
                 operator_key_file=None, robot_model=None):
        self.executor_link = self.bluetooth = None
        super().__init__(port, root, robot_model=robot_model)
        try:
            self.RequestHandlerClass = Handler
            self.station = StationProxy(os.getenv('ANODIZING_STATION3_SOCKET'))
            self.operator_key = read_operator_key(operator_key_file, self.root) if operator_key_file else None
            self.stages = None
            if self.operator_key and (config := os.getenv('ANODIZING_STAGE_CLIENT')):
                from pickplace import Client as StageClient
                from threading import Lock
                self.stages = StageClient(**json.loads(Path(config).read_text()), signer=None)
                self.stage_lock = Lock()
            if self.operator_key:
                self.hosts = {f'{OPERATOR_HOST}:{self.server_port}'}
            self.bluetooth = agv_ble.Bluetooth(section(self.root, 'agv_bluetooth'),
                                                self.root / 'agv-bluetooth', self._bluetooth_write_block)
            if executor_client is not None:
                self.operator_actions = OperatorActions(self.root, self._operator_action_fault)
                robot_client = None
                robot_key_file = os.getenv('ANODIZING_ROBOT_KEY_FILE')
                if robot_key_file and getattr(executor_client, 'tls', None) is not None:
                    if Path(robot_key_file).resolve().is_relative_to(self.root):
                        raise ValueError('Store the robot key outside the application data directory.')
                    with os.fdopen(os.open(robot_key_file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK),
                                   encoding='ascii') as stream:
                        info = os.fstat(stream.fileno())
                        if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077:
                            raise ValueError('Use a private, regular robot key file.')
                        key = stream.read(62)
                    if len(key) == 62 or not KEY.fullmatch(key.strip()):
                        raise ValueError('The robot key file is invalid.')
                    robot_client = DevModule(f'https://{executor_client.host}:{executor_client.port}',
                                             key.strip(), executor_client.certificate, ('read', 'jobs', 'robot'))
                self.executor_link = ExecutorLink(
                    executor_client, self.root, bluetooth=self.bluetooth,
                    route_address=section(self.root, 'executor_link').get('route_address'),
                    stop_client=executor_stop_client, robot_client=robot_client,
                    approval_key=operator_approval.derive_key(self.operator_key or self.token.encode()))
                self.adapter = GatewayAdapter(self.executor_link, self.adapter)
            self.console_instance = self.executor_link.console_instance if self.executor_link else secrets.token_hex(16)
        except BaseException:
            self.server_close()
            raise

    def _operator_action_fault(self, route, reason, *, technician):
        if technician:
            self.executor_link.journal_fault = reason
        else:
            self.executor_link.flag_storage_failure(reason)
        Thread(target=self.executor_link.stop, kwargs={'trigger_code': 'evidence_failure'},
               daemon=True, name='katana-operator-journal-stop').start()

    def _bluetooth_write_block(self):
        return 'Settings writes are available through Wired only on this installation.'

    def linked_bluetooth_speed(self, state):
        return bool(self.executor_link and self.operator_key and self.executor_link.job_gateway
                    and state.get('dev_ack_reset') and state.get('executor_reachable') and state.get('connected'))

    def bluetooth_status(self, status=None):
        state = self.executor_link.status() if self.executor_link else disconnected()
        latest = state.get('wired_station')
        result = dict(status or self.bluetooth.status(), blocked=self._bluetooth_write_block(), max_stations=latest)
        if self.linked_bluetooth_speed(state):
            result.update(linked_speed=True, linked_speed_block=state.get('bluetooth_maintenance_block'),
                          linked_speed_recovery_id=state.get('bluetooth_recovery_id'))
            for field in result['fields']:
                if field['field'] == SPEED:
                    field.update(writable=True, minimum=SPEED_MIN, maximum=SPEED_MAX,
                                 readback=f'{agv_ble.FIELD_BLOCKS[SPEED]:02X}', undoable=False)
                    field.pop('read_only_reason', None)
        return agv_feedback.status_feedback(result, bluetooth=True)

    def server_close(self):
        if self.executor_link:
            self.executor_link.close()
        if self.bluetooth:
            self.bluetooth.close()
        super().server_close()


class Handler(calibration_server.Handler):
    def parse_request(self):
        self.began = time.monotonic()
        return super().parse_request()

    def log_request(self, code='-', size='-'):
        # The page locks its buttons during a request. The log then shows which request was slow.
        if (took := time.monotonic() - self.began) > 1:
            print(f'Slow request: {self.command} {urlsplit(self.path).path} took {took:.1f} s, status {code}', flush=True)

    def reply(self, status, body, *args, cookie=None, **kwargs):
        if isinstance(body, dict) and 'gateway_review' in body and self.operator_key_required and not self.operator_has_key():
            body.pop('gateway_review')
        self.response_cookie = cookie
        return super().reply(status, body, *args, **kwargs)

    def end_headers(self):
        if getattr(self, 'response_cookie', None):
            self.send_header('Set-Cookie', self.response_cookie)
        super().end_headers()

    def authorized(self, *, token):
        return super().authorized(token=token and not self.operator_key_required)

    def operator_asset(self, path):
        name = path.removeprefix(OPERATOR_PATH)
        try:
            if not name:
                data, _, _ = self.server.cached_asset(OPERATOR_DIST / 'index.html')
                nonce = secrets.token_urlsafe(24)
                rendered = self.render_tokens(data).replace(
                    b'__STYLE_NONCE__', nonce.encode()).replace(
                    b'__SIMULATION__', b'on' if self.simulation_enabled else b'off')
                return self.reply(200, rendered, 'text/html; charset=utf-8', style_nonce=nonce)
            mime = OPERATOR_TYPES.get(Path(name).suffix)
            if mime and Path(name).parent == Path('assets') and '..' not in Path(name).parts:
                allowlist, _, _ = self.server.cached_asset(OPERATOR_DIST / 'asset-allowlist.json')
                if name in json.loads(allowlist):
                    data, _, sha = self.server.cached_asset(OPERATOR_DIST / name)
                    return self.send_asset(data, mime, etag=f'"{sha}"',
                                           cache_control='public, max-age=31536000, immutable')
        except FileNotFoundError:
            pass
        if self.server.station.path:
            return self.reply(404, {'error': 'Not found.'})
        return super().operator_asset(path)

    @property
    def operator_key_required(self):
        return bool(getattr(self.server, 'operator_key', None))

    def render_tokens(self, data):
        token = b'' if self.operator_key_required else self.server.token.encode()
        data = data.replace(b'__TOKEN__', token)
        path = urlsplit(self.path).path
        if path in MODULE_PAGES or path == '/preview/tool-envelope.html':
            data = data.replace(b'</head>', b'<script src="/operator-auth.js"></script></head>', 1)
        if path in MODULE_PAGES:
            links = b'<a href="/dev/">AGV Dev console</a>'
            if self.operator_key_required:
                links += b' <a href="/operator-key">Sign in</a>'
            stop = (b'<button type="button" id="gateway-stop">AGV and arm Stop (software)</button>'
                    b'<output id="gateway-stop-status" role="status"></output>') if self.server.executor_link else b''
            data = data.replace(b'<body>', b'<body><nav>' + links + b'</nav>' + stop, 1)
        return data

    def _operator_signature(self, value):
        key = self.server.operator_key if self.operator_key_required else self.server.token.encode()
        origin = f'http://{self.headers["Host"]}' if self.operator_key_required else 'simulator'
        return hmac.digest(key, f'anodizing operator enrollment {origin} {value}'.encode(), 'sha256').hex()

    def operator_enrollment(self):
        if self.operator_key_required:
            supplied = self.headers.get_all('X-Operator-Enrollment', [])
            value = supplied[0] if len(supplied) == 1 else ''
        else:
            try:
                cookie = SimpleCookie(self.headers.get('Cookie', '')).get(SIMULATOR_ENROLLMENT_COOKIE)
            except CookieError:
                return None
            value = cookie.value if cookie else ''
        match = re.fullmatch(r'([0-9]{1,12})\.([a-f0-9]{32})\.([a-f0-9]{64})', value)
        if match:
            expires, ident, signature = match.groups()
            if int(expires) > time.time() and secrets.compare_digest(
                    signature, self._operator_signature(f'{expires}.{ident}')):
                return ident
        return None

    def operator_has_key(self):
        return self.operator_enrollment() is not None

    def _new_operator_enrollment(self):
        expires = int(time.time()) + OPERATOR_ENROLLMENT_SECONDS
        value = f'{expires}.{secrets.token_hex(16)}'
        return f'{value}.{self._operator_signature(value)}'

    def operator_key_page(self):
        nonce = secrets.token_urlsafe(24)
        page = b'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Sign in to the Dev console</title>
<style nonce="__STYLE_NONCE__">
body { margin: 0; background: #f3f6fa; color: #192d43; font: 1rem/1.5 system-ui, sans-serif; }
main { max-width: 26rem; margin: clamp(1rem, 12vh, 8rem) auto; background: white; border: 1px solid #cbd5e1;
       padding: clamp(1rem, 5vw, 2rem); border-radius: .8rem; }
h1 { font-size: 1.6rem; line-height: 1.25; margin: 0; }
label, button { font-weight: 650; }
input, button { display: block; box-sizing: border-box; width: 100%; min-height: 46px; font: inherit;
                border-radius: .4rem; padding: .6rem .8rem; }
input { border: 1px solid #64748b; margin: .35rem 0 1rem; }
button { font-weight: 650; background: #135398; color: white; border: 0; cursor: pointer; }
button:hover { background: #103f73; }
a { color: #135398; }
:focus-visible { outline: 3px solid #1367bb; outline-offset: 3px; }
#enrollment-status { color: #9d251e; font-weight: 600; }
p:last-child { margin-bottom: 0; }
</style>
<script src="/operator-auth.js" defer></script></head>
<body><main><h1>Sign in to the Dev console</h1>
<p id="access">Use the operator key. Access lasts up to 12 hours in this browser.</p>
<form id="operator-enrollment" method="post" action="/operator-key" autocomplete="off">
<label for="key">Operator key</label>
<input id="key" aria-describedby="access enrollment-status" name="key" type="password" maxlength="128" required spellcheck="false">
<button type="submit">Sign in</button><p id="enrollment-status" role="status"></p></form>
<p><a href="/dev/">Back to the Dev console</a></p>
</main></body></html>'''
        return self.reply(200, page.replace(b'__STYLE_NONCE__', nonce.encode()),
                          'text/html; charset=utf-8', style_nonce=nonce)

    def enroll_operator(self):
        if not self.operator_key_required:
            return self.reply(404, {'error': 'Not found.'})
        if self.headers.get('Origin') != f'http://{self.headers.get("Host")}':
            return self.reply(403, {'error': 'Request is not authorized.'})
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            return self.reply(400, {'error': 'The key is missing. Enter the operator key. Press Sign in.'})
        try:
            submitted = parse_qs(self.read_body(512).decode('ascii'), strict_parsing=True, max_num_fields=1)
            key, = submitted['key']
        except (ValueError, KeyError):
            return self.reply(400, {'error': 'The key is missing. Enter the operator key. Press Sign in.'})
        if not secrets.compare_digest(key.encode(), self.server.operator_key):
            return self.reply(403, {'error': 'The key is incorrect. Enter the operator key again. Press Sign in.'})
        return self.reply(200, {'enrollment': self._new_operator_enrollment()})

    def teacher_defaults(self):
        root = self.server.root
        found = calibration_server.teaching.defaults(root)
        settings = found['settings']
        profile = section(root, 'teacher')
        try:
            for name in ('project', 'calibration'):
                value = profile.get(name)
                if isinstance(value, str) and value.strip():
                    settings[name] = str(calibration_server.inside(root, value, required=name == 'calibration'))
            if isinstance(profile.get('robot_ip'), str):
                settings['robot_ip'] = profile['robot_ip'].strip()
            if profile.get('tcp') is not None:
                settings['tcp'] = vector(profile['tcp'], 6, 'Site profile TCP')
            if 'camera_provider' in profile:
                provider = profile['camera_provider']
                if provider not in ('realsense', 'basler', 'hikrobot'):
                    raise ValueError('Select realsense, basler or hikrobot for camera_provider.')
                settings['camera_provider'] = provider
            if profile.get('motion_model') in ('planar', 'full'):
                settings['motion_model'] = profile['motion_model']
            if isinstance(profile.get('target'), dict) and profile['target'].get('board'):
                target = dict(settings.get('target') or {}, **profile['target'])
                if target.get('board_manifest'):
                    target['board_manifest'] = str(calibration_server.inside(root, target['board_manifest']))
                settings['target'] = target
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return self.reply(400, {'error': f'The Teaching site profile is invalid. {exc}'})
        found['tanks'] = sorted(tank['id'] for tank in station_map.load(root)['tanks'])
        return self.reply(200, found)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith('/station3/'):
            return self.server.station.serve(self)
        legacy_path = path in ('/operator', '/operator/')
        if not self.authorized(token=path.startswith('/api/') and not self.operator_key_required):
            if self.operator_key_required:
                port = self.server.server_port
                address = f'http://{OPERATOR_HOST}:{port}{OPERATOR_PATH}'
                legacy_host = f'operator.localhost:{port}'
                hosts = self.headers.get_all('Host', [])
                if (legacy_path and hosts == [legacy_host]
                        and self.headers.get('Origin') in (None, f'http://{legacy_host}')):
                    # Omit the query and let the browser retain its hash route.
                    return self.reply(302, b'', location=address)
                if (path in (('/', '/agv', '/dev', OPERATOR_PATH, '/operator', '/operator/') + MODULE_PAGES)
                        and hosts in ([f'{LOOPBACK}:{port}'], [f'localhost:{port}'])):
                    notice = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Dev console moved</title>'
                              '</head><body><main><h1>Dev console moved</h1>'
                              f'<p>Open the <a href="{address}">Dev console</a> at {address}.</p></main></body></html>')
                    return self.reply(200, notice.encode(), 'text/html; charset=utf-8')
            return self._reply_action_error(path, 403, 'Request is not authorized.')
        if legacy_path or path == '/dev':
            return self.reply(302, b'', location=OPERATOR_PATH)
        if path == '/agv':
            return self.reply(302, b'', location=f'{OPERATOR_PATH}#/agv')
        operator_auth = {'required': self.operator_key_required,
                         'authorized': not self.operator_key_required or self.operator_has_key()}
        if path == '/operator-key' and self.operator_key_required:
            return self.operator_key_page()
        if path == '/api/operator-auth':
            return self.reply(200, operator_auth)
        if path.startswith(OPERATOR_PATH):
            return self.operator_asset(path)
        if path == '/':
            return self.reply(302, b'', location=OPERATOR_PATH)
        if path in MODULE_PAGES:
            return self.reply(302, b'', 'text/plain', location=f'{OPERATOR_PATH}?tab={path}')
        if path == '/operator-auth.js':
            data, mtime, _ = self.server.cached_asset(WEB / 'operator-auth.js')
            return self.send_asset(data, 'text/javascript; charset=utf-8', mtime=mtime)
        if path == '/api/agv-bluetooth':
            return self.reply(200, self.server.bluetooth_status())
        if path == '/api/robot-joints' and (link := self.server.executor_link):
            try: return self.reply(200, link.client('robot-joints'))
            except (OSError, ValueError): return self.reply(200, {'pose': None})
        if path in ('/preview/UR-MODEL-NOTICE.txt', '/preview/THREE-LICENSE.txt'):
            return self._preview_asset(path.removeprefix('/preview/'))
        if self.server.station.path and path not in (
                '/api/state', '/api/ur-power', '/api/agv-battery-history', '/api/agv'):
            return self.reply(404, {'error': 'Not found.'})
        if path == '/api/scene':
            return self.reply(200, station_map.load(self.server.root))
        if path == '/api/calibration-defaults':
            return self.reply(200, calibration_defaults(section(self.server.root, 'calibration')))
        if path == '/api/teacher-defaults':
            return self.teacher_defaults()
        if path == '/api/state':
            link = self.server.executor_link
            now = agv.monotonic()
            sample = link.state_sample() if link else (None, None, None, False, None, False, None, None, None, now, 0, 0)
            result = operator_state.project(sample, (), now)
            result['agv']['console_instance'] = self.server.console_instance
            return self.reply(200, dict(result, line_link=link.line_link.state if link else None))
        if path == '/api/ur-power':
            link = self.server.executor_link
            if link is not None:
                try:
                    # A failed UR10e status read does not change AGV reachability.
                    status = link.client('ur-power')
                    fields = ('reachable', 'mode', 'program_state', 'block', 'text', 'reason', 'actions')
                    return self.reply(200, {key: status[key] for key in fields if key in status})
                except (OSError, ValueError):
                    pass
            return self.reply(503, {'error': 'UR10e status is unavailable.'})
        if path == '/api/agv-battery-history':
            link = getattr(self.server, 'executor_link', None)
            if link is not None:
                try:
                    return self.reply(200, link.request('battery-history'))
                except (OSError, ValueError):
                    pass
            return self.reply(503, {'error': 'Battery history unavailable.'})
        if path == '/api/agv':
            if getattr(self.server, 'executor_link', None):
                state = self._executor_status()
                if (not self.operator_key_required and not self.operator_enrollment()
                        and state.get('executor_health', {}).get('simulated') is True):
                    cookie = (f'{SIMULATOR_ENROLLMENT_COOKIE}={self._new_operator_enrollment()}; '
                              f'Path=/; HttpOnly; SameSite=Strict; Max-Age={OPERATOR_ENROLLMENT_SECONDS}')
                    return self.reply(200, state, cookie=cookie)
                return self.reply(200, state)
            state = disconnected()
            state['console_instance'] = self.server.console_instance
            return self.reply(200, agv_feedback.status_feedback(state))
        return super().do_GET()

    def _executor_status(self, state=None):
        cursor = self.server.operator_actions.cursor
        original_action = (state or {}).get('operator_action')
        state = self.server.executor_link.status()
        if self.operator_key_required and not self.operator_has_key():
            state.pop('module_lease_id', None)
            state.pop('executor_session', None)
        state['stage_available'] = getattr(self.server, 'stages', None) is not None
        state['module_arm_enrolled'] = self.operator_enrollment() is not None
        if not state['module_arm_enrolled']:
            state.pop('pick_place_loop', None)
            state.pop('review_blocked', None)
            state.pop('staff_stop_available', None)
            state.pop('staff_stop_ticket', None)
        if not self.operator_key_required or not state['module_arm_enrolled']:
            state.pop('dev_holds', None)
            state.pop('dev_ack_reset', None)
            state.pop('dev_clear_stop', None)
            if (state.get('homing') or {}).get('dev_home'):
                state['homing'] = {k: v for k, v in state['homing'].items() if k != 'dev_home'}
        if original_action:
            state['operator_action'] = original_action
        return agv_feedback.status_feedback(dict(state, review_cursor=cursor, bluetooth_block=self.server.bluetooth.reason))

    def _reply_action_error(self, path, http_status, error):
        result = {'error': error}
        if path == '/api/calibration-stage' and not self.stage_attempted:
            result['before_submit'] = True
        if path in ('/api/agv', '/api/agv-bluetooth'):
            link = getattr(self.server, 'executor_link', None)
            state = link.status() if link and http_status == 400 else None
            result.update(agv_feedback.describe(error, state))
        return self.reply(http_status, result)

    def _dev_gateway_ready(self):
        link = self.server.executor_link
        client = getattr(link, 'client', None)
        path = getattr(client, 'key_path', None)
        return bool(getattr(client, 'tls', None) and getattr(client, 'key', None)
                    and (path is None or path.is_file()))

    def _dev_action(self, body):
        enrollment = self.operator_enrollment()
        if not self.operator_key_required or not enrollment:
            raise PermissionError('Select Sign in. Enter the operator key.')
        if not self._dev_gateway_ready():
            raise PermissionError('Check the gateway key and the IPC certificate.')
        link = self.server.executor_link
        if set(body) == {'reset', 'nonce'}:
            if body['reset'] == 'pause' and link.status().get('stop_unconfirmed') is not False:
                raise PermissionError('Wait for Stop confirmation.')
            if body['reset'] == 'review':
                return self.reply(200, link.dev_review(body))
        elif set(body) not in ({'joints', 'nonce', 'station'}, {'dev_home'}, {'beep_muted'}, {'stop_limits'}):
            raise ValueError('Check the Dev mode request.')
        return self.reply(200, link.client('dev-pose-bypass', body))

    def _executor_action(self, body):
        link = self.server.executor_link
        action, command = body.get('action'), body.get('command')
        arm = action == 'arm' and body.get('armed') is not False
        if action == 'claim_owner':
            if body.get('owner') == 'calibration':
                raise ValueError('Select the AGV page or robot control.')
            return link.select_owner(body)
        if action in ('reset_ack', 'clear_stop') and not self.operator_key_required:
            raise PermissionError('The Dev console needs an operator key. Check the operator key settings.')
        if (action in ('low_battery_override', 'staff_stop', 'take_back_control', 'reset_ack', 'clear_stop')
                or action == 'wired_speed' and command == 'set_speed'):
            enrollment = self.operator_enrollment()
            if not enrollment:
                raise PermissionError('Select Sign in before you confirm this action.')
            key = self.server.operator_key if self.operator_key_required else self.server.token.encode()
            return link.submit(body, browser_enrollment=enrollment, approval_key=operator_approval.derive_key(key))
        if arm and ('module_attestation' in body or body.get('executor_owner') not in (None, 'agv-page')):
            return link.submit(body, browser_enrollment=self.operator_enrollment())
        return link.submit(body)

    def read_body(self, limit):
        if hasattr(self, '_body'):
            return self._body
        return super().read_body(limit)

    def do_POST(self):
        path = urlsplit(self.path).path
        if path.startswith('/station3/'):
            return self.server.station.serve(self)
        self.stage_attempted = False
        if not self.authorized(token=not self.operator_key_required):
            return self._reply_action_error(path, 403, 'Request is not authorized.')
        if path == '/operator-key':
            return self.enroll_operator()
        if self.server.station.path and path not in (
                '/api/calibration-stage', '/api/agv', '/api/agv-bluetooth', '/api/dev-pose-bypass', '/api/ur-power'):
            return self.reply(404, {'error': 'Not found.'})
        try:
            if self.headers.get_content_type() != 'application/json':
                raise ValueError('Send application/json.')
            self._body = self.read_body(MAX_BODY)
            number = calibration_server.finite_json_number
            body = json.loads(self._body, parse_constant=number, parse_float=number)
            if not isinstance(body, dict):
                raise ValueError('Send a JSON object.')
            if path == '/api/dev-pose-bypass':
                return self._dev_action(body)
            action, command = body.get('action'), body.get('command')
            stop = (path == '/api/agv' and (action, command) == ('send', 'stop') or
                    action == 'stop' and path in adapter.STOP_ROUTES)
            if self.operator_key_required and not stop and not self.operator_has_key():
                raise PermissionError('Select Sign in to make changes.')
            if path == '/api/ur-power':
                if self.server.executor_link is None:
                    raise OSError('The IPC job gateway is unavailable.')
                return self.reply(200, self.server.executor_link.client('ur-power', body))
            if path == '/api/calibration-stage':
                client, ident = self.server.stages, body['job_id']
                if not client or not self.operator_has_key():
                    raise PermissionError('Check access to the IPC. Select Sign in if access has ended.')
                with self.server.stage_lock:
                    try:
                        if action == 'start':
                            self.stage_attempted = True
                            job = client.start(ident, body['params'])
                        elif action == 'reply':
                            job = client.reply(ident, body['prompt'], body['value'])
                        elif action == 'poll':
                            job = client.poll(ident)
                        else:
                            raise ValueError('Select a stage command.')
                    except RuntimeError as exc:
                        raise ValueError(str(exc)) from exc
                return self.reply(200, job)
            if path == '/api/agv-bluetooth':
                link = self.server.executor_link
                if (link and (action == 'recover' or action == 'write' and body.get('field') == SPEED)
                        and self.server.linked_bluetooth_speed(state := link.status())):
                    def current_enrollment():
                        enrollment = self.operator_enrollment()
                        if not enrollment:
                            raise PermissionError('Select Sign in before you change the speed with Bluetooth.')
                        return enrollment

                    current_enrollment()
                    if action == 'recover':
                        recovery_id = body.get('request_id')
                        if not isinstance(recovery_id, str) or recovery_id != state.get('bluetooth_recovery_id'):
                            raise ValueError('Review the current Bluetooth speed recovery request.')
                        begin_speed = link.prepare_bluetooth_speed(current_enrollment, recovery_id=recovery_id)
                    else:
                        begin_speed = link.prepare_bluetooth_speed(current_enrollment)
                    # Priority Stop bypasses the lock for operator actions.
                    with self.server.operator_actions.dispatch:
                        current_enrollment()
                        result = self.server.bluetooth.submit(body, begin_speed=begin_speed)
                else:
                    result = self.server.bluetooth.submit(body)
                if action == 'read' and link and self.operator_enrollment() and result.get('battery_bms') is not None:
                    try:
                        result['bms_history_saved'] = link.request('bms-sample', result['battery_bms'])['recorded']
                    except (OSError, ValueError):
                        result['bms_history_saved'] = False
                return self.reply(200, self.server.bluetooth_status(result))
            if path == '/api/agv':
                if (action, command) == ('send', 'set_speed'):
                    raise PermissionError('Setting speed requires a reviewed IPC job gateway action.')
                if not self.server.executor_link:
                    raise OSError('The IPC job gateway is unavailable.')
                link = self.server.executor_link
                def replay(result):
                    if result is None and command in ('call_station', 'resume'):
                        job_id = link.manual_request(body.get('request_id'))
                        if job_id:
                            result = dict(job_id=job_id, action=action)
                    if result is not None:
                        return dict(link.status(), operator_action=result)
                    return None
                recovery_actions = ('operator_check',)
                required = (command in ('call_station', 'resume') or action in ('claim_owner', 'low_battery_override',
                            'staff_stop', 'wired_speed', 'take_back_control', 'reset_ack', 'clear_stop')
                            or (action == 'arm' and body.get('armed') is True))
                status_read = (action == 'reconnect_stop' or (action, command) in
                               (('send', 'query_status'), ('wired_speed', 'read_speed')))
                result = (self._executor_action(body) if status_read else
                          self.server.operator_actions.execute('agv', body, lambda: self._executor_action(body),
                                                               replay, required=required or action in recovery_actions,
                                                               stop=stop, retry=action in recovery_actions))
                return self.reply(200, self._executor_status(result))
        except PermissionError as exc:
            return self._reply_action_error(path, 403, str(exc))
        except OSError as exc:
            return self._reply_action_error(path, 503, str(exc))
        except (ValueError, TypeError, KeyError) as exc:
            return self._reply_action_error(path, 400, str(exc))
        return super().do_POST()


def _executor_stop_client(root, client):
    port = section(root, 'line_network').get('stop_api_port')
    if port is None:
        return None
    if port == client.port:
        raise ValueError('Choose a separate fixed port for the Katana Stop API.')
    return OperatorApp(port, client.key, host=client.host, certificate=client.certificate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8870)
    parser.add_argument('--role', choices=('orchestrator',), default=os.getenv('ANODIZING_ROLE', 'orchestrator'))
    parser.add_argument('--executor-port', type=int, default=os.getenv('ANODIZING_EXECUTOR_PORT', '0'))
    parser.add_argument('--executor-token-file', default=os.getenv('ANODIZING_EXECUTOR_TOKEN_FILE'))
    parser.add_argument('--operator-key-file', default=os.getenv('ANODIZING_OPERATOR_KEY_FILE'))
    parser.add_argument('--executor-cert-file', default=os.getenv('ANODIZING_EXECUTOR_CERT_FILE'))
    parser.add_argument('--data-dir', default='data')
    parser.add_argument('--robot-model')
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error('Port must be 1 to 65535.')
    if args.role != 'orchestrator':
        parser.error('Use the orchestrator role for the Dev console.')
    if args.executor_port and not args.executor_token_file:
        parser.error('Configure a service token file for the IPC executor.')
    executor_client = executor_stop_client = None
    if args.executor_port:
        if args.executor_cert_file:
            if not args.operator_key_file:
                parser.error('Configure the operator browser key separately from the IPC client key.')
            address = section(args.data_dir, 'line_network').get('ipc_address')
            if not isinstance(address, str) or not address:
                parser.error('Set the IPC line-LAN address in the site profile.')
        else:
            if os.getenv('ANODIZING_DISABLE_SIMULATION') == '1':
                parser.error('Configure the pinned IPC certificate for the live executor API.')
            address = LOOPBACK
        client_type = OperatorApp if args.executor_cert_file else Client
        operator_key = Path(args.executor_token_file).read_text().strip()
        executor_client = client_type(args.executor_port, operator_key,
                                      host=address, certificate=args.executor_cert_file)
        executor_client.key_path = Path(args.executor_token_file)
        if args.executor_cert_file:
            executor_stop_client = _executor_stop_client(args.data_dir, executor_client)
    with Server(args.port, args.data_dir, executor_client=executor_client, executor_stop_client=executor_stop_client,
                operator_key_file=args.operator_key_file, robot_model=args.robot_model) as server:
        host = OPERATOR_HOST if server.operator_key else LOOPBACK
        print(f'Dev console at http://{host}:{server.server_port}{OPERATOR_PATH}', flush=True)
        try:
            server.serve_forever(poll_interval=.2)
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()

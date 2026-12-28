"""Katana's short-lived, single-use IPC approval for reviewed operator actions."""
from hashlib import sha256
import hmac
import json
import os
from pathlib import Path
import re
import stat
from time import time

from .calibration_package import jobs

ID = jobs.ID

KEY_CONTEXT = b'anodizing low-battery IPC approval key v1'
LIFETIME_S = 30
REFUSED = 'A current enrolled browser approval is required for the low-battery override.'
REQUEST_FIELDS = {
    'low_battery_override': ('enabled', 'confirmed', 'battery_percent'),
    'staff_stop': ('stop_id', 'ticket_generation', 'confirmed'),
    'wired_speed': ('connection_id', 'command', 'value', 'confirmed', 'operator', 'confirmed_at'),
    'take_back_control': ('connection_id', 'executor_owner', 'module_lease_id', 'confirmed', 'operator'),
    'reset_ack': ('connection_id', 'confirmed', 'operator'),
    'clear_stop': ('connection_id',),
    'bluetooth_speed': ('phase', 'connection_id', 'vehicle', 'field', 'old', 'value', 'a7'),
    'bluetooth_speed_recovery': ('phase', 'connection_id', 'vehicle', 'read_back', 'a7', 'confirmed', 'operator'),
}


def read_operator_key(path, root):
    error = 'Use a private, regular operator key file outside the application data directory.'
    try:
        path = Path(path)
        if path.resolve().is_relative_to(root):
            raise ValueError(error)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_nlink != 1 or info.st_size > 130:
                raise ValueError(error)
            key = stream.read(130).strip()
    except (OSError, RuntimeError) as exc:
        raise ValueError(error) from exc
    if not re.fullmatch(rb'[A-Za-z0-9_-]{32,128}', key):
        raise ValueError('The operator key file requires a generated URL-safe key of 32 to 128 characters.')
    return key


def derive_key(operator_key):
    return hmac.digest(operator_key, KEY_CONTEXT, 'sha256')


def sign_staff_stop_challenge(key, heartbeat):
    # The random IPC boot ID is the challenge. Bind proof to one controller heartbeat.
    context = ['staff-stop-readiness-v1', *(heartbeat[name] for name in ('boot', 'session', 'sequence'))]
    if 'acknowledged_manual_visit' in heartbeat:
        context.append(heartbeat['acknowledged_manual_visit'])
    return hmac.digest(key, json.dumps(context, separators=(',', ':')).encode(), 'sha256').hex()


def check_staff_stop_challenge(key, heartbeat):
    signature = heartbeat.get('staff_stop_key_proof')
    return (key is not None and isinstance(signature, str) and re.fullmatch(r'[0-9a-f]{64}', signature) is not None
            and hmac.compare_digest(signature, sign_staff_stop_challenge(key, heartbeat)))


def read_key(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode) or mode & 0o077:
            raise ValueError('Use a private, regular IPC browser approval key file.')
        value = stream.read(66)
    if not re.fullmatch(rb'[0-9a-f]{64}\n?', value):
        raise ValueError('The IPC browser approval key must contain 64 lowercase hexadecimal digits.')
    return bytes.fromhex(value.decode())


def review_id(nonce):
    return sha256(nonce.partition('/')[0].encode()).hexdigest() if isinstance(nonce, str) else None


def _signature(key, envelope, nonce, enrollment, expires, operation):
    fields = ('protocol', 'boot', 'session', 'stop_generation', 'request_id', *REQUEST_FIELDS[operation])
    values = [envelope[name] for name in fields]
    if operation == 'staff_stop' and 'robot_observed_stopped' in envelope:
        values.append(envelope['robot_observed_stopped'])
    if 'dev_reset' in envelope: values.append(envelope['dev_reset'])
    message = json.dumps([operation, nonce, enrollment, expires, *values],
                         allow_nan=False, separators=(',', ':')).encode()
    return hmac.digest(key, message, 'sha256').hex()


def seal(key, envelope, nonce, enrollment, *, operation='low_battery_override'):
    expires = int(time()) + LIFETIME_S
    return dict(enrollment=enrollment, expires=expires,
                signature=_signature(key, envelope, nonce, enrollment, expires, operation))


def verify(key, envelope, nonces, *, operation='low_battery_override'):
    action = {'staff_stop': 'staffed Stop confirmation', 'wired_speed': 'setting wired speed',
              'clear_stop': 'Clear Stop',
              'take_back_control': 'taking back control', 'reset_ack': 'resetting the AGV link',
              'bluetooth_speed': 'linked Bluetooth speed maintenance',
              'bluetooth_speed_recovery': 'Bluetooth speed recovery'}.get(operation)
    refusal = f'A current enrolled browser approval is required for {action}.' if action else REFUSED
    proof = envelope.get('browser_approval')
    ident = envelope.get('request_id')
    if (key is None or not isinstance(proof, dict) or set(proof) != {'enrollment', 'expires', 'signature'}
            or not isinstance(ident, str) or not ID.fullmatch(ident)
            or any(name not in envelope for name in REQUEST_FIELDS[operation])):
        raise ValueError(refusal)
    enrollment, expires, signature = proof['enrollment'], proof['expires'], proof['signature']
    if (not isinstance(enrollment, str) or not re.fullmatch(r'[0-9a-f]{32}', enrollment)
            or type(expires) is not int or not 0 < expires - time() <= LIFETIME_S
            or not isinstance(signature, str) or not re.fullmatch(r'[0-9a-f]{64}', signature)):
        raise ValueError(refusal)
    for nonce in nonces:
        if hmac.compare_digest(signature, _signature(key, envelope, nonce, enrollment, expires, operation)):
            return nonce
    raise ValueError(refusal)

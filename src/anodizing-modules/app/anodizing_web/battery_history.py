"""Read and validate IPC battery history."""
import json


SAMPLE_SECONDS = 300


HISTORY_SECONDS = 10 * 86400


MAX_POINTS = HISTORY_SECONDS // SAMPLE_SECONDS


MAX_BYTES = 768 * 1024


INTEGER_FIELDS = {
    'version': (0, 65535), 'cycles': (0, 65535), 'status_raw': (0, 65535),
    'max_temperature_c': (0, 255), 'min_temperature_c': (-128, 127),
}


DECIMAL_FIELDS = {'current_a': (-3276.8, 3276.7), 'capacity_ah': (0, 3276.7)}


def validate_bms(sample):
    if (not isinstance(sample, dict) or sample.keys() != INTEGER_FIELDS.keys() | DECIMAL_FIELDS.keys()
            or not all(type(sample[key]) is int and low <= sample[key] <= high
                       for key, (low, high) in INTEGER_FIELDS.items())
            or not all(type(sample[key]) in (int, float) and low <= sample[key] <= high
                       for key, (low, high) in DECIMAL_FIELDS.items())):
        raise ValueError('Invalid BMS reading.')


def read_history(stream):
    raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Battery history exceeds its size limit.')
    try:
        data = json.loads(raw)
    except RecursionError as exc:
        raise ValueError('Invalid battery history.') from exc
    if (not isinstance(data, dict) or not {'sample_seconds', 'points'} <= data.keys()
            or data.keys() - {'sample_seconds', 'points', 'bms_samples'}
            or type(data['sample_seconds']) is not int or data['sample_seconds'] != SAMPLE_SECONDS
            or not isinstance(data['points'], list) or len(data['points']) > MAX_POINTS):
        raise ValueError('Invalid battery history.')
    last_bucket = -1
    for point in data['points']:
        if (not isinstance(point, list) or len(point) != 4 or type(point[0]) is not int
                or not 0 <= point[0] < 2**53 or point[0] // SAMPLE_SECONDS <= last_bucket
                or type(point[1]) is not int or not 0 <= point[1] <= 100
                or point[2] not in (None, 'steady', 'charging', 'in_use') or type(point[3]) is not bool):
            raise ValueError('Invalid battery history point.')
        last_bucket = point[0] // SAMPLE_SECONDS
    samples = data.get('bms_samples', [])
    if not isinstance(samples, list) or len(samples) > MAX_POINTS:
        raise ValueError('Invalid BMS history.')
    last_bucket = -1
    for sample in samples:
        if not isinstance(sample, dict):
            raise ValueError('Invalid BMS history sample.')
        fields = dict(sample)
        stamp = fields.pop('observed_at', None)
        if type(stamp) is not int or not 0 <= stamp < 2**53 or stamp // SAMPLE_SECONDS <= last_bucket:
            raise ValueError('Invalid BMS history timestamp.')
        validate_bms(fields)
        last_bucket = stamp // SAMPLE_SECONDS
    return data

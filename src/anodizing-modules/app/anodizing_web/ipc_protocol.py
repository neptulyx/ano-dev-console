"""IPC reply and admission fields used by the Dev console."""
import math
import re
from threading import TIMEOUT_MAX

from . import agv
from .agv import RECIPE_STALE_S, station_limit
from .calibration_package import jobs

ID = jobs.ID


DEV_STOPS = ('dev_arm_timeout', 'dev_arm_reply', 'dev_job_save', 'dev_job_reply', 'dev_teaching_lost')
CONTROLLER_STOP_CODES = ('evidence_failure', 'operator_check', 'programme_stop', *DEV_STOPS)


TOOL_JOBS = {'robot_mcu': 'mcu', 'robot_tool_power': 'tool_power'}

NAME = re.compile(r'[a-z][a-z0-9_-]{0,63}')


KEY = re.compile(r'([A-Za-z0-9_-]{16})\.[A-Za-z0-9_-]{43}')

PROTOCOL = 2


STOP_PROOF_VERSION = 3


HEARTBEAT_S = 1


LOW_BATTERY_HARD_FLOOR = 5
LOW_BATTERY_OVERRIDE_S = 15 * 60


STOP_TRIGGER_CODES = {
    'operator_stop', 'raw_stop', 'controller_lease_expired', 'module_heartbeat_expired', 'module_arm_expired',
    'raw_grant_expired', 'link_gap', 'agv_obstacle', 'agv_fault', 'no_arrival',
    'no_acknowledgement', 'travel_gate', 'low_battery', 'wire_write_failed',
    'executor_restart', 'travel_window_expired', 'pose_evidence_lost', 'tank_evidence_lost',
    'position_lost', 'agv_external_stop', 'agv_did_not_start',
    'ur_emergency_stop', 'ur_protective_stop', 'ur_feedback_lost',
    *CONTROLLER_STOP_CODES,
}


MODULE_ATTESTATION_S = 30 * 60
LIST_ARM_S = 4 * 60 * 60


STATION_CONFIRMATION = ('Give a fresh confirmation for this station call. '
                        '"I am at the e-stop, the arm is folded, and the path and tank equipment are clear."')


RESUME_SCOPE_REQUIRED = 'Use Call station N for supervised wired travel.'


class AdmissionRefused(ValueError):
    def __init__(self, job_id, reason):
        super().__init__(reason)
        self.job_id = job_id


def stop_binding(report):
    return {key: report[key] for key in ('stop_id', 'generation', 'boot')}


def valid_stop_trigger(trigger):
    return (isinstance(trigger, dict) and set(trigger) == {'code', 'client', 'station', 'utc'}
            and isinstance(trigger['code'], str) and trigger['code'] in STOP_TRIGGER_CODES
            and (trigger['client'] is None or isinstance(trigger['client'], str) and NAME.fullmatch(trigger['client']))
            and (trigger['station'] is None or type(trigger['station']) is int and 1 <= trigger['station'] <= 255)
            and isinstance(trigger['utc'], str)
            and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+00:00', trigger['utc']))


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def check_manual_feedback(state, battery_floor, station=None, *, above_floor=False, resume=False, allow_paused=False):
    if station is not None and state.get('halt_pending'):
        raise ValueError('Wait for the AGV Stop to finish.')
    if state.get('connected') is not True or state.get('stale') is True:
        raise ValueError('Manual travel requires fresh AGV status.')
    check_manual_report(state.get('status') or {}, state.get('status_age_s'), battery_floor, station,
                        above_floor=above_floor, resume=resume, allow_paused=allow_paused)


def check_manual_report(report, age, battery_floor, station, *, above_floor=False, resume=False, allow_paused=False):
    if not finite(age) or not 0 <= age < RECIPE_STALE_S:
        raise ValueError('Manual travel requires fresh AGV status.')
    if report.get('command_stop') is True:
        raise ValueError(agv.DEVICE_STOP)
    fault = report.get('fault_code')
    if type(fault) is not int or fault != 0:
        raise ValueError(f'Clear AGV fault {fault} before manual travel.')
    if report.get('obstacle_stop') is not False:
        raise ValueError('Clear the AGV obstacle stop before manual travel.')
    if battery_floor is not None:
        check_manual_battery(report.get('battery_percent'), battery_floor, above_floor=above_floor)
    if resume and report.get('paused') is not True:
        raise ValueError('Resume requires Pause.')
    if (resume or (allow_paused and station is not None)) and report.get('paused') is True:
        target = agv.paused_target(report)
        if target is None or station is None:
            raise ValueError(agv.RESUME_FEEDBACK_WAIT)
        if station != target:
            raise ValueError(f'Paused on the way to station {target}. Call {target} first.')
        current = report.get('current_station')
        if resume and (type(current) is not int or not 1 <= current <= station_limit(report.get('max_stations'))):
            raise ValueError('Check the AGV position.')
        if station == current and report.get('station_arrival') is not True:
            raise ValueError(agv.OFF_MARKER_TARGET)
    if station is not None:
        maximum = station_limit(report.get('max_stations'))
        if report.get('mode') != 2 or not 1 <= station <= maximum:
            learned = f'1 to {maximum}' if maximum else 'no callable stations'
            raise ValueError(f'Choose a station in the learned range ({learned}) with station-call mode enabled. '
                             f'The request was for station {station}, mode {report.get("mode")}.')


def check_manual_battery(battery, floor, *, above_floor=False):
    minimum = max(LOW_BATTERY_HARD_FLOOR, floor)
    if not finite(battery) or not minimum <= battery <= 100:
        raise ValueError(f'AGV battery reading is {battery!r}. Verify at least {minimum:g}% before travel.')
    if above_floor and battery == floor:
        raise ValueError('AGV battery must be above the floor on the operator-checked track.')


def check_manual_attestation(attestation, station, *, now):
    fields = {'id', 'station', 'confirmed_at'}
    if (not isinstance(attestation, dict) or set(attestation) != fields
            or not isinstance(attestation['id'], str) or not ID.fullmatch(attestation['id'])
            or type(attestation['station']) is not int or attestation['station'] != station
            or not finite(attestation['confirmed_at']) or not 0 <= now - attestation['confirmed_at'] < 30):
        raise ValueError(STATION_CONFIRMATION)


def validate_measured_rows(result, checkpoint):
    """Validate both copies of measured rows without filling absent evidence."""
    if not isinstance(result, dict) or (checkpoint is not None and not isinstance(checkpoint, dict)):
        raise ValueError('Malformed executor result or checkpoint.')
    rows = result.get('steps', [])
    saved = (checkpoint or {}).get('steps')
    for collection in (rows,) if saved is None else (rows, saved):
        if not isinstance(collection, list):
            raise ValueError('Malformed executor measured rows.')
        for row in collection:
            if (not isinstance(row, dict) or type(row.get('inspection')) is not bool
                    or not all(isinstance(row.get(key), str) and row[key] for key in ('id', 'tank'))
                    or not all(finite(row.get(key)) for key in ('placed_s', 'lift_s', 'dwell_s'))
                    or not isinstance(row.get('limits'), dict) or 'air' not in row['limits']
                    or 'air_s' not in row
                    or any(row.get(key) is not None and (not finite(row[key]) or row[key] < 0)
                           for key in ('air_s', 'incoming_air_s'))):
                raise ValueError('Malformed executor measured row.')
            placed, lifted, dwell = (row[key] for key in ('placed_s', 'lift_s', 'dwell_s'))
            plc = row.get('plc')
            if (not isinstance(plc, dict) or type(plc.get('cycle')) is not int or plc['cycle'] < 1
                    or plc.get('done') is not True or plc.get('basket_present') is not True
                    or plc.get('equipment_on') is not False
                    or not all(finite(plc.get(key)) for key in ('done_s', 'sample_s', 'elapsed_s'))
                    or not 0 <= placed <= plc['done_s'] <= plc['sample_s'] <= lifted
                    or plc['elapsed_s'] < 0 or dwell < 0
                    or not math.isclose(dwell, lifted - placed, rel_tol=0, abs_tol=.001)):
                raise ValueError('Contradictory PLC completion or measured dwell evidence.')
    if saved is None:
        if rows:
            raise ValueError('Measured rows are missing their checkpoint copy.')
        return
    if saved:
        effects = checkpoint.get('confirmed')
        if not isinstance(effects, list):
            raise ValueError('Measured rows are missing their confirmed effects.')
        measurements = {
            name: [entry.get('evidence') for entry in effects
                   if isinstance(entry, dict) and entry.get('effect') == name]
            for name in ('place', 'dwell', 'lift')
        }
        if any(len(items) < len(saved) for items in measurements.values()):
            raise ValueError('Measured rows are missing a placement, PLC sample or lift.')
        for row, placement, plc, lift in zip(saved, measurements['place'], measurements['dwell'],
                                            measurements['lift']):
            if (not isinstance(placement, dict) or not isinstance(lift, dict)
                    or placement.get('start_s') != row['placed_s'] or placement.get('done') is not False
                    or placement.get('basket_present') is not True or placement.get('cycle') != row['plc']['cycle']
                    or plc != row['plc'] or lift.get('lift_s') != row['lift_s']
                    or lift.get('location') not in ('input', 'park', 'transfer', 'output')):
                raise ValueError('Measured rows disagree with the confirmed placement, PLC sample or lift.')
    if rows == saved:
        return
    # A later parked exposure updates the result after the lift checkpoint was saved.
    if (result.get('open_air') and rows and len(rows) == len(saved) and rows[:-1] == saved[:-1]
            and saved[-1]['air_s'] is None and (not saved[-1]['inspection'] or rows[-1]['inspection'])
            and dict(rows[-1], air_s=None, inspection=saved[-1]['inspection']) == saved[-1]):
        return
    raise ValueError('Result and checkpoint disagree on measured rows.')


def heartbeat_interval(interval, expiry):
    if not (finite(interval) and finite(expiry) and 0 < interval < expiry <= TIMEOUT_MAX):
        raise ValueError('Set finite positive heartbeat and lease intervals with heartbeat shorter than lease.')
    return interval

WINDOW_S = 120


SPEED = '7D'


SPEED_MIN = agv.ARGUMENTS['set_speed']['min']


SPEED_MAX = agv.ARGUMENTS['set_speed']['max']

def stopped(status):
    return status.get('stopped') is True and status.get('actual_speed_m_h') == 0

AUTOMATIC = ('plan', 'collect', 'replay')


DEVICE_ACTIONS = ('pose', 'camera', 'camera-preview', 'manual', *AUTOMATIC)


JOB_FIELDS = ('action', 'station', 'session', 'verification', 'fit_session', 'calibration')

PICK_PLACE_FIELDS = ('station', 'action', 'reference_version', 'initial_item_state',
                  'operator_path_approved', 'tcp_confirmed', 'held_envelope_confirmed')

TEACHING_FIELDS = {
    'configure': ('settings',), 'capture': ('project', 'tank'),
    'teach': ('project', 'marker_unchanged'), 'locate': ('project',),
    'capture_validation': ('project',),
    'review_validation': ('project', 'capture_id', 'result', 'measured_error_mm'),
    'validate_move': ('project', 'capture_id', 'path_confirmed'),
    'return_observation': ('project', 'path_confirmed'),
    'vertical_descent': ('project', 'alignment_job_id', 'alignment_capture_id',
                         'marker_unchanged', 'operator_path_approved', 'operator_vertical_approved', 'tcp_confirmed'),
}

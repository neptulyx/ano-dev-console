"""AGV protocol fields and status helpers used by the Dev console."""
from datetime import datetime, timezone
import time
from time import monotonic


STALE_AFTER = 5


RECIPE_STALE_S = 3


SUPERVISED_SPEED_CAP_M_H = 1500


ARGUMENTS = {
    'set_speed': {'min': 500, 'max': SUPERVISED_SPEED_CAP_M_H, 'default': 500, 'label': 'Speed (m/h)'},
    'call_station': {'min': 1, 'max': 255, 'default': 1, 'label': 'Station number'},
}


ACK_RESET_INTERRUPTED = 'The quiet AGV check was interrupted. Stay at the e-stop and review the link before trying again.'


CALL_ACK_UNAVAILABLE = 'A prior wired acknowledgement is unresolved. Ask a technician to recover the AGV link.'


DEVICE_STOP = 'AGV stopped by its own controls (remote/app/panel).'


NOT_STARTED = 'AGV did not start. Check the AGV and its controls, then review the Stop before trying again.'


OFF_MARKER_TARGET = 'AGV is off its remembered target marker. Re-home the AGV before calling that station.'


REHOME = 'Position lost. Re-home the AGV at station 1 and complete the staffed Stop and Operator check.'


RESUME_FEEDBACK_WAIT = 'Waiting for fresh AGV feedback, try again.'


LINK_LOST = 'Link lost. The AGV may still be moving. Use its e-stop if needed.'


WIRED_FEEDBACK_LOST = 'Wired AGV feedback was lost.'


COMMANDS = {
    'read_speed': ('Read speed', '21 7D 02'),
    'set_speed': ('Set speed', '23 7D 00 00'),
    'forward': ('Forward', '23 87 01 00'),
    'reverse': ('Reverse', '23 87 02 00'),
    'stop': ('Stop', '23 87 04 00'),
    'call_station': ('Call station', '23 9D 00 00'),
    'pause': ('Pause', '23 5B 01 00'),
    'resume': ('Resume', '23 5B 02 00'),
    'rotate_clockwise': ('Rotate 180° clockwise', '23 68 01 00'),
    'rotate_counterclockwise': ('Rotate 180° counterclockwise', '23 68 02 00'),
    'attachment_raise': ('Roller forward / raise (only if fitted)', '23 69 01 00'),
    'attachment_lower': ('Roller reverse / lower (only if fitted)', '23 69 02 00'),
    'attachment_stop': ('Roller stop (only if fitted)', '23 69 03 00'),
    'query_status': ('Query status', '26 FF'),
}
URGENT = {'stop', 'pause'}
READS = {'query_status', 'read_speed'}


def commissioning_commands():
    return [dict(name=name, label=label, payload=payload, argument=ARGUMENTS.get(name),
                 motion=name not in URGENT and name not in READS)
            for name, (label, payload) in COMMANDS.items()]


def station_limit(learned_legs):
    # The start counts as a station, and the target occupies one byte.
    maximum = ARGUMENTS['call_station']['max']
    if type(learned_legs) is not int or not 1 <= learned_legs <= maximum:
        return 0
    return min(learned_legs + 1, maximum)


def arrived_station(status):
    station = status.get('current_station')
    if (type(station) is int and status.get('mode') == 2
            and 1 <= station <= station_limit(status.get('max_stations', 0))
            and status.get('station_arrival') is True and status.get('stopped') is True
            and status.get('actual_speed_m_h') == 0 and status.get('fault_code') == 0
            and status.get('obstacle_stop') is False):
        return station
    return None


def paused_target(status):
    target = status.get('target_station')
    if (type(target) is int and status.get('mode') == 2
            and 1 <= target <= station_limit(status.get('max_stations'))
            and status.get('paused') is True and status.get('stopped') is True
            and status.get('actual_speed_m_h') == 0):
        return target
    return None


def timestamp(utc=None):
    if utc is not None:
        return datetime.fromtimestamp(utc, timezone.utc).isoformat()
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')


def feedback_clock():
    clock = getattr(time, 'CLOCK_BOOTTIME', None)
    return monotonic() if clock is None else time.clock_gettime(clock)

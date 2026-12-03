"""Validate the station and tank map in the site profile."""
import math
import re

from .site_profile import finite_numbers, section


TANK_ID = re.compile(r'Tank(?:0[1-9]|[1-9][0-9])')


STATUS_KEY = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,63}')


def read_track(value):
    start = finite_numbers(value['start_m'], 3)
    end = finite_numbers(value['end_m'], 3)
    length = math.dist(start, end)
    stations = value['stations_m']
    if not math.isfinite(length) or start[::2] == end[::2] or not isinstance(stations, dict) or not stations:
        raise ValueError('Enter track endpoints and stations.')
    for station, distance in stations.items():
        if (not re.fullmatch(r'[1-9][0-9]{0,2}', station) or int(station) > 255
                or type(distance) not in (int, float) or not 0 <= distance <= length):
            raise ValueError('Enter a valid station and distance along the track.')
    if len(set(stations.values())) != len(stations):
        raise ValueError('Enter a distinct distance for each station.')
    return dict(start_m=start, end_m=end, stations_m=stations)


def read_tanks(items):
    tanks = {}
    for item in items:
        ident, key = item['id'], item.get('status_key')
        if not TANK_ID.fullmatch(ident) or ident in tanks or (key is not None and not STATUS_KEY.fullmatch(key)):
            raise ValueError('Enter unique tank IDs and valid status keys.')
        label = item.get('label', f'Tank {int(ident[4:])}')
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 60:
            raise ValueError('Enter a short tank label.')
        tanks[ident] = dict(id=ident, label=label.strip(), anchor_m=finite_numbers(item['anchor_m'], 3),
                            status_id=f'line.{key}' if key else None)
    return list(tanks.values())


def load(root):
    profile = section(root, 'scene')
    result = dict(track=None, tanks=[])
    for name, read in (('track', read_track), ('tanks', read_tanks)):
        try:
            result[name] = read(profile[name])
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError):
            pass
    return result

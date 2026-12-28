"""Checks that span the console and the pinned calibration submodule."""
from pathlib import Path
import re
import runpy

ROOT = Path(__file__).parents[4]
MODULES = ROOT / 'calibration/src/anodizing-modules'
# The IPC supplies these texts.
IPC_SCREEN = {'No signal', 'UR10e: no signal (Dev mode)', 'Confirm hold', 'Abort job', 'Discard arrival'}
# The console never sends these actions to the station. They move the robot or need the pendant.
BLOCKED = {'/api/teaching': {'vertical_descent', 'validate_move', 'return_observation'},
           '/api/calibration': {'manual', 'replay', 'plan', 'collect'},
           '/api/manual-pick-place': {'PICK', 'PLACE', 'TRAVEL', 'REPEAT'}}


def test_documents_match_the_pages():
    check = runpy.run_path(str(MODULES / 'app/test/test_docs.py'))['problems']
    folders = [name + part for name in ('src/anodizing-modules/', 'calibration/src/anodizing-modules/') for part in ('operator-ui', 'app', 'vendor/ur10e-handeye/src')]
    assert not list(check(ROOT, ['README.md', 'docs/MANUAL.md'], folders, IPC_SCREEN))


def test_proxy_decides_each_station_action():
    from anodizing_web.station3_proxy import safe_submission

    for path, blocked in BLOCKED.items():
        code = (MODULES / f'app/anodizing_web/{path.rsplit("/", 1)[1].replace("-", "_")}.py').read_text().replace('"', "'")
        actions = set(re.findall(r"action == '([\w-]+)'", code))
        for group in re.findall(r'action (?:not )?in \(([^)]*)\)', code):
            actions |= set(re.findall(r"'([\w-]+)'", group))
        passed = {action for action in actions if safe_submission(path, {'action': action})}
        assert not passed & blocked
        assert actions - {'heartbeat', 'stop'} == passed | blocked, 'Add the new action to safe_submission or to BLOCKED.'

"""Load the pinned calibration checkout as a separate Python package."""
from importlib import import_module
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[4]
PACKAGE = ROOT / 'calibration/src/anodizing-modules/app/anodizing_web'
if not (PACKAGE / '__init__.py').is_file():
    raise RuntimeError('Initialize the calibration submodule before you start the Dev console.')

spec = spec_from_file_location('console_calibration', PACKAGE / '__init__.py')
package = module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)

server = import_module('console_calibration.server')
adapter = import_module('console_calibration.adapter')
jobs = import_module('console_calibration.jobs')

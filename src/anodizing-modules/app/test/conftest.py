import tempfile

import pytest


@pytest.fixture(scope='session', autouse=True)
def isolated_app_runtime(tmp_path_factory):
    # The service takes a per-user lock in the temporary directory.
    runtime = str(tmp_path_factory.mktemp('app-runtime'))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tempfile, 'tempdir', runtime)
        patch.setenv('TMPDIR', runtime)
        yield

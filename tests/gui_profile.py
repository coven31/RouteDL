"""Qt-тесты работают в пустом временном профиле, даже при прямом запуске из portable."""
import os
from pathlib import Path
import tempfile
from unittest import mock

import routedl_config
import routedl_gui


def isolate(test):
    profile = Path(test.enterContext(tempfile.TemporaryDirectory(prefix="routedl-qt-")))
    test.enterContext(mock.patch.dict(os.environ, ROUTEDL_DATA_DIR=str(profile), ROUTEDL_DOWNLOADS=""))
    test.enterContext(mock.patch.object(routedl_config, "CFG_PATH", str(profile / "routedl.json")))
    test.enterContext(mock.patch.object(routedl_gui, "QUEUE", str(profile / "queue.json")))
    return profile

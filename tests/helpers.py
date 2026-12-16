"""Shared test setup: isolated XDG directories and a temporary store."""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from goodbot import config as config_module
from goodbot.store import Store


class TempHome(unittest.TestCase):
    """Give each test private config, data and projects directories."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="goodbot-test-"))
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp / "config"),
                                               "XDG_DATA_HOME": str(self.tmp / "data")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.projects_dir = self.tmp / "projects"
        self.config = config_module.Config(projects_dir=str(self.projects_dir), approval="auto",
                                           sandbox="auto", command_timeout=20)
        self.store = Store(config_module.data_dir() / "goodbot.sqlite3")

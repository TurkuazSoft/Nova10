# Dosya Yolu: REPO_ROOT/tools/test_native_worker_commands.py
# Amac: Native worker launcher komut cozumleme regresyonu
# Test - Python
# Version: 0.1.0
# Aciklama: Sabit profiller, trusted root ve fail-closed native host secimi.
# Bagimli Oldugu Katman: Tool | Test

import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools.bundled_worker_commands import (
    INTERNAL_WORKER_MODE, WORKER_ENTRYPOINTS, bundled_worker_commands,
)


class NativeWorkerCommandsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.config = self.root / "config"
        self.config.mkdir()
        self.host = self.root / "nova10-fixture"
        self.host.touch()
        self.profiles = {profile: ref for profile, (ref, _) in WORKER_ENTRYPOINTS.items()}
        for _, file_name in WORKER_ENTRYPOINTS.values():
            (self.root / file_name).touch()
        config = patch("tools.application_paths.default_config_directory", return_value=str(self.config))
        config.start()
        self.addCleanup(config.stop)

    def test_default_commands_unchanged(self):
        commands = bundled_worker_commands(str(self.config), self.profiles)
        for profile, (_, file_name) in WORKER_ENTRYPOINTS.items():
            self.assertEqual(commands[profile], (
                sys.executable, "-E", "-s", "-B", str(self.root / file_name),
            ))

    def test_native_commands_select_only_fixed_profiles(self):
        commands = bundled_worker_commands(str(self.config), self.profiles,
                                          native_worker_host=str(self.host))
        for profile in WORKER_ENTRYPOINTS:
            self.assertEqual(commands[profile], (
                str(self.host), INTERNAL_WORKER_MODE, profile,
                "--app-root", str(self.root), "--python", sys.executable,
            ))

    def test_invalid_native_host_never_falls_back(self):
        for invalid in ("", "relative", str(self.root), str(self.root / "missing")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(
                ValueError, "NOVA10_NATIVE_WORKER_HOST_INVALID",
            ):
                bundled_worker_commands(str(self.config), self.profiles,
                                        native_worker_host=invalid)

    def test_unknown_profile_rejected(self):
        with self.assertRaisesRegex(ValueError, "NOVA10_WORKER_PROFILES_INVALID"):
            bundled_worker_commands(str(self.config), {**self.profiles, "other": "unknown"},
                                    native_worker_host=str(self.host))

    def test_missing_worker_rejected_before_launch(self):
        (self.root / "goal_worker.py").unlink()
        with self.assertRaisesRegex(ValueError, "NOVA10_WORKER_ENTRYPOINT_UNAVAILABLE"):
            bundled_worker_commands(str(self.config), self.profiles,
                                    native_worker_host=str(self.host))

    def test_external_config_rejected(self):
        with self.assertRaisesRegex(ValueError, "NOVA10_WORKER_EXTERNAL_CONFIG_UNSUPPORTED"):
            bundled_worker_commands(str(self.root / "external"), self.profiles,
                                    native_worker_host=str(self.host))


if __name__ == "__main__":
    unittest.main()

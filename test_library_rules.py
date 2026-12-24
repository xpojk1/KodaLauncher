import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app.services.version_download_service as download_module
from app.services.version_download_service import _is_library_compatible


class TestLibraryCompatibility(unittest.TestCase):

    def test_without_rules_is_compatible(self):
        self.assertTrue(_is_library_compatible({}, "windows", "x86_64"))

    def test_empty_rules_are_compatible(self):
        self.assertTrue(_is_library_compatible(
            {"rules": []}, "windows", "x86_64"
        ))

    def test_windows_allow(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}}
        ]}
        self.assertTrue(_is_library_compatible(lib, "windows", "x86_64"))

    def test_windows_excluded_on_linux(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}}
        ]}
        self.assertFalse(_is_library_compatible(lib, "linux", "x86_64"))

    def test_linux_allow(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "linux"}}
        ]}
        self.assertTrue(_is_library_compatible(lib, "linux", "x86_64"))

    def test_architecture_mismatch(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}, "arch": "x86_64"}
        ]}
        self.assertFalse(_is_library_compatible(lib, "windows", "arm64"))

    def test_architecture_match(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}, "arch": "x86_64"}
        ]}
        self.assertTrue(_is_library_compatible(lib, "windows", "x86_64"))

    def test_last_matching_rule_wins(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}},
            {"action": "disallow", "os": {"name": "windows"}}
        ]}
        self.assertFalse(_is_library_compatible(lib, "windows", "x86_64"))

    def test_non_matching_rule_does_not_override(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "windows"}},
            {"action": "disallow", "os": {"name": "linux"}}
        ]}
        self.assertTrue(_is_library_compatible(lib, "windows", "x86_64"))

    def test_no_matching_rule_is_incompatible(self):
        lib = {"rules": [
            {"action": "allow", "os": {"name": "macos"}}
        ]}
        self.assertFalse(_is_library_compatible(lib, "windows", "x86_64"))


class TestDownloadLibraries(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = download_module.VersionDownloadService(
            base_dir=self.temp.name
        )
        self.version = SimpleNamespace(
            id="test-version",
            libraries=[]
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_incompatible_library_is_skipped(self):
        self.version.libraries = [{
            "name": "example:library:1.0",
            "rules": [
                {"action": "allow", "os": {"name": "linux"}}
            ],
            "downloads": {
                "artifact": {"url": "https://example.com/lib.jar"}
            }
        }]

        with patch.object(download_module, "_download_to_temp") as download:
            result = self.service.download_libraries(
                self.version, target_os="windows"
            )

        self.assertEqual(result, ("",))
        download.assert_not_called()

    def test_library_without_downloads(self):
        self.version.libraries = [{
            "name": "example:library:1.0"
        }]

        result = self.service.download_libraries(self.version)

        self.assertEqual(result, ("",))

    def test_existing_verified_file_returns_skipped(self):
        lib = {
            "name": "example:library:1.0",
            "downloads": {
                "artifact": {
                    "url": "https://example.com/lib.jar"
                }
            }
        }
        self.version.libraries = [lib]

        safe_name = "example_library_1.0"
        lib_dir = os.path.join(self.temp.name, safe_name)
        os.makedirs(lib_dir)

        with open(os.path.join(lib_dir, "lib.jar"), "wb") as f:
            f.write(b"test")

        with patch.object(
            download_module, "_verify_file", return_value=True
        ), patch.object(download_module, "_download_to_temp") as download:
            result = self.service.download_libraries(self.version)

        self.assertEqual(result, (download_module.SKIPPED,))
        download.assert_not_called()

    def test_compatible_library_download_simulated(self):
        self.version.libraries = [{
            "name": "example:library:1.0",
            "downloads": {
                "artifact": {
                    "url": "https://example.com/lib.jar"
                }
            }
        }]

        def fake_download(url, timeout, dest_dir):
            os.makedirs(dest_dir, exist_ok=True)
            path = os.path.join(dest_dir, "_fake.download")
            with open(path, "wb") as f:
                f.write(b"simulated")
            return path

        with patch.object(
            download_module, "_download_to_temp",
            side_effect=fake_download
        ), patch.object(
            download_module, "_verify_file", return_value=True
        ):
            result = self.service.download_libraries(self.version)

        self.assertEqual(len(result), 1)
        self.assertTrue(os.path.isfile(result[0]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
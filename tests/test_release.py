import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile
from tools.build_release import ROOT, build, screen, ASSETS


class ReleaseTests(unittest.TestCase):
    def test_reproducible_complete_and_no_private_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = build(Path(tmp) / "a")
            b = build(Path(tmp) / "b")
            self.assertEqual(a, b)
            blueprint = "blueprints/automation/scc/goe_unplug_lock.yaml"
            for artifact in a["artifacts"]:
                with ZipFile(Path(tmp) / "a" / artifact["file"]) as archive:
                    self.assertEqual(archive.read(blueprint), (ROOT / blueprint).read_bytes())
            with ZipFile(Path(tmp) / "a" / a["artifacts"][0]["file"]) as z:
                names = z.namelist()
                self.assertEqual(len([x for x in names if x.startswith("www/")]), len(ASSETS))
                self.assertIn("custom_components/carcharge_observer/manifest.json", names)
                self.assertFalse(any("session.jsonl" in x or "__pycache__" in x for x in names))
                manifest = json.loads(z.read("custom_components/carcharge_observer/manifest.json"))
                self.assertEqual(manifest["version"], a["version"])
                for asset in ASSETS:
                    self.assertEqual(
                        z.read("custom_components/carcharge_observer/frontend/" + asset),
                        z.read("www/carcharge/" + asset),
                    )
            with ZipFile(Path(tmp) / "a" / a["artifacts"][1]["file"]) as z:
                hacs = json.loads(z.read("hacs.json"))
                self.assertTrue(hacs["hide_default_branch"])
                self.assertEqual(hacs["homeassistant"], "2026.12.2")
                self.assertFalse(hacs.get("zip_release", False))

    def test_private_material_and_path_traversal_rejected(self):
        for text in ("192." + "168.1.1", "Bearer " + "x" * 30, "C:" + "/Users/example/token"):
            with self.assertRaises(ValueError):
                screen({"bad.txt": text.encode()})
        with self.assertRaises(ValueError):
            screen({"../escape": b"no"})

    def test_publish_gate_is_explicit(self):
        manifest = json.loads((ROOT / "custom_components/carcharge_observer/manifest.json").read_text())
        blocked = not (ROOT / "LICENSE").exists() or not all(
            manifest.get(k) for k in ("documentation", "issue_tracker", "codeowners")
        )
        with tempfile.TemporaryDirectory() as tmp:
            if blocked:
                with self.assertRaisesRegex(ValueError, "publication_blocked"):
                    build(Path(tmp), require_publish_ready=True)
            else:
                self.assertEqual(build(Path(tmp), require_publish_ready=True)["publication_blockers"], [])

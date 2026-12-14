import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples"))
import run_labels as cli
from generate import create
from geometry import audit, repair


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src = self.root / "数据"
        self.src.mkdir()
        self.path = create(self.src)
        self.pic = self.src / "demo.png"
        self.raw = self.path.read_bytes()
        self.png = self.pic.read_bytes()
        self.out = self.root / "outputs"
        self.cfg = cli.settings(None)

    def call(self, *options, target=None):
        cli.main([str(target or self.path), "--output", str(self.out), *options])
        report = sorted(self.out.rglob("report.txt"))[-1]
        return json.loads(report.read_text(encoding="utf8"))

    def test_check_and_preview_are_read_only(self):
        self.assertEqual(self.call()["before"]["invalid"], [3])
        report = self.call("--mode", "fix")
        self.assertEqual(report["after"]["invalid"], [])
        self.assertEqual(report["after"]["overlaps"], [])
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertEqual(self.pic.read_bytes(), self.png)
        self.assertFalse(list(self.out.rglob("backup")))
        with Image.open(next(self.out.rglob("comparison.png"))) as im:
            im.verify()

    def test_apply_backup_and_repeat(self):
        self.assertTrue(self.call("--mode", "fix", "--apply", target=self.src)["written"])
        updated = self.path.read_bytes()
        self.assertNotEqual(updated, self.raw)
        self.assertFalse(self.call("--mode", "fix", "--apply")["written"])
        self.assertEqual(self.path.read_bytes(), updated)
        self.assertEqual([p.read_bytes() for p in self.out.rglob("demo.json")], [self.raw])
        self.assertEqual(self.pic.read_bytes(), self.png)

    def test_preflight_stops_whole_batch(self):
        (self.src / "z.json").write_text("{}")
        with self.assertRaises(ValueError):
            self.call("--mode", "fix", "--apply", target=self.src)
        self.assertEqual(self.path.read_bytes(), self.raw)
        self.assertFalse(self.out.exists())

    def test_mismatched_image_and_traversal(self):
        for fields in (
            {"imageWidth": 123},
            {"imagePath": "../demo.png"},
            {"imagePath": "absent.png"},
            {"imagePath": "C:demo.png"},
            {"shapes": [{"label": "x"}]},
        ):
            self.path.write_text(json.dumps(json.loads(self.raw) | fields))
            with self.assertRaises(ValueError):
                self.call()

    def test_metadata_and_prompt_opt_in(self):
        doc = json.loads(self.raw)
        doc["shapes"] += [
            dict(shape_type="point", points=[[2, 2]], label="AUTOLABEL_ADD"),
            dict(shape_type="point", points=[[1, 1]], label="tree"),
        ]
        doc["custom"] = {"keep": 42}
        self.path.write_text(json.dumps(doc))
        self.call("--mode", "fix", "--apply", "--label", "roof")
        after = json.loads(self.path.read_bytes())
        self.assertEqual(after["custom"], doc["custom"])
        self.assertEqual(after["shapes"][-2:], doc["shapes"][-2:])
        self.assertEqual(after["shapes"][0]["label"], "roof")
        self.call("--mode", "fix", "--apply", "--drop-prompts")
        self.assertEqual(len(json.loads(self.path.read_bytes())["shapes"]), 4)

    def test_different_classes_can_overlap(self):
        doc = json.loads(self.raw)
        doc["shapes"][1]["label"] = "other"
        self.path.write_text(json.dumps(doc))
        report = self.call("--mode", "fix")
        self.assertEqual(report["changed_geometry"], [3])
        self.assertEqual(report["remaining_review"], [1, 2])

    def test_threshold_override(self):
        cfg = self.root / "policy.json"
        cfg.write_text('{"overlap_ratio": 0.2}')
        report = self.call("--mode", "fix", "--config", str(cfg))
        self.assertEqual(report["before"]["overlaps"], [])
        self.assertEqual(report["changed_geometry"], [3])

    def test_read_only_rejects_apply(self):
        with self.assertRaises(SystemExit):
            self.call("--apply")
        self.assertEqual(self.path.read_bytes(), self.raw)

    def test_duplicates_are_kept(self):
        p = [[1, 1], [40, 1], [40, 40], [1, 40]]
        shapes = {1: p, 2: p}
        result, blocked = repair(shapes, (50, 50), self.cfg)
        self.assertEqual(result, shapes)
        self.assertEqual(set(blocked), {1, 2})

    def test_area_guard(self):
        pair = {
            1: [[0, 0], [60, 0], [60, 50], [0, 50]],
            2: [[30, 0], [90, 0], [90, 50], [30, 50]],
        }
        result, blocked = repair(pair, (100, 100), self.cfg)
        self.assertEqual(result, pair)
        self.assertEqual(len(blocked), 2)

    def test_degenerate_and_outside(self):
        shapes = {
            1: [[1, 1], [2, 2]],
            2: [[1, 1], [5, 5], [1, 5], [5, 1]],
            3: [[-1, 0], [9, 1], [3, 3]],
        }
        self.assertEqual(repair(shapes, (10, 10), self.cfg)[0], shapes)
        self.assertEqual(audit({}, (10, 10), self.cfg)["polygons"], 0)

    def test_bad_config(self):
        cfg = self.root / "override.json"
        for data in ({"overlap_ratio": 5}, {"unknown": 1}, {"epsilon": -1}):
            cfg.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                cli.settings(cfg)

    def test_race_preserves_external_edit(self):
        self.path.write_bytes(b"external edit")
        with self.assertRaises(RuntimeError):
            cli.commit(self.path, self.raw, b"candidate", self.root)
        self.assertEqual(self.path.read_bytes(), b"external edit")

    def test_failed_backup_prevents_write(self):
        with patch.object(Path, "mkdir", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                cli.commit(self.path, self.raw, b"candidate", self.root)
        self.assertEqual(self.path.read_bytes(), self.raw)

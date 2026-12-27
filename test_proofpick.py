"""Run offline with python -m unittest -v."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import proofpick as pp


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.demo = self.base / "practice"
        self.cards = self.demo / "cards"
        self.approved = self.demo / "approved.txt"
        self.review = self.demo / "review.txt"
        self.out = self.base / "Editors picks"
        self.photo = self.cards / "A/DSC_0042.ARW"
        self.run_cli("demo", self.demo)

    def run_cli(self, *args, status=0):
        result = subprocess.run(
            [sys.executable, str(Path(pp.__file__)), *map(str, args)], cwd=self.base,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            capture_output=True, encoding="utf-8", timeout=15)
        text = result.stdout + result.stderr
        self.assertEqual(result.returncode, status, text)
        self.assertNotIn("Traceback", text)
        return text

    def pack(self, status=0):
        return self.run_cli("pack", self.cards, self.approved, self.out, status=status)

    def verify_error(self, message):
        self.assertIn(message, self.run_cli("verify", self.out, status=1))

    def test_plan_read_only(self):
        before = sorted(self.base.rglob("*"))
        text = self.run_cli("plan", self.cards, self.approved)
        self.assertIn("2 RAW | 1 XMP | 1 repeated | 0 unresolved | 78 bytes", text)
        self.assertEqual(before, sorted(self.base.rglob("*")))

    def test_pack_and_verify_after_move(self):
        before = {f: f.read_bytes() for f in self.cards.rglob("*") if f.is_file()}
        self.assertIn("VERIFIED  3 files", self.pack())
        moved = self.out.rename(self.base / "delivered")
        manifest = (moved / pp.MANIFEST).read_text(encoding="utf-8")
        self.assertNotIn(str(self.base), manifest)
        names = [r["path"] for r in json.loads(manifest)["files"]]
        self.assertEqual(names, ["A/DSC_0042.ARW", "A/DSC_0042.xmp", "B/மாலை_07.CR3"])
        for name in names:
            self.assertEqual((moved / "photos" / name).read_bytes(), before[self.cards / name])
        self.assertTrue(all(f.read_bytes() == b for f, b in before.items()))
        self.run_cli("verify", moved)

    def test_ambiguous_and_absent_prevent_all_copies(self):
        self.approved.write_text("DSC_0042.jpg\nunknown.jpg\nமாலை_07.jpg", encoding="utf-8")
        text = self.pack(1)
        self.assertIn("A/DSC_0042.ARW | B/DSC_0042.NEF", text)
        self.assertIn("No RAW match", text)
        self.assertIn("2 unresolved", text)
        self.assertFalse(self.out.exists())

    def test_never_overwrite(self):
        self.pack()
        self.assertIn("Destination exists", self.pack(1))
        self.run_cli("demo", self.demo, status=1)
        self.run_cli("verify", self.out)

    def test_no_nested_destination(self):
        self.out = self.cards / "output"
        self.assertIn("outside", self.pack(1))
        self.assertFalse(self.out.exists())

    def test_proof_folder_and_custom_suffix(self):
        proofs = self.base / "proofs"
        (proofs / "B").mkdir(parents=True)
        (proofs / "B/dsc_0042-web.JPEG").write_bytes(b"JPEG placeholder")
        (proofs / "ignore.txt").touch()
        self.run_cli("pack", self.cards, proofs, self.out, "--suffix=-web")
        self.assertTrue((self.out / "photos/B/DSC_0042.NEF").exists())
        self.assertFalse((self.out / "photos/A").exists())
        self.run_cli("verify", self.out)

    def test_suffix_must_match(self):
        self.assertIn("Expected the exact suffix", self.run_cli(
            "plan", self.cards, self.approved, "--suffix=-web", status=1))

    def test_csv_bom_windows_paths_sidecars_and_large_files(self):
        big = b"\x00\xfe\xff" * pp.CHUNK
        (self.cards / "A/odd, name.DNG").write_bytes(big)
        (self.cards / "A/odd, name.DNG.XMP").write_bytes(b"edits")
        self.approved.write_text('"A\\odd, name.jpg",bOgUs.NEF', encoding="utf-8-sig")
        self.assertIn("1 unresolved", self.pack(1))
        self.approved.write_text('"A\\odd, name.jpg", B/DSC_0042', encoding="utf-8-sig")
        self.assertIn("2 RAW | 1 XMP", self.pack())
        self.assertEqual(big, (self.out / "photos/A/odd, name.DNG").read_bytes())
        self.run_cli("verify", self.out)

    def test_exact_root_and_no_number_guessing(self):
        (self.cards / "DSC_0042.ARW").write_bytes(b"third camera")
        self.approved.write_text("0042", encoding="utf-8")
        self.assertIn("No RAW match", self.pack(1))
        self.approved.write_text("./DSC_0042.jpg", encoding="utf-8")
        self.assertIn("1 RAW | 0 XMP", self.pack())

    def test_reject_absolute_traversal_and_control(self):
        self.approved.write_text("../evil.jpg, /photo.jpg, C:\\x.jpg, x.exe, \x1b[2J.jpg",
                                 encoding="utf-8")
        text = self.pack(1)
        self.assertIn("5 unresolved", text)
        self.assertNotIn("\x1b", text)
        self.assertFalse(self.out.exists())

    def test_unicode_normalization(self):
        (self.cards / "café.RAF").write_bytes(b"frame")
        self.approved.write_text("cafe\u0301.JPG", encoding="utf-8")
        self.assertIn("1 RAW", self.pack())

    def test_bad_list(self):
        for payload in (b"", b"\xff\xff", b'"oops'):
            self.approved.write_bytes(payload)
            self.pack(1)
            self.assertFalse(self.out.exists())

    def test_empty_raw(self):
        self.photo.write_bytes(b"")
        self.assertIn("Empty", self.pack(1))
        self.assertFalse(self.out.exists())

    def test_sidecar_conflict(self):
        (self.cards / "A/DSC_0042.DNG").write_bytes(b"version")
        self.approved.write_text("A/DSC_0042.ARW", encoding="utf-8")
        self.assertIn("Shared", self.pack(1))

    def test_missing_extra_and_corruption(self):
        self.pack()
        photos = self.out / "photos"
        photo = photos / "A/DSC_0042.ARW"
        photo.write_bytes(b"x" * photo.stat().st_size)
        (photos / "B/மாலை_07.CR3").unlink()
        (photos / "extra.dng").write_bytes(b"unexpected")
        text = self.run_cli("verify", self.out, status=1)
        for warning in ("CHANGED", "MISSING", "EXTRA", "3 differences"):
            self.assertIn(warning, text)
        photo.write_bytes(b"short")
        self.verify_error("SIZE")

    def test_manifest_does_not_follow_untrusted_paths(self):
        self.pack()
        path = self.out / pp.MANIFEST
        data = json.loads(path.read_text(encoding="utf-8"))
        data["files"][0]["path"] = str(self.photo)
        path.write_text(json.dumps(data), encoding="utf-8")
        self.verify_error("MISSING")
        data["files"].append(data["files"][0])
        path.write_text(json.dumps(data), encoding="utf-8")
        self.verify_error("repeated")
        path.write_text("{", encoding="utf-8")
        self.verify_error("Unreadable")

    def test_skip_symlinks_and_reject_link_in_pack(self):
        try:
            (self.cards / "alias.ARW").symlink_to(self.photo)
            (self.cards / "loop").symlink_to(self.cards, target_is_directory=True)
        except OSError:
            self.skipTest("filesystem does not support creating symbolic links")
        self.assertIn("SKIP link", self.pack())
        (self.out / "photos/foreign").symlink_to(self.photo)
        self.verify_error("Link in pack")

    def test_source_modified_after_plan(self):
        item = pp.asset(self.cards, self.photo)
        self.photo.write_bytes(b"changed")
        self.out.mkdir()
        with self.assertRaisesRegex(pp.Problem, "Source changed"):
            pp.copy_one(self.cards, self.out, item)

    def test_interrupt_leaves_visible_warning(self):
        with patch.object(pp, "copy_one", side_effect=OSError("disk full")), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(OSError):
                pp.pack(self.cards, self.approved, self.out, "")
        self.assertTrue((self.out / pp.PENDING).is_file())
        self.assertFalse((self.out / pp.MANIFEST).exists())
        self.verify_error("Incomplete")

    def test_not_enough_space(self):
        with patch("shutil.disk_usage") as usage, contextlib.redirect_stdout(io.StringIO()):
            usage.return_value.free = 1
            with self.assertRaisesRegex(pp.Problem, "Insufficient"):
                pp.pack(self.cards, self.approved, self.out, "")
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()

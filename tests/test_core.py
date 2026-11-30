"""Tes logika inti DeskFence (tanpa GUI). Jalankan: python -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import deskfence as d  # noqa: E402

FILES = ["Proposal Skripsi.docx", "Copy of jurnal snort.pdf", "IMG_2034 (1).JPG", "IMG_2034.jpg",
         "setup.exe", "data.csv", "Chrome.lnk", "train_drl.py", "a__b  - Copy.txt", "random.xyz",
         "Laporan.PDF"]


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.desk = base / "desk"
        self.desk.mkdir()
        for n in FILES:
            (self.desk / n).write_text(n)
        (self.desk / "Kuliah").mkdir()
        d.DATA_DIR = base / "data"
        d.HISTORY_FILE = d.DATA_DIR / "history.json"

    def tearDown(self):
        self.tmp.cleanup()

    def snapshot(self):
        return sorted(p.relative_to(self.desk).as_posix() for p in self.desk.rglob("*"))

    def test_categories(self):
        fences = {i.name: i.fence for i in d.scan(self.desk)}
        self.assertEqual(fences["Proposal Skripsi.docx"], "Dokumen")
        self.assertEqual(fences["Laporan.PDF"], "Dokumen")
        self.assertEqual(fences["train_drl.py"], "Kode")
        self.assertEqual(fences["Chrome.lnk"], "Shortcut")
        self.assertEqual(fences["Kuliah"], "Folder")
        self.assertEqual(fences["random.xyz"], "Lainnya")

    def test_clean_name(self):
        self.assertEqual(d.clean_name("Copy of jurnal snort.pdf"), "jurnal snort.pdf")
        self.assertEqual(d.clean_name("a__b  - Copy.txt"), "a_b.txt")
        self.assertEqual(d.clean_name("IMG_2034 (1).JPG"), "IMG_2034.jpg")
        self.assertEqual(d.clean_name("Laporan.PDF"), "Laporan.pdf")

    def test_rename_avoids_collision(self):
        plan = dict((a.name, b.name) for a, b in d.plan_rename(d.scan(self.desk)))
        # IMG_2034.jpg sudah ada, jadi hasil rename tidak boleh menimpanya
        self.assertEqual(plan["IMG_2034 (1).JPG"], "IMG_2034 (1).jpg")
        self.assertNotIn("train_drl.py", plan)          # file kode tidak di-rename

    def test_sort_skips_shortcuts_and_folders(self):
        plan = d.plan_by_category(d.scan(self.desk), self.desk)
        moved = {a.name for a, _ in plan}
        self.assertNotIn("Chrome.lnk", moved)
        self.assertNotIn("Kuliah", moved)
        self.assertEqual(len(moved), len(FILES) - 1)

    def test_rename_sort_then_undo_restores_everything(self):
        before = self.snapshot()
        d.apply_plan(d.plan_rename(d.scan(self.desk)), "rename")
        d.apply_plan(d.plan_by_category(d.scan(self.desk), self.desk), "sort")
        self.assertIn("DeskFence/Dokumen/jurnal snort.pdf", self.snapshot())
        self.assertTrue(all(i.in_org for i in d.scan(self.desk) if d.movable(i)))
        d.undo_last(self.desk)
        d.undo_last(self.desk)
        self.assertEqual(self.snapshot(), before)

    def test_ai_response_cannot_escape_target(self):
        files = [i for i in d.scan(self.desk) if d.movable(i)]
        data = {"summary": "tes", "moves": [
            {"id": 0, "folder": "../../etc", "new_name": "evil.sh"},
            {"id": 1, "folder": "Skripsi/Referensi", "new_name": ""},
            {"id": 999, "folder": "x"},
        ]}
        plan, summary = d.plan_from_ai_response(data, files, self.desk)
        org = (self.desk / d.ORG_DIR).resolve()
        for _, dst in plan:
            self.assertIn(org, dst.resolve().parents)
        # ekstensi asli dipertahankan walau AI minta ganti
        self.assertEqual(plan[0][1].suffix, files[0].path.suffix)
        self.assertEqual(plan[0][1].parent.name, "etc")
        self.assertEqual(summary, "tes")


if __name__ == "__main__":
    unittest.main()

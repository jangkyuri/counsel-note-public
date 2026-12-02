import contextlib
import csv
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import check_8514_readonly as check


class CheckScope(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = self.root / "log.csv"
        self.mapping = self.root / "map.csv"
        self.app = os.environ.get("CHECK_8514_TEST_APP_ROOT", str(Path(__file__).resolve().parents[2]))
        self.names = [f"QA-Person-{i}" for i in range(9)]
        self.make_log(7, 2)
        self.mapping.write_text("student_name,doc_id\n" + "".join(
            f"{n},qa-document-number-{i:03d}\n" for i, n in enumerate(self.names)), encoding="utf-8-sig")

    def make_log(self, review, confirmed):
        with self.log.open("w", newline="", encoding="utf-8-sig") as fp:
            w = csv.writer(fp)
            w.writerow(["학생", "시각", "상태", "ADMIN", "Docs"])
            for i, n in enumerate(self.names[:review + confirmed]):
                label = "미저장" if i < review else "저장 확인"
                w.writerow([n, "2026-01-01T20:00:00+09:00", "확인 필요" if i < review else "정리본 생성 완료", label, label])

    def run_check(self, *args, configured_map=""):
        def read(url, *, params):
            self.assertEqual(params, {"date": "2026-01-01"})
            if url == "http://127.0.0.1:8003/api/attend":
                return [{"id": n, "name": n, "curriculum": "미적분2"} for n in self.names]
            self.assertEqual(url, "http://127.0.0.1:8003/api/attendance")
            return {n: 1 for n in self.names}

        out = io.StringIO()
        with patch.object(sys, "argv", ["check", "--app-root", self.app, "--map", str(self.mapping),
                                        "--log", str(self.log), "--day", "2026-01-01", *args]), \
             patch.object(check.AttendanceOnly, "get", side_effect=read) as calls, \
             patch.dict(os.environ, {"CONNECT_LOG_8514_DOCS_MAP_FILE": configured_map}), contextlib.redirect_stdout(out):
            try:
                code = check.main()
            except ValueError:
                self.assertEqual(calls.call_count, 0)
                raise
        self.assertEqual(calls.call_count, 2)
        self.assertNotIn("QA-Person-", out.getvalue())
        return code, json.loads(out.getvalue())

    def test_seven_selected_two_confirmed_excluded(self):
        # Omitting map entries for confirmed students must not affect the result.
        lines = self.mapping.read_text(encoding="utf-8-sig").splitlines()
        self.mapping.write_text("\n".join(lines[:-2]), encoding="utf-8-sig")
        code, counts = self.run_check("--expect-review", "7", "--expect-total", "9")
        self.assertEqual(code, 0)
        self.assertEqual(counts["lesson_and_map_unique"], 7)
        self.assertEqual(counts["confirmed_excluded"], 2)

    def test_existing_three_still_works(self):
        self.make_log(3, 0)
        self.assertEqual(self.run_check()[1]["lesson_and_map_unique"], 3)

    def test_wrong_batch_stops_before_any_admin_read(self):
        self.make_log(3, 0)
        with self.assertRaises(ValueError):
            self.run_check("--expect-review", "7", "--expect-total", "9")

    def test_duplicates_do_not_satisfy_requested_scope(self):
        self.names[1] = self.names[0]
        self.make_log(7, 2)
        with self.assertRaises(ValueError):
            self.run_check("--expect-review", "7", "--expect-total", "9")

    def test_partially_saved_row_not_silently_counted_as_confirmed(self):
        value = self.log.read_text(encoding="utf-8-sig").replace("저장 확인,저장 확인", "저장 확인,미저장", 1)
        self.log.write_text(value, encoding="utf-8-sig")
        with self.assertRaises(ValueError):
            self.run_check("--expect-review", "7", "--expect-total", "9")

    def test_missing_and_conflicting_mappings_count_without_names(self):
        lines = self.mapping.read_text(encoding="utf-8-sig").splitlines()
        self.mapping.write_text("\n".join(lines[:6] + [lines[6], lines[6].replace("005", "105")]),
                                encoding="utf-8-sig")
        code, counts = self.run_check("--expect-review", "7", "--expect-total", "9")
        self.assertEqual((code, counts["map_unresolved"], counts["lesson_and_map_unique"]), (1, 2, 5))

    def test_explicit_map_uses_installed_parser_or_rejects_other_path(self):
        from unittest.mock import DEFAULT
        sys.path.insert(0, self.app)
        from counsel_modules import dual_save_runtime as runtime
        other = self.root / "other.csv"
        other.write_text("student_name,doc_id\n")
        with patch.object(runtime, "configured_docs_map", DEFAULT, create=True) as loader:
            loader.return_value = [(n, f"qa-document-number-{i:03d}") for i, n in enumerate(self.names)]
            self.assertEqual(self.run_check("--expect-review", "7", "--expect-total", "9",
                                            configured_map=str(self.mapping))[0], 0)
            with self.assertRaises(ValueError):
                self.run_check("--expect-review", "7", "--expect-total", "9", configured_map=str(other))
            loader.assert_called_once_with([])


if __name__ == "__main__":
    unittest.main()

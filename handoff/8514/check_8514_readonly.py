"""Run on the 8514 server using the running installation's Python. Prints counts only."""
import argparse
import csv
import json
import os
from collections import Counter
from datetime import date
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class AttendanceOnly:
    def get(self, url, *, params):
        if url not in ("http://127.0.0.1:8003/api/attend", "http://127.0.0.1:8003/api/attendance"):
            raise ValueError("unexpected endpoint")
        with build_opener(ProxyHandler({}), NoRedirect()).open(url + "?" + urlencode(params), timeout=6) as res:
            return json.load(res)


def select_log_scope(path: Path, day: date, expect_review: int, expect_total: int | None):
    if expect_review < 1 or (expect_total is not None and expect_total < expect_review):
        raise ValueError("invalid expected counts")
    names, seen = [], set()
    confirmed = 0
    with path.open(encoding="utf-8-sig", newline="") as fp:
        reader = csv.DictReader(fp, strict=True)
        required = {"학생", "시각", "상태", "ADMIN", "Docs"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError("wrong processing log format")
        for row in reader:
            if (row["시각"] or "")[:10] != day.isoformat():
                continue
            name = (row["학생"] or "").strip()
            if not name or name in seen:
                raise ValueError("empty or repeated student in selected batch")
            seen.add(name)
            both = row["ADMIN"] == row["Docs"] == "저장 확인"
            if row["상태"] == "확인 필요" and not both:
                names.append(name)
            elif both and row["상태"] != "확인 필요":
                confirmed += 1
            else:
                raise ValueError("unexpected save state")
    if len(names) != expect_review or (expect_total is not None and len(seen) != expect_total):
        raise ValueError("wrong log selection")
    return names, confirmed


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--app-root", type=Path, required=True)
    p.add_argument("--map", type=Path, required=True, help="effective map file read by this running instance")
    p.add_argument("--log", type=Path, required=True, help="exported processing log; never used to retry")
    p.add_argument("--day", type=date.fromisoformat, required=True)
    p.add_argument("--expect-review", type=int, default=3, help="required number of unconfirmed students (default: 3)")
    p.add_argument("--expect-total", type=int, help="required number of log entries for the day, including confirmed")
    args = p.parse_args()
    names, confirmed = select_log_scope(args.log, args.day, args.expect_review, args.expect_total)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.app_root.resolve(strict=True)))
    from counsel_modules.dual_save import SaveReview, select_lesson
    from counsel_modules import dual_save_runtime as runtime
    from counsel_modules.google_docs_utils import extract_doc_id_from_url
    explicit_map = os.environ.get("CONNECT_LOG_8514_DOCS_MAP_FILE", "").strip()
    if explicit_map and hasattr(runtime, "configured_docs_map"):
        if not args.map.samefile(explicit_map):
            raise ValueError("explicit map differs from supplied map")
        pairs = runtime.configured_docs_map([])
    else:
        pairs = legacy_map(args.map, extract_doc_id_from_url)
    lessons = runtime.load_lessons(AttendanceOnly(), args.day)
    counts = Counter(selected_review=len(names), confirmed_excluded=confirmed)
    for name in names:
        lesson = select_lesson(name, args.day, lessons)
        if not lesson:
            counts["lesson_unresolved"] += 1
            continue
        try:
            runtime.select_doc_id(lesson.name, pairs)
        except SaveReview:
            counts["map_unresolved"] += 1
        else:
            counts["lesson_and_map_unique"] += 1
    print(json.dumps(dict(counts), sort_keys=True))
    return 0 if counts["lesson_and_map_unique"] == len(names) else 1


def legacy_map(path, extract_doc_id_from_url):
    with path.open(encoding="utf-8-sig", newline="") as fp:
        records = csv.DictReader(fp, strict=True)
        if not {"student_name"} <= set(records.fieldnames or []) or not {"doc_url", "doc_id"}.intersection(records.fieldnames or []):
            raise ValueError("wrong mapping format")
        pairs = []
        for row in records:
            name = row["student_name"].strip()
            url, doc = (row.get("doc_url") or "").strip(), (row.get("doc_id") or "").strip()
            linked = extract_doc_id_from_url(url)
            if doc and url and doc != linked:
                pairs.append((name, ""))
            pairs.append((name, doc or linked))
    return pairs


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit("read-only check stopped: " + type(exc).__name__)

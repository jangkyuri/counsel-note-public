"""Run on the 8514 server using the running installation's Python. Prints counts only."""
import argparse
import csv
import json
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


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--app-root", type=Path, required=True)
    p.add_argument("--map", type=Path, required=True, help="effective map file read by this running instance")
    p.add_argument("--log", type=Path, required=True, help="exported processing log; never used to retry")
    p.add_argument("--day", type=date.fromisoformat, required=True)
    args = p.parse_args()
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(args.app_root.resolve(strict=True)))
    from counsel_modules.dual_save import SaveReview, select_lesson
    from counsel_modules.dual_save_runtime import load_lessons, select_doc_id
    from counsel_modules.google_docs_utils import extract_doc_id_from_url
    with args.log.open(encoding="utf-8-sig", newline="") as fp:
        names = {row["학생"].strip() for row in csv.DictReader(fp)
                 if row["시각"][:10] == args.day.isoformat() and row["상태"] == "확인 필요"}
    if len(names) != 3 or "" in names:
        raise ValueError("wrong log selection")
    with args.map.open(encoding="utf-8-sig", newline="") as fp:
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
    lessons = load_lessons(AttendanceOnly(), args.day)
    counts = Counter()
    for name in names:
        lesson = select_lesson(name, args.day, lessons)
        if not lesson:
            counts["lesson_unresolved"] += 1
            continue
        try:
            select_doc_id(lesson.name, pairs)
        except SaveReview:
            counts["map_unresolved"] += 1
        else:
            counts["lesson_and_map_unique"] += 1
    print(json.dumps(dict(counts), sort_keys=True))
    return 0 if counts["lesson_and_map_unique"] == len(names) else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit("read-only check stopped: " + type(exc).__name__)

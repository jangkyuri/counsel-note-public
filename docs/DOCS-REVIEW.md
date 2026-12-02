# Docs review policy

The CSV recheck distinguishes unresolved groups from an optional audit of already
confirmed groups. A read that was never started before the deadline leaves the
previous outcome intact. Neither action writes to Docs.

The signed 8514 route accepts a legacy month/day cell only when the first line
of the same row supplies an unambiguous `[YYYY-MM-DD] student / subject` heading.
It cross-checks the student, date and subject against the date cell and request.
On a fully dated row, the opening structured progress field may identify the
course, but only a known course label is accepted, never a book or free text.
Other years and subjects are not updated. Unlabelled, conflicting and duplicate
targets are not resolved by guessing. The document allowlist, signature,
revision check and append-only write remain mandatory.

The optional manual writer in `tools/append_verified_class_csv.js` is a factory
for a connector-backed workflow, not an auto-run script. For test/progress
fields it compares the entire value under its own label: e.g. "테스트 결과:"
and "테스트:" are the same field. A prefix, a different score or a qualified
test type does not establish equality.

Offline regression checks (no credentials needed):

```text
python -m unittest discover -s tests -p test_docs_recheck_scope.py
node scripts/check_google_apps_script_8514_append.js
node scripts/check_manual_class_fields.js
```

Reference: [Google Workspace's Docs read example](https://github.com/googleworkspace/apps-script-samples/blob/main/docs/quickstart/quickstart.gs).
This is a documentation reference only; no third-party service receives records.
Publishing the branch does not update the running app or the Apps Script deployment.

from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from counsel_modules import log_csv_recheck as recheck
from counsel_modules.log_csv_processing_history import (
    LogCsvHistoryStart, empty_log_csv_processing_history, prepare_log_csv_history_entry,
)


class RecheckScope(TestCase):
    def test_completed_rows_are_only_available_as_an_explicit_audit(self):
        entry = prepare_log_csv_history_entry(empty_log_csv_processing_history(),
            LogCsvHistoryStart("qa", ("a", "b", "c"), (0, 1, 2), (), "qa", 0))
        entry["outcomes"] = ["success", "duplicate", "excluded"]
        groups = ((0,), (1,), (2,))
        self.assertEqual(recheck.log_csv_recheck_indices(entry, groups), ())
        self.assertEqual(recheck.log_csv_recheck_indices(entry, groups, audit=True), (0, 1))
        entry["outcomes"][2] = "review"
        self.assertEqual(recheck.log_csv_recheck_indices(entry, groups), (2,))
        self.assertEqual(recheck.log_csv_recheck_indices(entry, groups, audit=True), (2,))

    def test_audit_does_not_read_or_persist_without_a_click(self):
        verify, persist = Mock(), Mock()
        with patch.object(recheck, "st") as ui:
            ui.empty.return_value.button.return_value = False
            recheck.render_completed_log_csv_recheck({"csv_hash": "qa"}, recheck.LogCsvRecheckActions(
                (0,), True, verify, persist, Mock()), audit=True)
            ui.caption.assert_called_once_with("확인 필요 0건")
            self.assertEqual(ui.empty.return_value.button.call_args.args[0], "완료 기록 직접 재조회")
        verify.assert_not_called()
        persist.assert_not_called()

    def test_unsubmitted_rows_are_not_reclassified_on_deadline(self):
        release = Event()
        def verify(index):
            release.wait(2)
            return recheck.LogCsvStorageCheck(index, "duplicate", "qa")
        try:
            checks = recheck.collect_log_csv_storage_checks(
                recheck.LogCsvRecheckActions((0, 1, 2), True, verify, Mock(), Mock(), lambda _: "doc"),
                lambda _: None, recheck.LogCsvRecheckPolicy(1, 0.05))
            self.assertEqual([(c.source_index, c.outcome) for c in checks], [(0, "review")])
        finally:
            release.set()

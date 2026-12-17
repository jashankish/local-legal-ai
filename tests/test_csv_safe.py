"""Exported text can't become a spreadsheet formula."""

import csv
import io

from security import csv_safe
from security.audit_log import AuditLogger


def test_formula_openers_are_quoted_and_numbers_left_alone():
    for hostile in ('=HYPERLINK("http://evil.example","x")', "+cmd|' /C calc'!A0", "@SUM(1)", "-2+3", "\t=1"):
        assert csv_safe.cell(hostile) == "'" + hostile
    for harmless in ("-5", "+3.5", "Fee = $5", "", None, 7, -2):
        assert csv_safe.cell(harmless) == harmless


def test_the_audit_export_is_neutralised(tmp_path):
    log = AuditLogger(str(tmp_path / "audit.db"))
    log.record("document.upload", username="=1+1", resource="@cmd")
    row = next(csv.DictReader(io.StringIO(log.export_csv())))
    assert (row["username"], row["resource"]) == ("'=1+1", "'@cmd")

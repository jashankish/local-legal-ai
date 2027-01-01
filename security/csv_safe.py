"""Stop exported text being run as a formula by spreadsheet programs.

A cell starting with =, +, -, @ or a tab or return is treated as a formula by
Excel and others. Exports here carry text from uploaded documents, file names
and questions, so such cells get a leading apostrophe. Numbers are left alone.
"""

from typing import Any

_STARTS = ("=", "+", "-", "@", "\t", "\r")


def cell(value: Any) -> Any:
    if not isinstance(value, str) or not value.startswith(_STARTS):
        return value
    try:
        float(value)
        return value
    except ValueError:
        return "'" + value


def table(frame):
    """A copy of a pandas table with every cell neutralised.

    Streamlit's table has a built-in download button that writes exactly what is shown, so
    text from documents must be made safe before it is displayed, not only in our own exports."""
    return frame.apply(lambda column: column.map(cell))

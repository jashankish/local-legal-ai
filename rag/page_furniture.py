"""Remove running headers, footers and page numbers from extracted PDF pages.

Left in, they land in the middle of any clause that crosses a page: in quoted
citations, in obligations, and as false changes between versions.

A line is treated as furniture only if it sits at the top or bottom of most
pages (page numbers aside, word for word). Clause headings are never removed,
and the first appearance of a running header is kept, since it may say
something ("Privileged and Confidential").
"""

import math
import re
from collections import Counter
from typing import List

try:
    from rag.chunking import section_heading
except ImportError:  # imported with rag/ itself on sys.path
    from chunking import section_heading

EDGE_LINES = 2
MAX_LENGTH = 120
_PAGE_NUMBER = re.compile(r"(?:page\s*)?#(?:\s*(?:of|/)\s*#)?|[-–—]\s*#\s*[-–—]")


def _key(line: str) -> str:
    return re.sub(r"\d+", "#", " ".join(line.split()).lower())


def _edges(lines: List[str]) -> List[int]:
    filled = [i for i, line in enumerate(lines) if line.strip()]
    return sorted(set(filled[:EDGE_LINES] + filled[-EDGE_LINES:]))


def strip_running_lines(pages: List[str]) -> List[str]:
    """The same pages without their running headers and footers."""
    if len(pages) < 2:
        return pages
    split = [page.split("\n") for page in pages]
    counts = Counter(key for lines in split for key in {_key(lines[i]) for i in _edges(lines)})
    # Two pages can't show a pattern, except for an obvious page number on both.
    needed = 2 if len(pages) == 2 else max(3, math.ceil(len(pages) * 0.6))

    cleaned, kept = [], set()
    for lines in split:
        drop = set()
        for i in _edges(lines):
            line, key = lines[i].strip(), _key(lines[i])
            if counts[key] < needed or len(line) > MAX_LENGTH or section_heading(line):
                continue
            if _PAGE_NUMBER.fullmatch(key):
                drop.add(i)
            elif len(pages) > 2:
                if key in kept:
                    drop.add(i)
                kept.add(key)
        cleaned.append("\n".join(line for i, line in enumerate(lines) if i not in drop))
    return cleaned

#!/usr/bin/env python3
"""Build the sticky "Claimcheck" PR comment from a claimcheck Markdown report.

The report is untrusted.  Its discrepancy, back-translation and error text is
model output that the PR author can steer through prompt injection, and a fork
PR controls its own build workflow, so it can upload any report it likes.  The
comment is posted with the base repository's token, so before posting, the
report is defanged so that nothing in it can act under the bot's identity:

* ``@`` gets a zero-width joiner after it: no user or team mentions.
* ``#`` before a digit gets one too: no cross-references (which would add
  "mentioned this" events to other issues).
* ``<`` and ``>`` become ``&lt;``/``&gt;``: no raw HTML, comments or
  ``<url>`` autolinks.  Only the bare tags claimcheck itself emits
  (``<details>``, ``<summary>``, ``<code>`` and their closing tags, with no
  attributes) are kept.
* ``[`` and ``]`` become numeric entities: no inline, reference or image links.
* ``://`` becomes ``[:]//`` and ``www.`` becomes ``www[.]``: no bare-URL
  autolinks.
* ``&`` becomes ``&amp;`` unless it starts ``&lt;``, ``&gt;``, ``&amp;``,
  ``&quot;`` or ``&#39;``, so an entity such as ``&#64;`` can't smuggle any of
  the above back in.

The result is then truncated to stay under GitHub's comment size limit.

Usage:
    python3 prepare-comment.py --report PATH --output PATH [--run-url URL]
                               [--max-chars N]

Writes ``post=true`` or ``post=false`` to ``$GITHUB_OUTPUT`` when it is set.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

DEFAULT_MAX_CHARS = 60000

HEADER = (
    "## Claimcheck (advisory)\n"
    "\n"
    "LLM check that each Lean statement matches its English requirement.\n"
    "A disputed result means a human should compare the two; it is not a proof failure.\n"
    "\n"
)

ZWJ = "‍"

_TOKEN = re.compile(
    r"(?P<keep></?(?:details|summary|code)>|&(?:lt|gt|amp|quot|#39);)"
    r"|(?P<scheme>://)"
    r"|(?P<www>(?i:www)\.)"
    r"|(?P<hash>#(?=\d))"
    r"|(?P<char>[&<>\[\]@])"
)

_CHAR = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    "[": "&#91;",
    "]": "&#93;",
    "@": "@" + ZWJ,
}


def _replace(m: re.Match[str]) -> str:
    if m.group("keep"):
        return m.group("keep")
    if m.group("scheme"):
        return "&#91;:&#93;//"
    if m.group("www"):
        return m.group("www")[:3] + "&#91;.&#93;"
    if m.group("hash"):
        return "#" + ZWJ
    return _CHAR[m.group("char")]


def sanitize(text: str) -> str:
    """Defang untrusted Markdown so it can't mention, link, or inject HTML."""
    return _TOKEN.sub(_replace, text)


def truncate(text: str, max_chars: int) -> tuple[str, bool]:
    """Cut ``text`` to at most ``max_chars``, preferring a line boundary and
    never ending inside an entity.  Returns the text and whether it was cut."""
    if len(text) <= max_chars:
        return text, False
    cut = text[:max_chars]
    nl = cut.rfind("\n")
    if nl > max_chars // 2:
        cut = cut[:nl]
    cut = re.sub(r"&#?\w*$", "", cut)
    return cut, True


def build_comment(report: str, run_url: str = "", max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """The full comment body: fixed header, then the sanitised report."""
    body, truncated = truncate(sanitize(report), max_chars)
    parts = [HEADER, body]
    if truncated:
        where = f": {run_url}" if run_url else "."
        parts.append(
            f"\n\n_Report truncated. The full report is in the run's step summary"
            f" and artifact{where}_"
        )
    return "".join(parts).rstrip("\n") + "\n"


def _set_output(post: bool) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"post={'true' if post else 'false'}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the Claimcheck PR comment.")
    parser.add_argument("--report", type=Path, required=True, help="claimcheck Markdown report")
    parser.add_argument("--output", type=Path, required=True, help="Comment file to write")
    parser.add_argument("--run-url", default="", help="Run URL for the truncation note")
    parser.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    args = parser.parse_args()

    if not args.report.is_file():
        print("No markdown report in the artifact; nothing to post.")
        _set_output(False)
        return
    report = args.report.read_text(encoding="utf-8", errors="replace")
    args.output.write_text(build_comment(report, args.run_url, args.max_chars), encoding="utf-8")
    _set_output(True)


if __name__ == "__main__":
    main()

"""prepare-comment.py must defang untrusted claimcheck output so the PR comment
can't mention, cross-reference, link, or inject HTML under the bot's identity."""

import re

ZWJ = "‍"

# What claimcheck's renderMarkdown emits, with injected model output in the
# discrepancy and back-translation fields.
REPORT = """## claimcheck (Lean): demo

1 theorem checked: **0** confirmed, **1** disputed.

| Theorem | Verdict | Weakening type | Discrepancy | Requirement source | Context truncated? |
|---|---|---|---|---|---|
| `Foo.bar` | **disputed** | none | hi @octocat, @org/team, #12, a\\|b | docstring | no |

### Disputed

<details><summary><code>Foo.bar</code></summary>

**Back-translation:** [click](https://evil.example/x) ![t](//evil.example/p.png)
<img src=x onerror=alert(1)>

**Discrepancy:** www.evil.example &#64;octocat &lt;b&gt; <https://evil.example> [r]: http://evil.example

</details>
"""


def _visible_mentions(text):
    return re.findall(r"(?<![\w`])@[A-Za-z0-9]", text)


def test_no_mentions_or_cross_references(claimcheck_comment):
    out = claimcheck_comment.sanitize(REPORT)
    assert _visible_mentions(out) == []
    assert "@" + ZWJ + "octocat" in out
    assert "@" + ZWJ + "org/team" in out
    assert not re.search(r"(?<!&)#\d", out)  # '&#91;' etc. are our own entities
    assert "#" + ZWJ + "12" in out


def test_no_raw_html_beyond_claimcheck_tags(claimcheck_comment):
    out = claimcheck_comment.sanitize(REPORT)
    tags = re.findall(r"<[^>]*>", out)
    assert set(tags) <= {"<details>", "</details>", "<summary>", "</summary>", "<code>", "</code>"}
    assert "&lt;img src=x onerror=alert(1)&gt;" in out
    assert "&lt;https&#91;:&#93;//evil.example&gt;" in out


def test_no_links_or_images(claimcheck_comment):
    out = claimcheck_comment.sanitize(REPORT)
    assert "[" not in out and "]" not in out
    assert "://" not in out
    assert not re.search(r"(?i)www\.", out)
    assert "https&#91;:&#93;//evil.example/x" in out
    assert "www&#91;.&#93;evil.example" in out


def test_entities_cannot_reintroduce_syntax(claimcheck_comment):
    out = claimcheck_comment.sanitize(REPORT)
    # An attacker's entity is shown literally, not decoded to '@'.
    assert "&amp;#" + ZWJ + "64;octocat" in out
    # claimcheck's own HTML escaping and table-cell pipe escaping survive.
    assert "&lt;b&gt;" in out
    assert "a\\|b" in out


def test_build_comment_truncates_after_sanitising(claimcheck_comment):
    report = "line @x &\n" * 2000
    out = claimcheck_comment.build_comment(report, "https://github.com/o/r/actions/runs/1", 1000)
    assert out.startswith("## Claimcheck (advisory)")
    body = out[len(claimcheck_comment.HEADER) :]
    report_part, note = body.split("\n\n_Report truncated.")
    assert len(report_part) <= 1000
    assert report_part.endswith("&amp;")  # cut on a line boundary, not mid-entity
    assert _visible_mentions(report_part) == []
    # The trusted run URL is appended after sanitising, so it stays a link.
    assert "https://github.com/o/r/actions/runs/1" in note


def test_build_comment_short_report_not_truncated(claimcheck_comment):
    out = claimcheck_comment.build_comment("all good\n", "https://x", 1000)
    assert out == claimcheck_comment.HEADER + "all good\n"


def test_main_missing_report(claimcheck_comment, tmp_path, monkeypatch):
    gh_out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    out_md = tmp_path / "c.md"
    monkeypatch.setattr(
        "sys.argv",
        ["prepare-comment.py", "--report", str(tmp_path / "missing.md"), "--output", str(out_md)],
    )
    claimcheck_comment.main()
    assert gh_out.read_text() == "post=false\n"
    assert not out_md.exists()


def test_main_writes_comment(claimcheck_comment, tmp_path, monkeypatch):
    gh_out = tmp_path / "gh_output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh_out))
    report = tmp_path / "claimcheck.md"
    report.write_text(REPORT)
    out_md = tmp_path / "c.md"
    monkeypatch.setattr(
        "sys.argv", ["prepare-comment.py", "--report", str(report), "--output", str(out_md)]
    )
    claimcheck_comment.main()
    assert gh_out.read_text() == "post=true\n"
    assert _visible_mentions(out_md.read_text()) == []

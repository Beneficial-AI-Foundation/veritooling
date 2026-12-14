# claimcheck-comment

Build the sticky **Claimcheck** PR comment from a claimcheck Markdown report.
Used by the `claimcheck` job of
[`verification-comment.yml`](../../.github/workflows/verification-comment.yml).

The report is untrusted: its discrepancy, back-translation and error text is
model output the PR author can steer through prompt injection, and a fork PR
can upload any report it likes. The comment is posted with the base
repository's token, so the report is defanged first:

| Input text | Becomes | Prevents |
|------------|---------|----------|
| `@` | `@` + zero-width joiner | user and team mentions |
| `#` before a digit | `#` + zero-width joiner | cross-references to other issues |
| `<`, `>` | `&lt;`, `&gt;` | raw HTML, comments, `<url>` autolinks |
| `[`, `]` | `&#91;`, `&#93;` | inline, reference and image links |
| `://`, `www.` | `[:]//`, `www[.]` | bare-URL autolinks |
| `&` (except `&lt;` `&gt;` `&amp;` `&quot;` `&#39;`) | `&amp;` | entities that decode to any of the above |

Only the bare tags claimcheck itself emits (`<details>`, `<summary>`,
`<code>` and their closing tags) are kept. The sanitised report is then
truncated to `max-chars` (default 60000), with a note linking `run-url`.

## Usage

```yaml
- uses: Beneficial-AI-Foundation/veritooling/actions/claimcheck-comment@v1
  id: prep
  with:
    report-path: claimcheck/claimcheck.md
    run-url: ${{ github.event.workflow_run.html_url }}
- if: steps.prep.outputs.post == 'true'
  uses: marocchino/sticky-pull-request-comment@v2
  with:
    header: claimcheck
    path: .claimcheck-comment.md
```

## Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `report-path` | yes | | claimcheck Markdown report |
| `output-path` | no | `.claimcheck-comment.md` | Comment file to write |
| `run-url` | no | `""` | Run URL for the truncation note |
| `max-chars` | no | `60000` | Maximum sanitised report length |

## Outputs

| Output | Description |
|--------|-------------|
| `post` | `true` when a comment file was written, `false` when the report is missing |

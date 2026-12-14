# Workflows

These reusable workflows build a Lean 4 project and turn its `sorry`/axiom state
into a pull-request comment. Reference them from your own repository with
`uses: Beneficial-AI-Foundation/veritooling/.github/workflows/<file>@v1`.

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `lean-build-audit.yml` | your `pull_request`/`push` job | Build the project and generate audit artifacts (sorry manifest, optional specs delta). |
| `verification-comment.yml` | `workflow_run` after the build | Read those artifacts and post the verification-delta comment (and, optionally, the claimcheck report). |
| `claimcheck.yml` | your `pull_request`/`push` job | Advisory LLM check that theorem statements match their English requirements. See [Claimcheck](#claimcheck). |
| `self-test.yml` | this repo only | Internal CI for veritooling; not for consumers. |

The two run as separate jobs by design. The build runs untrusted PR code with no
write access; the comment job, which needs `pull-requests: write`, only ever sees
the artifacts the build produced. This lets fork PRs get comments without
exposing a write token to untrusted code.

## How a report is generated

```
lake build  ->  audit (manifest + console report)  ->  delta vs base  ->  PR comment
            (lean-build-audit.yml)                    (verification-comment.yml)
```

1. **Build**: `leanprover/lean-action` compiles the project.
2. **Audit**: one of two backends scans the build and writes `sorry-manifest.txt`,
   a versioned list of every sorry-tainted declaration.
   - `collectaxioms`: a Lean metaprogram that walks the transitive axiom closure
     of each declaration (catching `sorry` reached indirectly, plus
     `Lean.trustCompiler` and custom axioms). Also prints the console report below.
   - `probe`: parses build warnings via
     [probe-lean](https://github.com/Beneficial-AI-Foundation/probe-lean). Zero
     config; auto-detects the root module.
3. **Baseline**: the base branch's manifest is restored from cache as
   `sorry-manifest-base.txt`.
4. **Report**: `sorry-delta` diffs head against base; `specs-delta` optionally
   reports added/removed specification theorems; `verification-delta-report`
   combines them into one sticky **Verification Delta** comment.

### The `collectAxioms` console report

When the `collectaxioms` backend runs it logs four sections:

1. **Axiom & sorry audit**: for each audited theorem/axiom, the non-builtin
   axioms its proof relies on, and whether `sorry`/`Lean.trustCompiler` appear.
   Counts theorems and axioms only, not definitions.
2. **Where does `sorry` come from?**: for each audited theorem/axiom whose proof
   depends on `sorry`, the BFS chain down to the declaration that contains it.
3. **Full project summary**: aggregate counts over all declarations (theorems,
   axioms, and definitions) across every root module.
4. **Sorry manifest**: the machine-readable `sorry-manifest.txt` that feeds the
   delta; lists all sorry-tainted declarations (theorems and definitions).

Two scopes to keep straight. Sections 1 and 2 are what is audited in detail: by
default all project modules, narrowed by `exclude-module`, counting theorems and
axioms (your claims). Sections 3 and 4 cover the full project: always every
module and every declaration kind. So the manifest count is usually higher than
Section 2's, since it includes unfinished definitions, not just tainted theorems.

## Setup

Two files in your repository.

**`.github/workflows/lean-ci.yml`**, build and audit:

```yaml
name: Lean CI
on:
  pull_request:
  push:
    branches: [main]

jobs:
  build:
    uses: Beneficial-AI-Foundation/veritooling/.github/workflows/lean-build-audit.yml@v1
    with:
      sorry-backend: probe        # zero-config; or `collectaxioms` (below)
```

**`.github/workflows/verification-comment.yml`**, post the comment:

```yaml
name: Verification Comment
on:
  workflow_run:
    workflows: ["Lean CI"]
    types: [completed]

jobs:
  comment:
    uses: Beneficial-AI-Foundation/veritooling/.github/workflows/verification-comment.yml@v1
```

### collectAxioms backend

For transitive axiom-closure analysis and `sorry` provenance, swap the build
job's `with:` block:

```yaml
    with:
      sorry-backend: collectaxioms
      root-module: MyProject               # optional: one or more roots. If omitted,
                                           # auto-detected from lakefile.toml defaultTargets
      exclude-module: Extracted            # optional: keep generated code out of
                                           # the detailed view (Sections 1-2)
```

### Reducing comment noise

On projects that carry `sorry`s in generated/extracted code, gate the comment on
hand-written modules so it only fires when a new hand-written `sorry` appears:

```yaml
jobs:
  comment:
    uses: Beneficial-AI-Foundation/veritooling/.github/workflows/verification-comment.yml@v1
    with:
      include-prefix: MyProject            # ignore sorries outside these modules
```

## Inputs

`lean-build-audit.yml` and `verification-comment.yml` each expose their inputs
inline at the top of the file. The actions they call are documented per
directory: [`sorry-audit`](../../actions/sorry-audit),
[`sorry-audit-collectaxioms`](../../actions/sorry-audit-collectaxioms),
[`sorry-audit-probe`](../../actions/sorry-audit-probe),
[`sorry-delta`](../../actions/sorry-delta), [`specs-delta`](../../actions/specs-delta),
[`verification-delta-report`](../../actions/verification-delta-report).

`lean-build-audit.yml` is just `checkout` plus `lake build` plus the
[`sorry-audit`](../../actions/sorry-audit) action. If you need the audit to share
a job with other steps (e.g. a doc-site build on the same `lake build`), drop
that action into your own job instead of calling the whole workflow.

## Claimcheck

`claimcheck.yml` runs [claimcheck](https://github.com/Beneficial-AI-Foundation/claimcheck)
in Lean mode. For each theorem it asks one model to translate the Lean
statement into English without seeing the requirement, then asks a second model
whether that translation matches the requirement. Each theorem comes out
**confirmed** or **disputed**.

The workflow runs three jobs, so that the API key never shares a runner with
repository code:

1. **check-key** validates the inputs and checks whether `ANTHROPIC_API_KEY` is
   set. It runs no repository code.
2. **extract** (no secrets) builds the project with `leanprover/lean-action` (as
   `lean-build-audit.yml` does) and extracts declarations with probe-lean via the
   [`sorry-audit-probe`](../../actions/sorry-audit-probe) action. A Lake build runs
   lakefile and dependency code, so this job is treated as untrusted. It uploads
   the probe JSON, the requirements file and the package's `.lean` sources as the
   `claimcheck-report-input` artifact.
3. **claimcheck** starts on a fresh runner. It installs claimcheck from
   `claimcheck-ref`, then downloads that artifact as data: no checkout, and
   nothing from it is executed. It drops probe entries whose source path is
   absolute or contains `..`, then runs claimcheck with the key in its
   environment. The markdown report goes to the step summary, and the JSON and
   markdown reports are uploaded as the `claimcheck-report` artifact.

**It is a triage aid, not a gate.** Both steps are LLM judgements: a disputed
theorem may be fine (the translation lost a nuance), and a confirmed one may
still be wrong (both models missed the same gap). Use the report to decide which
statements a human should read closely. `fail-on-disputed` exists, but leave it
off unless you accept occasional false failures.

### Security model

- **Secrets are isolated.** The extract job runs untrusted code (the Lake build)
  without the key. The key goes only to the fresh claimcheck job, which reads
  the extract job's output as data and executes none of it.
- **Fork PRs get no secrets**, so claimcheck is skipped on them. Keep the
  `pull_request` trigger; do not switch to `pull_request_target` to get the key
  onto fork PRs, as that hands it to code the fork controls.
- **Advisory only.** The PR author writes both the Lean statements and the
  requirements the models read, so prompt injection can bias verdicts toward
  "confirmed". Never make claimcheck a required check for untrusted
  contributions.
- **API path only.** The workflow calls the Anthropic API directly. Never pass
  `--claude-code` or run claimcheck in an agent mode in CI: an agent with tools
  turns a prompt injection into code execution next to the key.
- **The PR comment is sanitised.** The comment job treats the report as
  untrusted and runs it through
  [`claimcheck-comment`](../../actions/claimcheck-comment), which defangs
  `@`-mentions, issue references, raw HTML and links before posting.
- **Pin `claimcheck-ref`** to a commit SHA for production use; the default
  `main` installs whatever is on that branch, and that code runs with the key.
- **Cost** is two model calls per theorem. Limit runs with path filters on the
  caller's trigger (e.g. `on.pull_request.paths: ["**/*.lean"]`), narrow them
  with `include` or `theorems`, and cap input per call with `budget`. See
  [Cost](#cost).

### Setup

1. Add `ANTHROPIC_API_KEY` as an organization or repository Actions secret.
2. Commit a requirements file, CSV `theorem,requirement` (with that header row)
   or JSON `[{"theorem": "...", "requirement": "..."}]`, or set
   `docstring-requirements: true` to use each theorem's docstring.
3. Add a job to your build workflow and pass the secret explicitly:

```yaml
jobs:
  claimcheck:
    uses: Beneficial-AI-Foundation/veritooling/.github/workflows/claimcheck.yml@v1
    permissions:
      contents: read
    with:
      requirements-file: requirements.csv
    secrets:
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

A full caller is in [`examples/claimcheck-lean-ci.yml`](../../examples/claimcheck-lean-ci.yml).

When the secret is not available (pull requests from forks never receive
secrets, or the repo has not set it) the build and claimcheck jobs are skipped,
a "Claimcheck skipped" note goes to the step summary, and the workflow succeeds.

To also post the report as a PR comment, set `claimcheck-artifact-name` in your
`verification-comment.yml` caller. The comment is posted from the `workflow_run`
job, like the verification delta, so the build job keeps read-only permissions.
The target PR is the open PR whose head matches the run's head repository,
branch and SHA, taken from `workflow_run` metadata and the API, not from the
artifact:

```yaml
jobs:
  comment:
    uses: Beneficial-AI-Foundation/veritooling/.github/workflows/verification-comment.yml@v1
    with:
      claimcheck-artifact-name: claimcheck-report
```

That comment job expects the claimcheck job to be in the workflow named under
`workflow_run.workflows` (e.g. `Lean CI`). The verification-delta job in the
same workflow still expects the `lean-build-audit.yml` artifacts.

### Inputs

| Input | Default | Description |
|-------|---------|-------------|
| `requirements-file` | `""` | CSV or JSON requirements, relative to the repository root. Set this or `docstring-requirements`. |
| `docstring-requirements` | `false` | Use each theorem's docstring as its requirement. |
| `include` | `""` | Only check theorems whose source path matches this glob. |
| `theorems` | `""` | Only check these theorems (comma-separated). |
| `budget` | `15000` | Context budget per theorem (statement plus dependencies). |
| `max-depth` | `""` | Maximum dependency depth to include as context. |
| `stop-at-file` | `""` | Do not follow dependencies into this file. |
| `informalize-model` | `""` | Model that back-translates the statement. Empty uses claimcheck's default. |
| `compare-model` | `""` | Model that compares translation and requirement. Empty uses claimcheck's default. |
| `fail-on-disputed` | `false` | Fail the job if any theorem is disputed. |
| `claimcheck-ref` | `main` | Branch, tag or SHA of claimcheck to install. Pin it for reproducible runs. |
| `probe-lean-ref` | `main` | Git ref for probe-lean. |
| `probe-extract-args` | `""` | Extra `probe-lean extract` arguments, e.g. `--library MyLib`. |
| `include-dependency-sources` | `false` | Also ship `.lake/packages` Lean sources to the claimcheck job, for dependency context. Large for Mathlib projects. |
| `lake-package-directory` | `.` | Directory containing the Lake package. |
| `lean-build-args` | `""` | Extra arguments for `lake build`. |
| `artifact-name` | `claimcheck-report` | Name of the uploaded report artifact. The intermediate input artifact is `<artifact-name>-input`. |

| Secret | Required | Description |
|--------|----------|-------------|
| `ANTHROPIC_API_KEY` | no | Passed only to the claimcheck step, on a runner that never runs repository code. Without it the check is skipped. |

Outputs: `ran` (`true` only if claimcheck was actually invoked; `false` when
skipped for lack of a key or when install, build or probe failed) and
`exit-code` (claimcheck's exit code: 0 ok, 1 disputed with `fail-on-disputed`,
2 error; empty when it did not run). A claimcheck
error (exit 2) fails the job.

### Cost

Each checked theorem costs two model calls: one back-translation and one
comparison. Input size per call is bounded by `budget` (the statement plus the
dependency context). The job runs on every push and PR it is triggered by, so on
a large project narrow it with `include` or `theorems`, or trigger it less often
(e.g. only on `pull_request`). The extract job also does its own `lake build`,
separate from the audit job's. lean-action's Mathlib cache avoids rebuilding Mathlib,
but the project itself is compiled again.

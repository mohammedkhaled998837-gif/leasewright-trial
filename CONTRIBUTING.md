# Contributing

## Releasing

A tag is made by one command, and only by that command:

```bash
uv run python scripts/release.py 0.10.1 --dry-run   # every check, no tag
uv run python scripts/release.py 0.10.1             # the tag
```

It refuses on an uncommitted change, a version that disagrees with `version.py` or with the
newest changelog entry, a version that is already tagged, or any red gate (the full suite,
lint, format, types and the `S` security rules). A tag that has been made is never moved and
never re-created: a mistake is fixed in a commit after it and recorded in the changelog.

The suite gate runs as several `pytest` calls, one per group of test files, so a single slow
call cannot run the whole gate past the time a tool gives it. Every part covers the same files,
appends to one coverage file (`coverage erase` runs first so nothing from an earlier run
counts), and the last part reports the same `--cov-fail-under=88`. CI runs the suite in one
call; the files and the threshold are the same either way.

Each gate writes its result to `.git/leasewright-release-gates.json` against the commit it ran
on. `--reuse-gates` tags on that record only when it is the same commit, the same gate list, no
gate is missing, none failed, and the record is under thirty minutes old; otherwise the gates
run again. A commit made between the gates and the tag is refused, so a tag never lands on a
tree whose gates ran on a different commit.

One gate is CI-only and has to pass before a tag: `python scripts/clean_install.py` builds a
virtual environment that has never seen the project, installs the package with its extras into
it, and runs the whole suite with that interpreter. A suite that passes only on the machine that
has been running it all week hides a repository that does not install, so this runs in the
workflow on every push and is run once by hand before any tag.

Every dependency, optional ones included, carries a version range rather than an open floor:
`click>=8.1,<9`, `pytest>=8.2,<10`, and so on. A range is a statement about what the code was
tested against; an open floor is a promise nobody checked.

After the tag the same script writes `/tmp/leasewright.bundle` with `git bundle create
/tmp/leasewright.bundle --all`, which carries every commit rather than the working tree. The
bundle is written last so it can never describe a tree that failed a gate. If the bundle step
fails the script says so and the tag stands: the tag is a claim about the tree, and retracting
it would break every reader that already has it.

## Setting up

```bash
uv sync --locked --extra dev
uv run pytest -q
```

## The gates

Every change must keep all four green:

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run pytest --cov=leasewright --cov-fail-under=88
uv run python scripts/duplication.py src --max-filtered 26 --max-blocks 12
```

Ceilings in the duplication gate only move down. Never raise one to make a red
gate green: report it red and fix the duplication instead.

The gate runs on two numbers: the filtered duplicate-line percentage and the
count of repeated six-line blocks. The raw percentage is printed and watched but
not gated, because after the exclusions it is dominated by punctuation lines that
repeat in any formatted file; it is reported in every round anyway.

History of the ceiling: 30% filtered was the first draft, measured before the
command layer existed. The `pass_app` conversion and a shared deposit helper
brought the filtered number to 25.5% and the blocks to 11, so the gate now sits at
26% and 12 blocks — lower than the draft, as a ceiling should be. If a change
pushes either number up, the change is wrong, not the ceiling.

## Where code goes

| Change | Layer |
| --- | --- |
| a new rule, refusal or derived amount | `domain/` |
| a new column, query or write | `store/` plus a migration |
| a new command | `cli/`, thin: parse, call, format |
| a multi-store action | `service/` |
| a new report | `service/reports.py` plus a command |

Rules belong in the domain layer. A command that contains an `if` deciding
whether something is allowed is a layering bug.

## Adding a migration

1. Append a `Migration` to `MIGRATIONS` in `db/migrations.py` with the next
   version number. Never edit an existing entry: it carries a checksum and a
   database in the field already ran it.
2. Keep versions contiguous from 1.
3. Add a test that the schema change is present after `apply_migrations`.

## Adding a command

1. Add the command to the matching `cli/*_cmd.py` module.
2. Give it a docstring: it becomes the help text.
3. Return `(status, output)` from the action and let `run()` map failures.
4. Document it in `docs/COMMANDS.md`. The docs test executes every documented
   command, so a command that drifts from its documentation fails the build.

## Commit style

One real change per commit, in the imperative mood, with a conventional prefix
where it fits: `feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`.

## Gates

There are two kinds, and each one is declared in exactly one place.

**Local gates** run on the machine, without the network or docker, and block both the build and
the tag. `scripts/release.py` runs the same commands over the same scope as the workflow:

```bash
uv run pytest -q --cov=leasewright --cov-branch --cov-report=term-missing --cov-fail-under=88
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests
uv run ruff check --select S src
```

**CI-only gates** need the network or docker. They block the build and never the tag, because
the release machine cannot be assumed to have either: the dependency audit (`pip-audit`), the
container build, and the dependency review. A red result there is a finding to fix, not a step
to soften - none of them carries `continue-on-error`.

`continue-on-error` is reserved for a gate that is red by a recorded decision, which today is
the duplication measurement alone: the ceilings are not reachable without breaking the
abstractions the code is built on, so the number stays visible in every run and in the
CHANGELOG instead of failing every build forever.

`tests/test_gate_consistency.py` holds the three lists and fails when they drift.

### The dependency audit

`scripts/audit_runtime.py` exports the locked runtime dependency set (`uv export --locked
--no-dev --no-emit-project`) and audits that, so the audit answers a question about what a user
installs rather than about the tools used to build the package.

A dev-only advisory is recorded here rather than silenced in the workflow. At the time of
writing the only one is `filelock` (CVE-2026-144388): it arrives through the development
toolchain (pytest and the tooling around it), no release fixes it for Python 3.10, and it is not
installed with the package. When that changes, the line comes out.

### Updating dependencies

`uv lock --upgrade` refreshes the lockfile; the maintainer runs it when a dependency publishes a
release worth taking, when an advisory names a package this project depends on, and before a
release that touches the dependency set. The lockfile is committed, so the upgrade is reviewed
like any other change, and the suite plus `scripts/audit_runtime.py` decide whether it lands.

The audit is `pip-audit` over the runtime set. The advisory database it reads is refreshed by
`pip-audit` itself on every run, which is why the step is CI-only: it needs the network.

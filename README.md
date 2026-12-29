# herdr-factory

Software factory built on **Pi** and **herdr-core (`hc`)**, designed so the exact same worker layer can be coordinated in two ways:

1. **Interactive / manual coordination** on `herdr-core` — from the terminal (`hc`) or from `herdr-app` (desktop/mobile). You or a `pi` orchestrator spawn specialized workers on isolated git worktrees, watch live status via OSC 7501, and attach (`hc attach` / *peek*) whenever human judgment is needed.
2. **Deterministic delivery via HikmaAI Bridles (`hkai deliver`)** — a linear, journal-backed state machine (`brief` → `write` → `prove` → `check` → `review` → `handoff` → `publish` → `merge` → `confirm` → `close`) that drives the same `hc` + `pi` workers for supervised jobs and enforces red/green proofs, checks, and independent review.

> **Core principle:** Never let a model own state, budget, or authority — and never couple orchestration to a specific UI. `herdr-core` owns persistent terminals and live supervision; `pi` provides the specialized agents; Bridles (when enabled) owns deterministic delivery gates.

## Control the factory inside Pi

Run `./scripts/install.sh` on each host, then `/reload` in Pi. Requires Python 3, Pi with extensions enabled, `hc` and the role dependencies on the execution host. Use `hc machine add` on the desktop for remote hosts. The extension adds no model tools and invokes the Python CLI directly.

```text
/factory
/factory check server
/factory start --name docs-check --tabs root Review the README only
/factory start --on server --cwd "/home/me/my project" --name docs-remote Review the README only
/factory status
/factory inspect docs-check
/factory open docs-check
/factory pause docs-check
/factory resume docs-check Report the remaining blockers
/factory stop docs-check
```

The English menu is a refreshable snapshot, not a background poller. `check [host]` and every launch run Pi authentication checks for Anthropic, OpenAI Codex and Google inside the target core. This can refresh credentials but does not prove inference. Unavailable providers block new launches. Startup observes the specific orchestrator for up to 10 seconds after spawn; errors, blocked prompts and unconfirmed starts are not retried. Later failures can still occur.

### Desktop tabs (optional)

On the Mac running Herdr App, run `./scripts/factory-tabs --install` once to install a per-user launchd agent. It checks every 15 seconds while logged in. Use `./scripts/factory-tabs` for one pass. Keep Herdr App open. The job follows live orchestrators tagged by `factory start` on connected cores: `--tabs all` (default) includes live factory descendants, `--tabs root` requests just the orchestrator, `--tabs off` or `--no-tab` opts out. Unrelated or untagged jobs are ignored. Inherited `where` text is not proof of a tab. `terminal.keep` can change focus; closing a tab may terminate its process. Short-lived workers may finish between passes. From the desktop, opt an existing orchestrator in with `hc label <address> factory.tabs=all`, or disable future adoption with `factory.tabs=off`. This does not close existing tabs. To uninstall, run `launchctl bootout gui/$(id -u)/local.herdr-factory.tabs` and remove `~/Library/LaunchAgents/local.herdr-factory.tabs.plist`.

The dashboard lists live Factory workers. Pick a worker or start a job. `/factory-status` is an alias. An exact address wins over a name, then a unique hyphen-delimited orchestrator name segment. Unrecognized text is a proposed new task; check the confirmation. Without a name, startup refuses an existing orchestrator in the same directory on that machine. Named jobs may share a directory: check ownership first. `open` needs Herdr App on the machine running Pi. `inspect` shows metadata, not transcript contents.

`done` means the turn ended, not that delivery passed. `pause` interrupts only one working turn (not child processes or external jobs); `resume` sends a follow-up to a live idle/done Pi, not a restored checkpoint. `stop` ends a single process and refuses live children. Pi asks for confirmation before these actions. Freshness checks are best effort: hc does not atomically bind commands to a turn. Do not operate the same terminal from multiple controllers. No automatic trust, PR or merge authorization is granted.

CLI: `factory status [--json]`, `factory inspect NAME`, `factory start [options] -- 'task'` (`run` alias). Control commands require the inspected `--created` and `--turn` values; stop also needs `--confirm ADDRESS`. Test with `python3 -B -m unittest discover -s tests`.

## GitHub discovery (shadow mode)

In Pi select `/factory` → `GitHub discovery (read-only)` or run `/factory scan OWNER/REPO`. Use `/factory prs OWNER/REPO` for your PRs and Dependabot/Renovate, `/factory reviews OWNER/REPO` for direct user review requests, and `/factory backlog OWNER/REPO` for open issues. Shell equivalents omit the slash and accept `--json` and `--user LOGIN`. `FACTORY_GITHUB_USER` sets the default login (otherwise `maroffo`); this selects a subject, not a credential. The local `gh` identity must have read access on github.com. No scheduled polling, model call, checkout, issue claim, comment, worker or merge is triggered by discovery.

Each invocation scans one explicit scope. All four views accept `OWNER/REPO`, `org:ORG` (visible non-archived repositories, including forks; over 30 refuses rather than sampling), or `project:ORG/NUMBER` (organization-owned GitHub Project v2). Example: `/factory backlog project:example/42`. Projects include only visible open issues and PRs in non-archived repositories, excluding archived entries and drafts of type DraftIssue. Missing content, API errors or changed inventory invalidate the report. Access may require GitHub Projects read permission. Organization scans may be expensive; use the CLI if Pi's two-minute preview times out.

`possible_parents` lists same-repository open PRs whose head branch matches the target branch. These are **candidates**, not an authorized merge order. A project can omit upstream PRs; neither branch-name matches nor a missing edge prove ancestry. Issue triage holds on open GitHub `blockedBy` links or incomplete blocker coverage (first 25). IDs and repository names accompany each result; do not identify issues by number alone.

`/factory bridles` (CLI: `factory bridles --json`) reads only `hkai deliver status --json` from the local controller and exposes job IDs and states. It never uses the goal, branch name or SHA to claim delivery ownership. Empty results are not permission to take over; unavailable controllers return HOLD. No fallback or job admission occurs.

Top-level results are paginated; nested PR lists are capped at 50 each. `threads N+` is a lower bound. Partial request/review history can yield `HOLD` instead of a proposal. Reviews already recorded on this head require manual re-request verification. One snapshot is not atomic; visibility is limited by GitHub permissions. A missing direct request is not an invitation to review. `OBSERVE` is triage, not readiness: issue assignment and closing PR references do not cover all ownership, dependencies or active jobs. `PROPOSE_REVIEW` is not approval. Owned PRs remain `HOLD` because this version does not resolve controller bindings or inspect trusted receipts. `E2E UNVERIFIED` means evidence was not evaluated, not that tests failed or are absent. Pi previews 15 items; use CLI JSON for full IDs and revisions. No issue or PR bodies are fetched.

`/factory lab` verifies historical evidence from a separate [supervised delivery lab](bridles/README.md#supervised-delivery-lab). `/factory lab run` explicitly exercises a fixed synthetic repository through a sandbox review, local confirmation and close. It cannot target a user repository.

## Supervised releases (opt-in GitHub writes)

A supervised writer can hand off a verified, published branch to `factory release watch HEAD`. For explicitly factory-owned changes it opens a PR, waits for checks and reviews, enters GitHub's merge queue, then requests deployment of the verified merge SHA through a configured receiver. No owner fallback or unsigned Bridles publication. Read [setup, evidence contract and recovery](docs/supervised-release.md) before enabling writes.

## Optional analysis scheduler

`/factory loops` opens the local controls for three opt-in analysis loops. Modes are `shadow`, `assisted` and `autonomous` per explicit repository. One controller can draft PR diagnostics, requested reviews and issue plans with an independent model critique. An additional issue-specific grant enables a tool-free writer to generate a private patch against selected files. `/factory trial` can test a granted Node CLI patch in disposable local containers and request an offline Bridles draft preflight. No GitHub writes, checkout changes or merge. No background service starts automatically. Read [policy, provider disclosure, stop switch and recovery](docs/loops.md) before enabling any action.

## QA evidence

In a clean checkout run `/factory qa` in Pi or `factory qa plan` in the shell. Select `run` to collect evidence and `verify` to recheck the run ID against the current candidate. This repository has a built-in `factory-cli` smoke suite with synthetic GitHub responses. Other projects need a reviewed operator profile and driver. Results are evidence for independent review, not delivery approval. See [QA setup and limits](docs/qa.md) and [NOCA pilot boundaries](docs/ecosystem.md).

## Repository layout

```text
herdr-factory/
├── README.md
├── docs/
│   └── architecture.md              # Dual-mode architecture (hc interactive + Bridles)
├── herdr-core/
│   └── templates/                   # `hc` agent templates for Pi roles (--no-skills diet)
│       ├── factory-orchestrator.md  # Coordinator + hard pre-PR gate (Opus 5.6)
│       ├── factory-planner.md       # Plans, DoD & local CI commands (Fable 5.2, read-only)
│       ├── factory-advisor.md       # Senior technical consultant (OpenAI Astra, read-only)
│       ├── factory-writer.md        # Lead dev + local CI + swarm (Opus 5.6)
│       ├── factory-subworker.md     # Swarm slice worker (Sonnet 5.6, no commit)
│       ├── factory-reviewer.md      # Adversarial review -> JSON (OpenAI Astra, read-only)
│       ├── factory-judge.md         # Review auditor -> JSON (Google Neon, read-only)
│       ├── factory-merger.md        # Continuous PR shepherd & merge agent (Google Neon)
│       └── factory-scout.md         # Fast read-only scout (Haiku 5.5)
├── pi/
│   └── skills/
│       └── factory-orchestrate/
│           └── SKILL.md             # Skill teaching Pi to coordinate hc workers & Bridles
├── bridles/
│   └── README.md                    # Integration guide for `hkai deliver`
└── scripts/
    ├── install.sh                   # Symlinks hc templates and Pi skills
    ├── doctor.sh                    # Verifies pi, hc, herdr-app, hkai, openshell
    ├── worktree.sh                  # Manages isolated per-job git worktrees
    └── migrate-from-tui.sh          # Migrates active Herdr TUI sessions into hc (dry-run by default)
```

## Quick start

```sh
# 1. Check what is installed on this machine
./scripts/doctor.sh

# 2. Link herdr-core templates and Pi skills
./scripts/install.sh

# 3. Verify templates are visible to herdr-core
hc templates
```

### Start an interactive factory session (terminal or `herdr-app`)

```sh
# Launch the orchestrator in a persistent hc terminal
hc run --bg --name orchestrator --cwd /path/to/your/repo factory-orchestrator "Coordinate issue #42."

# Watch all active workers and their OSC 7501 status
hc ls

# Take over any worker live (Ctrl+\ to detach without stopping it)
hc attach orchestrator
```

If you use `herdr-app`, all `hc` terminals appear automatically in the Agents sidebar with live status (`working` / `blocked` / `done` / `idle`) and *peek* support.

### Coordinate with HikmaAI Bridles (`hkai deliver`)

See [bridles/README.md](bridles/README.md) and [docs/architecture.md](docs/architecture.md) for running `hkai deliver` in supervised mode while dispatching writers as attachable `hc` workers.

# herdr-factory

Software factory built on **Pi** and **herdr-core (`hc`)**, designed so the exact same worker layer can be coordinated in two ways:

1. **Interactive / manual coordination** on `herdr-core` — from the terminal (`hc`) or from `herdr-app` (desktop/mobile). You or a `pi` orchestrator spawn specialized workers on isolated git worktrees, watch live status via OSC 7501, and attach (`hc attach` / *peek*) whenever human judgment is needed.
2. **Deterministic delivery via HikmaAI Bridles (`hkai deliver`)** — a linear, journal-backed state machine (`brief` → `write` → `prove` → `check` → `review` → `handoff` → `publish` → `merge` → `confirm` → `close`) that drives the same `hc` + `pi` workers for supervised jobs and enforces red/green proofs, checks, and independent review.

> **Core principle:** Never let a model own state, budget, or authority — and never couple orchestration to a specific UI. `herdr-core` owns persistent terminals and live supervision; `pi` provides the specialized agents; Bridles (when enabled) owns deterministic delivery gates.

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

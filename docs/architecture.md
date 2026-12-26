# Architecture

`herdr-factory` separates **execution/supervision**, **agent intelligence**, and **delivery governance** into three clean layers:

```text
┌────────────────────────────────────────────────────────────────────┐
│  Coordination Layer (choose per task)                              │
│                                                                    │
│  [A] Interactive (Human / Pi Orchestrator)   [B] Bridles           │
│      via `hc` CLI or `herdr-app`                 (`hkai deliver`)  │
│      - ad-hoc & parallel work                    - brief + journal │
│      - human-in-the-loop attach/peek             - red/green proof │
│                                                  - checks & gates  │
└───────────────────────────────┬────────────────────────────────────┘
                                │
                                ▼
┌────────────────────────────────────────────────────────────────────┐
│  Runtime & Supervision Layer: herdr-core (`hc`)                    │
│  - Persistent terminals (survive client disconnect / app close)    │
│  - Parent/child tree (`hc wait --children`, automatic cleanup)     │
│  - Reusable role templates (`~/.config/herdr-core/templates/*.md`) │
│  - Explicit agent status via OSC 7501 & resume via OSC 7577        │
│  - Multi-machine execution (`hc run --on <machine>`)               │
│  - UI-agnostic: works from plain terminal, SSH, or `herdr-app`     │
└───────────────────────────────┬────────────────────────────────────┘
                                │
                                ▼
┌────────────────────────────────────────────────────────────────────┐
│  Agent Layer: Pi (`pi`)                                            │
│  - `factory-orchestrator` : plans, delegates, waits, synthesizes   │
│  - `factory-writer`       : edits & tests inside an isolated tree  │
│  - `factory-reviewer`     : read-only, adversarial, evidence-first │
│  - `factory-scout`        : read-only codebase research & triage   │
└────────────────────────────────────────────────────────────────────┘
```

## Why `herdr-core` instead of `herdr` TUI

`herdr` TUI runs a legacy server whose API is coupled to visual concepts (`workspace`, `tab`, `pane`) and brand-specific screen heuristics. `herdr-core` ("Core draws nothing") is a headless daemon with:
- an OpenRPC API (`hc schema`, `hc events`),
- native parent/child agent orchestration (`hc --skill`),
- standard terminal protocols (**OSC 7501** status, **OSC 7577** resume),
- shared access from plain terminal (`hc attach`), SSH, and `herdr-app`.

Building the factory on `herdr-core` keeps orchestration independent of any frontend.

## Mode A — Interactive coordination (`hc` / `herdr-app`)

Best for exploratory work, architecture spikes, multi-repo refactors, or when you want direct steering:

1. Start a `factory-orchestrator` (or run commands yourself from your shell / `herdr-app`).
2. Create an isolated git worktree per task so parallel writers never collide.
3. Spawn workers with `hc run --bg --name <job>-writer --cwd <worktree> factory-writer "<task>"`.
4. Spawn an independent read-only `factory-reviewer` (ideally on a different model/provider) against the resulting diff.
5. Monitor via `hc ls`, `hc events`, or `herdr-app`. Attach to any blocked worker with `hc attach <name>` (`Ctrl+\` to detach).

## Mode B — Deterministic delivery via HikmaAI Bridles (`hkai deliver`)

Best for production changes where you want verifiable, auditable evidence before merging:

1. `hkai deliver` owns the state machine (`journal.jsonl`), worktree lifecycle, budget limits, red/green test proofs, checks, and independent review gates.
2. When `hkai deliver` runs in **supervised** mode (`writer = "manual"`), it emits a worktree path, a generation lease, and a packet file.
3. The `factory-orchestrator` dispatches a `factory-writer` terminal in `hc` pointed at that exact worktree and packet, waits for completion (`hc wait --children`), runs `hkai deliver submit`, and resumes `hkai deliver run <ID>`.
4. Any human intervention is still live-attachable via `hc attach` or `herdr-app` *peek*, and is recorded via `hkai deliver note <ID> <CAUSE> "<why>"` so `hkai deliver tally` surfaces recurring friction.

## Role separation rules

- **Writer** only touches files within its assigned scope/worktree and runs local checks before reporting back.
- **Reviewer** is strictly read-only (`--exclude-tools edit,write`), assumes the change might be wrong, and only raises blockers backed by real file/line references or command output.
- **Scout** is strictly read-only (`--exclude-tools edit,write`) and answers narrow factual questions about the codebase.
- **Orchestrator** coordinates, delegates, and waits — it avoids doing heavy implementation directly when workers can run in parallel.

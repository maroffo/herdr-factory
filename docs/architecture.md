# Architecture

See the [ecosystem assessment](ecosystem.md) and [proposed delivery ownership ADR](adr/001-delivery-ownership.md) before adding automation. The diagrams describe intended roles, not proof of enforcement. The interactive merger and pre-PR gates are template instructions, not a running controller. They do not authorize a second submitter for an externally managed job.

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
│  Agent Layer: Pi (`pi`) — orchestrator + planner + 3 core + advisor│
│  - `factory-orchestrator` : coordinates pipeline (Opus 5.6)        │
│  - `factory-planner`      : execution plans & slices (Fable 5.2)   │
│  - `factory-advisor`      : senior technical consult (OpenAI Astra)│
│  - `factory-writer`       : lead dev (Opus 5.6); may spawn a       │
│                             bounded swarm of `factory-scout`       │
│                             (Haiku 5.5) & `factory-subworker`      │
│                             (Sonnet 5.6) on disjoint files         │
│  - `factory-reviewer`     : adversarial review (OpenAI, read-only) │
│  - `factory-judge`        : review auditor (Google Neon, read-only)│
│                             verifies review coherence & evidence   │
│  - `factory-merger`       : continuous PR shepherd (Google Neon)   │
│                             verifies receipt & merges per policy   │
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
2. When `hkai deliver` runs in **supervised** mode (`writer = "manual"`), the integration requires an authoritative worktree path, generation lease and packet. Verify the supported export on the installed version before automating this handoff.
3. The `factory-orchestrator` dispatches a `factory-writer` terminal in `hc` pointed at that exact worktree and packet, waits for completion (`hc wait --children`), runs `hkai deliver submit`, and resumes `hkai deliver run <ID>`.
4. Any human intervention is still live-attachable via `hc attach` or `herdr-app` *peek*, and is recorded via `hkai deliver note <ID> <CAUSE> "<why>"` so `hkai deliver tally` surfaces recurring friction.

## Role separation & swarm rules

- **Orchestrator (`factory-orchestrator`, Anthropic Opus 5.6)** coordinates the pipeline (`planner` → `writer` → `reviewer` → `judge`), consults `factory-advisor` on stalls/disputes, manages worktrees, enforces round budgets, and hands off to the human (or bridges to `hkai deliver`).
- **Planner (`factory-planner`, Anthropic Fable 5.2, read-only)** reads the codebase before coding and produces a concrete execution plan, disjoint swarm slices, and verification checks.
- **Advisor (`factory-advisor`, OpenAI GPT-6.3 Astra, read-only)** is the senior consultant called whenever the orchestrator or writer is stuck, facing a hard trade-off, or resolving a `DISPUTED` review.
- **Writer (`factory-writer`, Anthropic Opus 5.6)** owns the worktree, runs final checks, and is the **only** agent that commits. For larger tasks, it may spawn a bounded swarm (depth = 1) of:
  - `factory-scout` (Anthropic Haiku 5.5 — read-only research/triage)
  - `factory-subworker` (Anthropic Sonnet 5.6 — edits restricted to **disjoint** file slices; never commits, never spawns children)
- **Reviewer (`factory-reviewer`, OpenAI GPT-6.3 Astra)** is instructed not to edit (`--exclude-tools edit,write` does not restrict shell writes), assumes the change might be wrong, and only raises blockers backed by real file/line references or command output.
- **Review Judge (`factory-judge`, Google Gemini 4 Neon)** is instructed not to edit (not sandboxed by the tool denylist) and audits the reviewer's verdict against the actual diff, DoD, and local CI evidence, emitting a structured model verdict anchored to `commit_sha` (`CONFIRMED_APPROVE`, `CONFIRMED_BLOCK`, or `DISPUTED`).
- **PR Shepherd / Merger (`factory-merger`, Google Gemini 4 Neon)** is a prompt for an agent that, when dispatched, watches open factory PRs, verifies that `headRefOid` matches the evidence receipt (DoD + local CI green + `CONFIRMED_APPROVE`), handles readiness/conflicts, and merges strictly per repo policy (never `--admin` or force-merge).
- **Hard Pre-PR Gate & Local-First CI:** All CI checks run **locally** before pushing or opening a PR so remote CI minutes are only spent on already-verified commits. No PR is opened without matching `commit_sha` evidence for local CI, DoD, and `CONFIRMED_APPROVE`.
- **Context Diet (`--no-skills`):** Every template disables ambient skill discovery (`--no-skills`) and loads only the exact skills required for its role, keeping worker context focused on the codebase and diff.

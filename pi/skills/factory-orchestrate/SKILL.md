---
name: factory-orchestrate
description: Coordinate Pi software factory workers on herdr-core (hc), either interactively (terminal / herdr-app) or under HikmaAI Bridles (hkai deliver). Use when dispatching parallel writers, scouts, or reviewers via hc templates, or when bridging hkai deliver worktrees to attachable hc terminals.
---

# Factory Orchestration (`pi` + `herdr-core` + optional `hkai deliver`)

Run `hc --skill` once per session to load the exact CLI reference bundled with the installed `hc` binary.

## Decide the coordination mode

1. **Interactive mode (`hc` only)** — use for spikes, refactors, parallel feature work, or whenever no Bridles brief is requested.
2. **Bridles mode (`hkai deliver` + `hc`)** — use when a deterministic delivery job is requested (brief, journal, red/green proof, independent review, PR handoff, post-deploy confirmation).

Never let an agent bypass Bridles gates when running in Bridles mode.

## Interactive workflow (`hc`) — planner → writer+swarm → reviewer → judge (+ advisor)

Every non-trivial change runs through specialized roles across **3 distinct vendors**:

1. Ensure each parallel job has its own isolated git worktree (`./scripts/worktree.sh create <job-id>`). Never run two `factory-writer` agents in the same worktree.
2. **Plan (`factory-planner`, Anthropic Fable 5.2, read-only)** — inspect the repo and produce a concrete plan, disjoint swarm slices, and verification checks:
   ```sh
   hc run --bg --name <job>-planner --cwd <worktree> factory-planner "Create an execution plan for: <task>"
   ```
3. **Develop (`factory-writer`, Anthropic Opus 5.6)** — dispatch the lead developer with the plan, allowed files, and acceptance checks. For larger tasks, `factory-writer` may spawn its own bounded swarm of `factory-scout` (Haiku 5.5) and `factory-subworker` (Sonnet 5.6, disjoint files, no commits) children via `hc`, then integrate, verify, and commit:
   ```sh
   hc run --bg --name <job>-writer --cwd <worktree> factory-writer "<plan, allowed files, required checks>"
   ```
4. Wait for the writer (`hc wait --children`) and read its summary (`hc read <job>-writer --lines 120`).
5. **Review (`factory-reviewer`, OpenAI GPT-6.3 Astra, read-only)** — dispatch an independent adversarial review of the committed diff:
   ```sh
   hc run --bg --name <job>-reviewer --cwd <worktree> factory-reviewer "Review the diff against <base>. Verify checks and cite file:line evidence for any blocker."
   ```
6. **Audit the review (`factory-judge`, Google Gemini 4 Neon, read-only)** — pass the plan/requirements, base ref, and the reviewer's verdict to `factory-judge` to verify that the review is coherent, evidence-backed, and complete:
   ```sh
   hc run --bg --name <job>-judge --cwd <worktree> factory-judge "Audit the review of <base>..HEAD against the task requirements. Reviewer output: <summary>. Return CONFIRMED_APPROVE, CONFIRMED_BLOCK, or DISPUTED."
   ```
7. **Consult (`factory-advisor`, OpenAI GPT-6.3 Astra, read-only)** — whenever you are unsure how to proceed, blocked on repeated failures, facing an architectural trade-off, or resolving a `DISPUTED` review, consult `factory-advisor` first:
   ```sh
   hc run --bg --name <job>-advisor --cwd <worktree> factory-advisor "<problem, evidence, and options>"
   ```
8. **Hard pre-PR gate** — NEVER push or open a PR until ALL three match the exact same `commit_sha`:
   - Full **local CI** passed (lint, typecheck, tests, build — avoid burning remote CI minutes).
   - Every **DoD** item has recorded command/output evidence.
   - `factory-judge` returned `CONFIRMED_APPROVE` for that exact `commit_sha`.
9. Handle the judge's verdict:
   - `CONFIRMED_APPROVE` → open PR with the evidence receipt in the PR body; `factory-merger` shepherds it to merge per repo policy.
   - `CONFIRMED_BLOCK` → send ONLY the verified blockers back to `factory-writer` for another round.
   - `DISPUTED` → consult `factory-advisor`, then request a fresh review or escalate to the human.
10. If any worker or swarm child reports `blocked` or needs a human decision, surface its `hc` name/address so the human can run `hc attach <name>` (or *peek* in `herdr-app`).

## Bridles workflow (`hkai deliver` + `hc`)

When `hkai deliver` is in supervised mode (`writer = "manual"`):

1. Follow `skill-deliver` to prepare the brief and start the job (`hkai deliver run --job FILE`).
2. When `hkai deliver` hands over a commit request, capture the exact `worktree`, `generation`, and `packet` path it prints.
3. Dispatch a `factory-writer` terminal in `hc` pointed at that worktree:
   ```sh
   hc run --bg --name deliver-<id>-writer --cwd <worktree> factory-writer \
     "Read the delivery packet at <packet> and implement the change strictly within its allowed files and checks. Commit your change on the worktree branch, then report back with hc send."
   ```
4. Wait for the writer (`hc wait --children`), verify the commit exists, and run the exact `hkai deliver submit` command that `hkai deliver` printed.
5. Run `hkai deliver run <id>` to execute red/green proofs, checks, and independent review. If review sends it back, repeat from step 2 (respecting the brief's round budget).
6. Record every human intervention with `hkai deliver note <id> <CAUSE> "<what happened>"`.
7. Never merge or deploy without explicit owner approval, and never pass `--unconfirmed` unless the owner explicitly instructs you to.

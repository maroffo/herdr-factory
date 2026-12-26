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

## Interactive workflow (`hc`)

1. Ensure each parallel writer has its own isolated git worktree (`git worktree add ...`). Never run two writers in the same working directory.
2. Optionally dispatch one or more `factory-scout` workers first to gather exact file/line context:
   ```sh
   hc run --bg --name scout-<topic> --cwd <repo> factory-scout "<narrow question>"
   ```
3. Dispatch each implementation task with explicit scope and acceptance checks:
   ```sh
   hc run --bg --name <job>-writer --cwd <worktree> factory-writer "<goal, allowed files, required checks>"
   ```
4. Wait for child workers (`hc wait --children`) and read their output (`hc read <name> --lines 120`).
5. Before presenting work to the human, dispatch an independent read-only review:
   ```sh
   hc run --bg --name <job>-reviewer --cwd <worktree> factory-reviewer "Review the diff against <base>. Verify checks and cite file:line evidence for any blocker."
   ```
6. If a worker reports `blocked` or needs a human decision, surface its `hc` name/address so the human can run `hc attach <name>` (or *peek* in `herdr-app`).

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

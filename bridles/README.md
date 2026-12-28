# HikmaAI Bridles integration (`hkai deliver`)

`herdr-factory` can be driven by [HikmaAI Bridles](https://github.com/hikmaai-io/hikma-bridles) (`hkai deliver`) without modifying Bridles itself.

## How the two layers divide responsibilities

| Responsibility | Owner |
| --- | --- |
| Delivery state machine (`journal.jsonl`), budgets, brief immutability | `hkai deliver` |
| Worktree creation, git bundles, patch gate, red/green proof, checks | `hkai deliver` |
| Independent sandboxed review (OpenShell) | `hkai deliver` |
| Live persistent terminals for orchestrator & writers (`hc`) | `herdr-core` |
| Human-in-the-loop attach (`hc attach`) & visual sidebar (`herdr-app`) | `herdr-core` / `herdr-app` |
| Multi-job parallel supervision & OSC 7501 status | `herdr-core` |

## Supervised bridge flow

1. Install Bridles (`hkai` + `skill-deliver`) from your local checkout of `hikma-bridles`.
2. Run a `factory-orchestrator` inside `herdr-core`:
   ```sh
   hc run --bg --name orchestrator --cwd /path/to/repo factory-orchestrator \
     "Deliver issue #123 using skill-deliver and factory-orchestrate."
   ```
3. In supervised mode (`writer = "manual"`), `hkai deliver` creates the job worktree and packet, then hands off to the orchestrator.
4. The orchestrator spawns `factory-writer` inside `hc` on that worktree, waits for completion, runs `hkai deliver submit`, and resumes `hkai deliver run <ID>`.
5. At any time you can inspect all active delivery jobs from the terminal (`hc ls`, `hc attach deliver-<id>-writer`) or from `herdr-app`.

## Candidate QA checks

For this repository, the delivery owner can include the following **test** in an authorized brief before admission, using a verifier with Python 3.10+ and a POSIX shell. It exercises the CLI with synthetic responses inside the candidate checkout; no host profiles, credentials, controller or receipt directory are required.

```json
{"name":"factory-cli-journeys","kind":"test","cmd":"python3 -I -B scripts/qa_cli.py","timeout":30}
```

This is a check fragment, not a complete brief or a protected acceptance oracle. Bridles must run and record the check itself. Never weaken a required acceptance check, import a host receipt as proof, mount operator state into a sandbox or mutate an admitted brief. For application QA the owner defines the relevant cases, environment and controls separately. No end-to-end `hkai deliver` run is claimed here.

## Future extension (optional)

If you later want `hkai deliver` to dispatch automated `reviewer` or `scout` lanes over `herdr-core` (for example on a remote machine via `hc run --on`) instead of or alongside OpenShell, the integration seam in `hikma-bridles` is `crates/hkai-core/src/deliver/agents.rs` (`Seat::ask` → `crate::run_pi::lane::Lane`).

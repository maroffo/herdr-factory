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

This is a check fragment, not a complete brief or a protected acceptance oracle. Bridles must run and record the check itself. Never weaken a required acceptance check, import a host receipt as proof, mount operator state into a sandbox or mutate an admitted brief. For application QA the owner defines the relevant cases, environment and controls separately. See the separate synthetic qualification below; it does not qualify this check fragment or a real repository.

## Supervised delivery lab

`/factory lab` and `factory lab status` inspect **historical** local evidence. `NOT_RUN` means no lab directory. To perform the one-shot exercise on a trusted controller, explicitly confirm `/factory lab run` or use `factory lab run --synthetic`. This may incur model charges. Use an installed, trusted `hkai`, approved local Bridles configuration and working OpenShell reviewer route. The lab uses the standard home configuration, not an alternate XDG profile. It is not started by installation, tests or a scheduler.

The only input is a fixed synthetic arithmetic regression. The lab creates `~/.local/state/herdr-factory/delivery-lab-v1/` exclusively, initializes a local Git repository with no remotes, and sets `BRIDLES_DELIVER` to the separate `deliver/` store inside it. No repository path, user patch, brief, command, GitHub token or publication target is accepted. A supervised job runs the fixed test commands **on the host**; the reviewer runs through the configured sandbox. Never substitute untrusted inputs. The factory stop flag, the lab's own stops and global stop files in the standard or caller-selected Bridles store block new lab subprocesses, not in-flight work. Other stores' jobs remain separate.

1. Admit one supervised brief, verify one lease and use only its manual generation-1 worktree. Submit the fixed correction and a new regression test.
2. Require the exact candidate and brief on the red/green proof, secrets scan, unit check, acceptance check with positive and negative controls, reviewer approval and handoff. Inspect the acceptance packet and handoff digest. Run the same job again and require an unchanged journal.
3. Fast-forward **only the synthetic source** to the approved commit, run its tests there and use that locally served CLI revision as the confirmation target. Require a passing symptom recheck and closure, including worktree removal. Bridles records a `hold` reservation for `confirm` before its result; this is not a second review.

`QUALIFIED_LOCAL_SYNTHETIC` is a historical observation of the closed lab journal and evidence files, not a signed attestation, a current gateway health check, a deployment or permission to operate on other repos. The local artifacts are operator-controlled. The lab neither opens a PR nor exercises protected admission, hosted CI, merge queues, release deployment or production checks. It is separate from the private patch trial.

Any existing lab directory prevents another run. If interrupted or on `HOLD`, inspect the private journal, reconcile any running agent and check the lab store explicitly:

```sh
BRIDLES_DELIVER="$HOME/.local/state/herdr-factory/delivery-lab-v1/deliver" hkai deliver status --json
```

Do not re-submit a candidate or start another controller to clear a hold. Preserve the store and original paths for recovery. The lab expects the tested journal schema and fails closed on unknown event sequences.

## Future extension (optional)

If you later want `hkai deliver` to dispatch automated `reviewer` or `scout` lanes over `herdr-core` (for example on a remote machine via `hc run --on`) instead of or alongside OpenShell, the integration seam in `hikma-bridles` is `crates/hkai-core/src/deliver/agents.rs` (`Seat::ask` → `crate::run_pi::lane::Lane`).

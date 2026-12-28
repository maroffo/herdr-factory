# GitHub analysis loops

This first scheduler only creates **private drafts**. It does not publish reviews, assign issues, modify a checkout, resolve threads, launch delivery sessions, enter a queue or merge. No service is installed or started by `install.sh`. The commands operate on **this machine**, not every connected Herdr machine.

## Policy and consent

Use one trusted controller account on one host. Install `~/.config/herdr-factory/loops.json` there only, in a private directory outside the checkout, owned by that account with mode `0600`. No policy means no dispatch. Example (replace the hostname, GitHub login and stable repository node ID):

```json
{
  "host": "my-controller",
  "user": "my-login",
  "max_jobs_per_day": 3,
  "repositories": {
    "owner/repo": {
      "id": "REPLACE_WITH_REPOSITORY_NODE_ID",
      "owner": "factory",
      "mode": "assisted",
      "actions": ["diagnose", "review", "plan"]
    }
  }
}
```

Use the short hostname and `factory scan owner/repo --json` → `repository_id`. The gh viewer must match `user`. Configure exact repositories only (max 20, no org wildcards). Owners `bridles` and `external` require empty `actions` and route to `REFER_TO_OWNER`. Only configure `factory` for explicitly delegated repositories. No job takeover or fallback.

| Mode | Behavior |
|---|---|
| `shadow` | Empty `actions`. Local inventory only; no model calls. |
| `assisted` | Only an exact pending decision key can trigger analysis. Approval is rechecked against current facts and policy, not persisted as standing authorization. |
| `autonomous` | Listed eligible analyses run without individual prompts within the daily job limit. No write permission is implied. |

**Privacy:** For repositories with enabled actions the scheduler reads titles and bodies during inventory to bind approval keys to content hashes and revisions. Standalone discovery does not fetch those fields. Enabling actions permits the indicated issue/PR title, body, facts and (for PRs) patch to be sent to the configured Pi providers, and the draft to the audit provider. Only use where the repository and data policies permit that transfer. Never use for repositories containing restricted data in these inputs. Model routing is in `scripts/loops.py`: Astra for review, Opus for diagnosis, Fable for planning, Neon for the independent second pass. These are isolated Pi conversations with tools, extensions, MCP, project loading and session storage disabled, not an OS sandbox. Output is untrusted text, not a command, authorization or evidence of executed tests. No checkout or PR code execution is needed.

## Control

```text
/factory loops status
/factory loops tick
/factory loops approve
/factory loops stop
/factory loops go
```

`tick` scans once and starts at most one eligible autonomous job. `approve` in Pi offers the current assisted list; `factory loops approve KEY` in the shell is explicit consent to one job. For continuous use run `factory loops watch` in a dedicated shell on the controller. It repeats after five minutes, not on all hosts. `status` shows the last snapshot, not a heartbeat. Use `--json` for machine-readable status. `stop` writes a persistent stop flag for all three loops, checked between calls. It does not revoke a call already in flight or stop separate Bridles/Herdr jobs. `go` clears the flag only with a valid policy and no active watcher. Restart the watcher explicitly. Shell commands avoid holding a Pi command dialog during long sweeps.

- **Shepherd (`diagnose`)**: stable owned PR or supported bot PR with failed CI, unresolved threads, a conflict or changes requested. Suggest a repair path; logs and thread contents are not downloaded. No change or merge.
- **Review inbox (`review`)**: third-party non-draft with a direct active request ID. Same-head existing reviews and uncertain cases hold. The draft and independent critique are not a GitHub approval or score.
- **Backlog (`plan`)**: unassigned issue with no known closing PR or open dependency. Draft a readiness assessment and plan; hidden ownership and scope still need verification.

PR input is bounded to 30 files with available patches and 60 KB total encoded context. GitHub may truncate patches: never infer exhaustive coverage. Missing data, stale snapshots and failed prechecks hold. One job normally calls two models, each with a 120-second timeout. The budget counts attempted jobs per UTC day, **not** dollars or provider-internal retries.

## From a plan to a private patch

A separate, one-issue grant is required even in autonomous mode. Only `factory` ownership plus an enabled `plan` action is supported. First inspect the plan and critique in `~/.local/state/herdr-factory/loops/KEY.job` as untrusted text. Confirm scope, acceptance criteria, exclusive ownership, no existing work and permission to send these exact files to Anthropic Opus and Google Neon. A critique is not approval. Never grant a disputed plan, sensitive input, or a Bridles job.

After a fresh tick, `factory loops status --json` lists the plan's `key`, `subject` and `job_sha256` (canonical JSON digest). Install `~/.config/herdr-factory/writers/KEY.json` atomically in a private directory with mode `0600`:

```json
{
  "repo": "owner/repo",
  "subject": "ISSUE_NODE_ID",
  "job_sha256": "CANONICAL_JOB_DIGEST",
  "base": "CURRENT_40_CHARACTER_DEFAULT_BRANCH_SHA",
  "files": ["src/total.py", "tests/test_total.py"]
}
```

In `autonomous` mode this authorizes a future tick immediately. In `assisted`, tick again then use `/factory loops patch` or `factory loops patch TOKEN` with the separate writer decision token. Changing the grant invalidates the token. Withdraw a grant by removing it. In-flight model calls cannot be recalled. The writer consumes one more daily job and competes for the same single dispatch slot. It reads pinned GitHub trees and blobs, not a local clone. Select 1–6 existing regular UTF-8 LF files (16 KB each, 24 KB total; no hidden paths, symlinks or submodules). Only replacements in that list are accepted. The controller builds the diff itself and requests independent critique. No model output is executed.

The local `*.patch-job` JSON receipt includes the plan key, grant, `patch`, full `replacements` and `audit` on success. Trials regenerate the exact patch from those replacements and pinned base files. Older receipts without replacements cannot be executed. `PATCH_DRAFT` means generated, **not** applied, tested, approved or ready for delivery. Verify freshness separately before any use. `PATCH_HOLD` indicates a failed precondition. `PATCH_PENDING` means the provider may already have processed input; reconcile manually, including malformed output and changed facts. A receipt blocks further work on that issue even after a revision change (`PRIOR_PATCH_HOLD`); preserve it for the budget day and reconcile before archival. No remote ownership claim, writer with shell access or automatic delivery is implied.

## Optional differential trial (Node CLI)

`/factory trial plan KEY` identifies a private patch receipt by the **plan key**, not the writer approval token. Review that receipt, its critique and the entire selected source before authorizing execution. This is a separate manual stage; `watch` never starts containers. It supports self-contained Node CLIs that read stdin and exit zero. It tests only the granted files, not a full checkout, hosted CI, functional acceptance or a delivery candidate.

Create `~/.config/herdr-factory/trials/KEY.json` (owner-only `0600`) outside the checkout. Example for a synthetic addition bug:

```json
{
  "patch_sha256": "CANONICAL_RECEIPT_DIGEST_FROM_PLAN",
  "image": "sha256:REVIEWED_LOCAL_IMAGE_ID",
  "entry": "total.js",
  "cases": [
    {"stdin":"[2,3]","before":"-1\n","after":"5\n"},
    {"stdin":"[8,0]","before":"8\n","after":"8\n"}
  ]
}
```

Use a trusted, credential-free Linux image with `/bin/sh`, `rm`, `/usr/bin/tar`, `/usr/bin/git` and `/usr/local/bin/node`, no image volumes or healthcheck. Pin the **local image ID**, not a tag. Docker must be available via `/var/run/docker.sock`. No pull, host mount, network, privileged user or provider credentials. The requested controls include a read-only root, bounded tmpfs, no capabilities, CPU, PID, memory, output and timeout limits. Containers share the daemon's kernel: use a dedicated disposable runtime for untrusted workloads. Do not put secrets in tests or images.

`/factory trial run KEY` confirms the profile digest. Each of 2–8 unique inputs runs in fresh base and patched containers. At least one observable change and one unchanged control are required. The host compares exact stdout bytes, including newlines. Git checks and applies the patch inside each candidate container. No checkout is written. `/factory trial status KEY` reads historical local state; `TRIAL_PASSED` is not approval. `TRIAL_FAILED` records a mismatch. Interruptions and infrastructure failures leave `TRIAL_PENDING`. Check the container name prefix in `~/.local/state/herdr-factory/loops/KEY.trial`, reconcile cleanup manually, and archive the receipt only after reconciliation. No automatic replay. Stop blocks new cases, not one already started.

For optional **offline draft preflight**, supply a private `trials/KEY.brief.json` with `repo` exactly `https://github.com/OWNER/REPO`, `issue` as `#NUMBER`, and `base` the pinned commit. `/factory trial preflight KEY` rechecks the passed trial and current facts, then calls only `hkai deliver preflight` with an unsigned copy. An unsigned brief may correctly return `BRIDLES_HOLD`. No signature, job submission, claim, fallback or proof import. An offline check does not bind the patch to an admitted job. A delivery owner must separately review all brief contents and use Bridles' admission process.

Shell equivalents: `factory trial plan KEY`, `factory trial run KEY --digest PROFILE_HASH`, `factory trial status KEY`, `factory trial preflight KEY --digest BRIEF_HASH`. Hashes are printed by `plan`. To run the synthetic Docker integration test explicitly, set `FACTORY_TEST_TRIAL_IMAGE` to a trusted local image ID during Python test discovery.

## Recovery

`~/.local/state/herdr-factory/loops/` contains the last snapshot, locks, stop flag and private `KEY.job` records. A durable PENDING record precedes inference. A crash, failed audit, changed facts or a stop between calls can leave it PENDING. It blocks that subject even across revisions. Inspect with the owner and move the record to a private archive only after confirming the prior attempt is settled; keep it through the current UTC budget day. No automated retry of ambiguous work. A completed DRAFT includes both texts. Deduplication uses subject, action and relevant revision/request facts, separate from the approval key. Do not copy this policy to a second host: file locks and budgets are local, not distributed. The controller does not reconcile external deliveries.

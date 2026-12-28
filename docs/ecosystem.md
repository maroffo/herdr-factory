# Ecosystem assessment: who owns what?

Scope: three proposed GitHub loops, not a deployment report. **REUSE** an existing capability as-is; **INTEGRATE** through a narrow adapter; **EXTEND** the owning project rather than fork it; **BUILD** only a missing factory responsibility. See [ADR 001](adr/001-delivery-ownership.md) for the routing contract.

## Capability matrix

| Component | Evidence and integration surface | Persistence, distribution and limits | Decision |
|---|---|---|---|
| Bridles (`hkai 0.1.0`) | Inspected CLI help, delivery status implementation/tests and available roadmap. `deliver preflight`, `status --json`, `watch --once`, `run`, `submit --generation`, `train`, `merge`, `confirm`. | Owns admitted job journal, worktree, leases, proof, checks, review, budget and authorized landing. Status belongs to a configured controller home, not every machine with a clone. A train is for eligible jobs, not arbitrary GitHub PRs. | **REUSE** delivery; **INTEGRATE** status. **EXTEND** upstream if a stable job/PR binding or supervised lease export is needed. |
| Pi CLI and extensions (1.12.0) | `/factory` uses `registerCommand`, `ctx.ui`, `pi.exec`. RPC exposes commands and UI prompts. | Session history is useful for resuming a writer; a session ID is not a PR lease. A user extension has host privileges; disabling edit/write alone does not isolate a shell. | **REUSE** operator UI and agent harness. Keep policy and scheduled work independent of Pi sessions. |
| Herdr Core (0.1.23) | `hc ls/get`, `events --label`, `run --on`, `exec`, `wait`, parent relationships. | Persistent terminals across connected hosts. Reconcile snapshots after event loss. `done` describes a turn, not a successful delivery. Verify session identity before follow-up. | **REUSE** execution and supervision, not authoritative ownership. |
| Herdr App (0.1.21) | `herdr-app ls`, `terminal.keep`; existing desktop tab sync. | Desktop view can disappear. Parent `where` can be inherited. Closing tabs can terminate processes. | **REUSE** optional supervision. No scheduler or approval state here. |
| Pi Durable | Documented persisted turns, child tasks, signals, sleep/wake, recovery, task graph and usage. SQLite/JSONL storage; external hosting options. | Experimental API. Requires a host to wake/resume. A crash can replay a tool before its result is committed; remote effects still need idempotency and reconciliation. Not evidence of multi-host locking or drop-in resumption of CLI sessions. | **INTEGRATE** only after a bounded restart experiment for parked analysis tasks. Do not duplicate delivery journals. |
| Pi Roam | Documented server, browser/desktop clients, apps/plugins, roles, sessions/subagents and SSH machines. | Experimental. Server owns its data and permissions. Its roles and sessions are not GitHub authorization or existing `hc` terminals. | **INTEGRATE** later as a read-only projection of sanitized decisions. Do not build a parallel web UI or import operator credentials. |
| Earendil `pi-review` / `pi-review-loop` | `/review pr` or commit review vs `/diff-review` incremental human feedback and session checkpoints. | Local checkout/workspace workflows. Neither README establishes a GitHub request listener, independent adjudication or merge authority. | **REUSE** after evaluation for interactive review. Never treat a viewed checkpoint as approval. |
| GitHub | PRs, requested reviewers, review threads, checks, branch rules, issues and Projects. | Authoritative for current remote facts. Queries require pagination and scope checks; missing visibility is unknown, not zero. | **INTEGRATE** read-only first. Use the repository's existing queue, not a competing submitter. |
| Factory | Existing Pi commands, templates, worktree helpers and desktop sync. | The merger template is instructions, not a daemon or enforced gate. Factory has not demonstrated end-to-end Bridles delivery. | **BUILD** discovery, eligibility, cross-repository prioritization, routing and a decision inbox only where missing. |
| Noma | Exact product/repository not identified. No reliable API or deployment evidence. | Unknown. Obtain canonical URL, version, API, state ownership and access boundaries before choosing a scheduler or database. | **DEFER** overlapping decisions; no speculative adapter. |

## What the probes establish

- `hkai deliver status --json` returned an empty `jobs` list and a `waiting_events` field in one local environment. This tests the envelope only. Source and tests show optional job fields; do not assume there is always a repository, PR number or generation in structured status. Never parse human `next` text as a command. An empty list cannot authorize takeover.
- `hkai github` in the inspected build manages repositories and their settings, not the three requested inboxes. Recheck upstream before implementing each adapter. A roadmap entry is not a policy grant.
- `hc` and Pi were available on three hosts. `hkai` was on the desktop PATH but not on the two remote core PATHs. Installing skills or cloning source is **not** installing or qualifying a controller. A remote discovery host cannot infer owner state from its own filesystem.
- Pi Durable, Roam and the two review extensions were assessed from upstream documentation, not installed or exercised. No live merge, review publication, issue claim or delivery was attempted.

## Experiments before adding infrastructure

1. **Binding:** with a synthetic admitted job, test whether the authorized controller can export a stable repo/PR/job link, current candidate and generation. Repeat with a changed brief, train membership, unavailable controller and stale head. Without a verified binding, route to an owner, never to another writer.
2. **Recovery:** use a fake GitHub sink. Crash before and after a simulated comment, then redeliver the same event twice. Require one visible result or an explicit uncertain state, no blind replay. Compare a one-shot reconciler with Durable only if parking a long-running conversation is needed.
3. **UI:** expose only an aggregate snapshot to a Roam Viewer. Verify another workspace cannot see it, no terminal content or credentials leave the host, and no UI role can authorize a merge. If this fails, keep Pi only.

## References

- Local operator probes: `hkai deliver --help`, `hkai deliver train --help`, `hkai deliver merge --help`, `hkai github --help`, `hc --skill`, `hc events --help`, `herdr-app --skill`. Recheck on upgrades. Keep private source, policies, job payloads and receipts out of this public repository.
- [Pi source snapshot](https://github.com/earendil-works/pi/tree/d5c6ac060b2949b62a0ff274da7e27fb10ed0cbb), [Durable docs](https://docs.earendil.com/pi/latest/durable), [Roam docs](https://docs.earendil.com/pi/latest/roam).
- [pi-review](https://github.com/earendil-works/pi-review/tree/f1de050504936046c0f85b21fec0e0a93ef394eb) and [pi-review-loop](https://github.com/earendil-works/pi-review-loop/tree/3822e126b8b9ec05d7796b7897512c773ba9a166).

# ADR 001 — One delivery owner per change

**Status:** proposed. Design constraints for future automation, not enabled permissions. [Capability matrix](../ecosystem.md).

## Decision

Factory discovers work and proposes a route. GitHub owns remote facts. The designated delivery engine owns each admitted change. The repository owner decides which engine and queue may act. No component infers authorization from model output, a label supplied by an untrusted author, a review score, or an available credential.

For repositories adopting Bridles, configure **Bridles only, no fallback** in trusted operator configuration outside the checkout. Without confirmed policy, default to observing only. A missing binary, an unreachable controller, unknown ownership, incomplete query, stale result or uncertain write yields `HOLD`, not permission to start a second job.

| Situation | Factory may propose | Factory must not do |
|---|---|---|
| Existing Bridles job or bound train | Show controller status, blockers and next human decision; refer work back to that controller | Directly edit its branch, run a separate repair loop, replace its receipts, submit to a different queue or merge |
| New issue in a Bridles-only repo | Prepare an owner-reviewed brief and request preflight through the designated adapter | Launch a parallel writer or silently switch to manual mode |
| Explicitly supervised writer requested by Bridles | Use only the issued worktree, packet, job and generation; return the candidate to Bridles through its supported interface | Allocate a second worktree, reuse an expired generation, edit the journal, publish independently or reset a budget |
| Unmanaged PR in a Bridles-only repo, including a bot PR | Ask for routing or documented upstream intake support | Assume an existing PR can be imported, bind it by title, or bypass delivery policy |
| Explicitly factory-managed repository | Propose the allowed workflow, subject to all repository checks and authority | Infer merge rights from permission to review or implement |

## Computer-use boundary

NOCA is an optional execution tool, not another owner. A designated worker may collect scoped UI evidence on an approved test target. Prefer Lite for a bounded sequence controlled by Pi or a test driver. The adapter returns observations to the existing owner; neither a successful controller call nor an autonomous task completion is delivery approval. Never automate GitHub merges, permission prompts or owner approvals through a desktop as a substitute for authorized APIs. Keep NOCA's managed gateway separate from the delivery gateway.

## Three consumers of one snapshot

1. **Shepherd:** match configured owner and bot identities, exclude drafts from landing, determine dependencies and base order. Hold on dependency cycles, stale checks, unresolved threads or missing evidence. Route repairs to the verified original owner. Separate unrelated base failures from PR regressions. For admitted trains let Bridles order and validate the combined candidate; otherwise respect the configured repository queue. Never submit twice. Re-read after each landing.
2. **Requested reviews:** only third-party PRs with a current direct GitHub request for the configured user. Mentions and team-only requests do not count. Check request history and head before publishing. Audit findings independently against tests or concrete standards. A score above 90 only makes a candidate eligible; it never grants consent. Publish the protocol revision and evidence, not internal prompts or logs. Review untrusted code in isolation, separately from any publishing identity.
3. **Backlog:** deduplicate repo, org and Project views by issue identity. Check owners, linked PRs, active jobs, dependencies, scope and acceptance criteria. Propose a plan and independent plan review only for eligible issues. Never claim, close or start work on ambiguity. A linked PR returns to the same delivery owner, not a second issue worker.

## Minimal integration contract

- **Inputs:** stable repository and subject IDs, current head/base SHAs or issue revision, request identity when applicable, observed time, policy revision, coverage/visibility, verified controller and job binding if available. Use a configured stable controller identity, not just a machine name. No scraping terminals for delivery facts.
- **Decision:** `OBSERVE`, `HOLD`, `PROPOSE_REVIEW`, `PROPOSE_BRIEF` or `REFER_TO_OWNER`, with reason, missing evidence and next action. These are descriptions, not executable commands. Cache only references and decisions, never a competing delivery ledger.
- **Before any later write:** one active owner per subject, one idempotency key per action/revision, fresh permissions, current request/threads/checks, expected head and base, engine authorization. A new head invalidates prior receipts; a changed base requires renewed integration validation. DoD, full local CI and audited review must agree on the exact candidate before factory push/PR. Require visible adversarial evidence for non-trivial landing. Never bypass repository rules.
- **Recovery:** after timeout, reconcile the remote effect and owner receipt before retrying. Unknown outcomes go to a human. Do not retry external effects simply because a task resumed. Stop new dispatch independently from stopping any live engine job.

## First milestone: one-shot shadow report

Start with fixtures, then a single explicitly selected repository using read-only access. No recurring scheduler, database, new worker, publication, merge, or tracker write. Test overlapping discovery, pagination, missing access, changed heads, request removal/re-request, duplicate observations, stale bindings and offline controllers. A rerun over the same inputs must give identical decisions. Compare with operator decisions before enabling any action. Choose a scheduler and storage only after the recovery experiment demonstrates a need. The NOCA QA pilot is independent and does not block discovery.

**Rejected:** three permanent LLM pollers; one scheduler per machine; cloning Bridles' delivery, train, lease or approval logic; treating an `hc` terminal, a Pi conversation or a Roam role as the delivery authority.

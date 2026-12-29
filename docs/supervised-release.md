# Supervised work, automated release

**Live GitHub writes, disabled by default.** The writer can be supervised while the release controller operates autonomously. This is a separate, explicitly **factory-owned** route, not a way to publish an unsigned Bridles job. Never configure a second owner for a change. For Bridles-owned work, use its signed protected admission with a manual writer and its own standing approval and shipping checks. An existing unsigned Bridles job remains supervised; there is no fallback, promotion or takeover here.

## Operating contract

- Use one trusted controller account on one host. Keep policies, reports, state and GitHub credentials outside checkouts and inaccessible to writers and models. The controller trusts its operator and the upstream evidence issuer. File permissions do not isolate processes running as that same OS user. No signing key is needed for this route.
- The authorized writer/integration process publishes an immutable same-repository branch `factory/HEAD` **after** the pre-push checks. `HEAD` is the full lowercase 40-character candidate SHA, not the literal word. This command never pushes, rewrites or deletes branches. Protect the source against updates and deletion until merged. GitHub PR creation takes branch names, not an atomic expected SHA; the controller rechecks both heads and holds on drift.
- Require real target branch protection, required hosted checks and reviews, stale approval dismissal, thread resolution and a GitHub merge queue with checks on `merge_group`. Use a non-bypass GitHub identity. No administrator merge, direct merge, queue jumping, review submission or branch setting changes are implemented. Configure one candidate per merge group for deployment; a combined or rebased result requires separate qualification.
- For deployment configure **one** trusted receiver of GitHub `deployment` events, with its own environment restrictions, approval gates, rollout and verification. It must deploy exactly the requested SHA, authenticate the controller, reject stale or duplicate requests and report a deployment status from the pinned numeric GitHub actor ID. Do not combine with a second deploy-on-push workflow. The Deployments API creates a request, not an infrastructure deployment by itself. Without a receiver, omit `deploy`. A reported success is not independent functional QA.

## Explicit authorization

Use the [local loops policy](loops.md) with the actual short hostname and exact gh viewer login. The new optional `release` section is independent of model actions. Example, not installed:

```json
{
  "host": "my-controller", "user": "release-bot", "max_jobs_per_day": 2,
  "repositories": {
    "owner/demo": {
      "id": "REPLACE_WITH_REPOSITORY_NODE_ID", "owner": "factory",
      "mode": "autonomous", "actions": [],
      "release": {
        "writer": "supervised", "target": "main", "environment": "development",
        "production": false, "receiver_id": 123456,
        "actions": ["open", "enqueue", "deploy"]
      }
    }
  }
}
```

Only ordered prefixes of those three actions are accepted. Set `receiver_id` to `null` for PR-only or PR + queue. `mode` governs dispatch, not writer supervision. Shadow, assisted, external and Bridles ownership cannot authorize this route. Enabling a release policy alone does not dispatch anything. The release slot is separate from the model budget: one new admission per repo per UTC day, one GitHub write per step, serialized with the analysis scheduler.

A trusted operator or CI integration must supply private JSON files (`0600`) under `~/.config/herdr-factory/releases/`. No automatic issuer is installed. `factory release policy` prints the policy digest. Hashes below are SHA-256 of canonical JSON (`json.dumps(value, sort_keys=True, allow_nan=False).encode()` in Python). `HEAD.json` is the ticket:

```json
{
  "repo":"owner/demo", "repository_id":"NODE_ID", "target":"main",
  "policy_sha256":"POLICY_DIGEST", "head":"HEAD", "base":"BASE",
  "issued":0, "expires":0, "score":95, "blockers":[],
  "dod":{"head":"HEAD","base":"BASE","verdict":"PASS","sha256":"REPORT_DIGEST"},
  "local_ci":{"head":"HEAD","base":"BASE","verdict":"PASS","sha256":"REPORT_DIGEST"},
  "functional":{"head":"HEAD","base":"BASE","verdict":"PASS","sha256":"REPORT_DIGEST"},
  "review":{"head":"HEAD","base":"BASE","verdict":"APPROVE","sha256":"REPORT_DIGEST"},
  "audit":{"head":"HEAD","base":"BASE","verdict":"CONFIRMED_APPROVE","sha256":"REPORT_DIGEST"}
}
```

Use Unix seconds, valid at most 24 hours. Each `HEAD/GATE.json` (`dod`, `local_ci`, `functional`, `review`, `audit`) contains `repository_id`, `head`, `base`, `gate`, `verdict` and nonempty `evidence` describing the verified result. Review adds `score` (integer >90 up to 100) and `blockers: []`. Audit adds `review_sha256` binding that review. The issuer is responsible for independent reviewers, full CI, relevant functional tests, dependency ordering, exclusive ownership and truthful reports. These are private attestations, not self-authenticating evidence. Never issue them from model output alone. The visible PR body includes verdicts and hashes, not private reports.

## Execution and recovery

```text
/factory release plan HEAD
/factory release status HEAD
/factory release step HEAD
```

The Pi step confirms one live action against the exact ticket. For automatic operation run `factory release watch HEAD` in a dedicated shell or invoke `factory release step HEAD` from an authorized scheduler. The watcher polls once per minute without LLM calls. `factory loops stop` inhibits new requests but does not cancel in-flight calls, an existing PR, a queued merge or an external rollout. The loops watcher alone does not start releases.

1. Verify the policy, evidence, account, repository, protected target, published revision and absence of an existing PR for this branch. Open a non-draft PR.
2. Wait for approved review decision, no pending requests or unresolved threads, clean mergeability and green hosted status checks. Enqueue with `expectedHeadOid`. Only GitHub merges. Removal from the queue is a persistent hold, never an automatic requeue. The filtered GitHub timeline must show one entry by the configured user into the expected queue and then the matching merge, without removal. Missing or ambiguous history requires reconciliation.
3. Require the exact PR to be merged at the current target tip, with the original base as first parent and the candidate tree unchanged. Request deployment of the **merge SHA**, never a moving branch. Use `auto_merge: false`, retain GitHub's default required contexts, and refuse a pre-existing deployment of that SHA to that environment. Wait for a trusted receiver's success report.

Local receipts: `~/.local/state/herdr-factory/loops/HEAD.release`. A pending intent is durable before every write. If interrupted, inspect the receipt, original controller, PR, queue and deployment records. Never delete an uncertain receipt to trigger a retry. There is no blind replay, automatic takeover or distributed lock. A stale base, ticket change, partial API response, changed ownership, missed queue entry or unavailable runtime can require manual reconciliation. `status` is local history, not live verification. Test coverage uses simulated GitHub writes; no live release is implied.

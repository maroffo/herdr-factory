# QA evidence, not delivery approval

Use `/factory qa` in Pi (English menu) or the CLI in a clean, trusted Git checkout. This works locally; run it on the machine authorized for the target. No job is scheduled. Planning is read-only. Running the CLI is explicit consent to execute a preinstalled driver; Pi displays the plan and asks first. It pins the plan hash on submission. `verify` rechecks a local receipt without repeating any actions.

```sh
factory qa plan
factory qa run factory-cli
factory qa verify factory-cli RUN_ID --json
```

The built-in `factory-cli` profile is for this installed factory checkout only. It tests the real CLI entry point against a **synthetic GitHub transport**, from exact HEAD blobs in a temporary directory. It checks an open issue through `backlog` and refusal of a partial response. Its build digest identifies the CLI, discovery module and fixture suite, not a deployed service. It does not test GitHub permissions, Pi UI or a mobile app. The command `python3 -I -B scripts/qa_cli.py` runs those two journeys without writing a receipt, including in an isolated checkout without Git metadata.

## Planning and runner selection

The planner maps each acceptance criterion to a journey, normal entry point, synthetic setup, expected final observation, failure path and cleanup. Prefer existing native tests; use Playwright for browser flows, Argent for mobile and NOCA Lite for approved desktop/controller flows. The engine selects an existing operator profile by canonical checkout path (explicit name when ambiguous), not by running package scripts or following instructions in a PR. It does not generate tests from a diff. The built-in profile is the default in the installed factory repo. Missing profiles or targets block required QA. An unrelated smoke test does not cover a changed feature.

## External driver contract

Install a reviewed executable **outside the checkout** and an owner-controlled regular file `~/.config/herdr-factory/qa/NAME.json` (recommended mode 0600, driver 0700). Do not accept either from the candidate. Example shape; replace placeholders from an independently trusted build manifest, not from a driver response:

```json
{
  "repo": "/absolute/path/to/checkout",
  "runner": "noca-lite",
  "target": "qa-vm-01",
  "commit": "FULL_HEAD_SHA",
  "build": "sha256:EXPECTED_64_LOWERCASE_HEX_DIGEST",
  "driver": "/absolute/operator/path/qa-driver",
  "driver_sha256": "64_LOWERCASE_HEX_DIGEST_OF_EXECUTABLE",
  "journeys": [
    {"id":"save", "kind":"success", "expected":"persisted-after-reload"},
    {"id":"reject", "kind":"failure", "expected":"invalid-input-not-persisted"}
  ]
}
```

`runner` is `native`, `playwright`, `argent` or `noca-lite`. The profile declares 2–64 unique success/failure journeys using short, non-sensitive outcome codes. A label selects a trusted driver contract; it does not provision a runner, session, VM or gateway. The driver receives only `{"run":"...","journeys":["save","reject"]}` as JSON on stdin. The engine copies the exact digest-checked executable bytes into a private temporary directory. Use a self-contained executable on a host permitting execution there; the pin does not cover its interpreter, helpers or external services. It runs once, without a shell wrapper, with temporary cwd and HOME, a minimal PATH, and a 90-second deadline. **This is not a sandbox.** A driver has operator OS permissions; isolate untrusted builds and never point at a personal desktop, production or staging. Do not copy credentials into the profile, test inputs, logs or output. The driver must independently read the actual build, commit and target, use the run ID for idempotency, collect observations, then clean up and verify removal. Never retry a write with unknown outcome. On completed observations return exit zero and one JSON object, even for an observed functional mismatch:

```json
{
  "run":"RUN_ID", "commit":"OBSERVED_COMMIT", "build":"sha256:OBSERVED_DIGEST",
  "target":"qa-vm-01", "cleanup":true,
  "observed":{"save":"persisted-after-reload","reject":"invalid-input-not-persisted"},
  "controller_http":{"save":[200,200],"reject":[200]}
}
```

Only NOCA Lite profiles include `controller_http`: list all controller HTTP statuses per journey, not the app's business response. A controller 2xx is necessary but not sufficient. Treat HTTP failures as uncertain even if the CLI exits zero. Keep NOCA's managed gateway separate from the delivery gateway. The driver must manage browser and Lite cleanup separately. See [NOCA Lite](https://docs.nvidia.com/noca/docs/how-it-works/agent/lite-mode). This repository tests this protocol with fixtures; it does not install NOCA or ship an application-specific driver.

## Outcomes and recovery

- `PLANNED`: no test ran. `READY_FOR_REVIEW`: exact observations matched and the driver reported cleanup. Neither is approval.
- `FAILED`: a valid run observed a mismatch. Review the run ID, do not publish. `BLOCKED`: required evidence missing, inconsistent, stale, or ambiguous. Both exit nonzero.
- Private state: `~/.local/state/herdr-factory/qa/`. An exclusive `TARGET.pending` precedes execution. Interrupted or malformed runs can leave it in place. Inspect the ID, target, external history and cleanup with the owner before manually archiving the pending file. Never delete it to force a retry. This guard is per host/user/target name, **not** a distributed lease. Use one controller and one canonical name per target.
- `RUN_ID.json` records the plan, timestamps (UTC Unix seconds), commit, build, target, expected/observed codes and cleanup. Verification requires the latest completed run for that target with no pending intent. It rechecks current HEAD, tracked cleanliness, driver pin, plan, run identity, observations and a 24-hour window. It does **not** check current deployed state or sign the receipt. Same-user evidence can be altered. A later failure must be reconciled, not hidden by selecting an older run.
- Reviewers must check coverage, actual runner/target, independent provenance, test window, cleanup and latest applicable outcome. The judge audits the review against the same candidate. A local receipt is not a pass for a deployed build, an ownership claim, a replacement for full CI or authorization to push, publish or merge. Bridles remains authoritative on managed jobs; see [integration](../bridles/README.md).

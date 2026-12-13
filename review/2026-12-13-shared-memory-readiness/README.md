# Shared-memory placement readiness

The [architecture roadmap](../2026-10-11-system-architecture/FINAL-ROADMAP.md#the-order-to-implement) starts with free-resource eligibility, approved data scope, placement, backup, and recovery custody. The Windows fake-data demo already has client coverage. The [continuation report](../2026-11-24-shared-memory-continuation/README.md) records a successful isolated client recheck and a blocked Oracle host probe. The first milestone remains open for live shared memory.

## Evidence required

| Check | What the project needs | Evidence on 13 December 2026 |
| --- | --- | --- |
| `oci_free_budget` | Confirm that the intended resources in the account and region fit the Always Free budget. | The owner previously reported that the old instance was Always Free. That report leaves current resource and account limits unverified. |
| `oci_host_placement` | Confirm the target host is running, reachable through the private route, and has capacity for the bounded demo. | The December recovery checks reached the provider and found quota headroom. Launch attempts returned host-capacity errors, and the project ledger has no later verified boot or service result. |
| `approved_data_scope` | Obtain explicit approval of the fields, retention, and placement of new shared records. | The design limits the demo to generated records. Live private scope still needs approval. |
| `backup_cost_and_destination` | Confirm the private encrypted backup destination, effective cost limits, scoped access, and readback of the exact artifacts. | A restricted B2 pilot transferred and recovered generated ciphertext. Current caps, durable access and the live destination are unverified. |
| `independent_latest_state` | Establish a current witness before source loss and show that it survives, rejects old evidence, and handles a pending publication. | The [placement plan](../2026-10-21-oracle-recovery/placement-plan.md#required-acceptance-evidence) defines the drill. Earlier remote recovery seeded trust from the incoming fixture packet. |
| `separate_key_custody` | Retrieve the recovery key after source loss through separate protected custody. | The owner selected Bitwarden Free and a separate offline copy and reported a harmless rehearsal. The LYA recovery key has yet to undergo that drill. |

Oracle lists eligibility and quota separately from physical host capacity. Keep those as distinct observations. [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) · [Oracle host capacity](https://docs.oracle.com/en-us/iaas/Content/Compute/Tasks/troubleshooting-out-of-host-capacity.htm)

For B2, verify the scoped key and the effective caps separately from the encrypted round trip. For key custody, use the project's existing Bitwarden and offline-copy plan. A Bitwarden account-restricted encrypted export depends on the original account and can become unreadable after encryption-key rotation. [B2 application keys](https://www.backblaze.com/docs/en/cloud-storage-application-keys) · [B2 data caps](https://www.backblaze.com/docs/cloud-storage-data-caps-and-alerts) · [Bitwarden encrypted exports](https://bitwarden.com/help/encrypted-export/) · [LYA custody guide](../../docs/guides/LYA_MEMORY_KEY_CUSTODY.md)

## Run the offline check

Run these commands from the repository root.

```powershell
python tools/shared_memory_readiness.py review/2026-12-13-shared-memory-readiness/evidence.json --as-of 2026-12-13
python -m unittest -v test_shared_memory_readiness
```

The [evidence snapshot](evidence.json) contains only fixed check IDs, dates, and status labels. Update a status to `verified` only when the corresponding evidence is available and current. `reported`, `partial`, `blocked`, omitted checks, and stale verification all keep the overall result blocked. `--max-age-days` defaults to 30 calendar days and can be adjusted for a specific assessment. A verification made exactly that many days ago is current.

The tool returns `0` when the submitted evidence is complete, `1` when it leaves blockers, and `2` for invalid input. It reads the named input file and reports the supplied dates and status labels. `evidence_complete` describes the input against the checklist. Deployment and access decisions remain with the owner and the existing runtime controls.

## Verification

The owner subsequently approved synthetic cross-device qualification while keeping private records local. A local Oracle session check found expired authentication. A read-only connection attempt timed out. Neither establishes the host's current state. The original assessment remains unchanged. See the [follow-up integration checks](../2026-12-13-project-review/README.md#shared-memory) for evidence from the local test service.

Antigravity generated the checklist validator and tests from a generic library-catalog brief. Automatic approval review blocked the original project-specific request because it contained nonpublic project details. LYA’s check IDs, evidence, and repository files stayed local. Independent review found that the initial CLI could reveal malformed arguments. Antigravity supplied a fix and regression, which were applied to the local entry point.

All 13 unit tests and three CLI scenarios passed. The scenarios exercised the [recorded blocked assessment](assessment-2026-12-13.json), a complete synthetic checklist, and invalid input with a fixed diagnostic. The [existing shared-memory selection](../2026-10-22-shared-memory/windows-20261213-readiness-recheck.json) passed all 14 fake-data tests with unchanged source hashes. The [first sandboxed run](../2026-10-22-shared-memory/windows-20261213-readiness.json) had eight fixture errors because Windows denied temporary hard links. The scoped rerun allowed those links. The checks used no real owner data, live cloud account, or physical phone.

# Oracle inference bridge

## Retry recovery from an existing OCI boot volume

From the repository root, use Python and the official OCI CLI with a local
profile. Copy the home region and the existing compartment, subnet and boot
volume IDs from the OCI Console into your local terminal.

For a workspace-local OCI CLI installation in `.venv-oci`, make it available
to the current PowerShell session before using `--launch`:

```powershell
$env:Path = "$(Resolve-Path '.venv-oci\Scripts');$env:Path"
oci --version
```

If the local CLI profile still needs setup, follow [Oracle's CLI configuration guide](https://docs.oracle.com/en-us/iaas/Content/API/SDKDocs/cliconfigure.htm).

```powershell
python -B tools/oci_boot_retry.py --region <home-region> --compartment-id <compartment-ocid> --subnet-id <subnet-ocid> --boot-volume-id <boot-volume-ocid>
```

Replace the angle-bracket placeholders before running. The command previews the
plan offline. It defaults to one A1 OCPU, 6 GB RAM and private IPv4. Use
`--ocpus 2` for 2 OCPUs and 12 GB, `--profile` for another local CLI profile, or
`--public-ip` if the reviewed subnet and access plan call for a public IPv4 address.
Check the tenancy's remaining Always Free compute allowance and the existing
boot volume's eligibility in the Console, then add `--launch` to start. The tool
checks the home region and takes the availability domain from the boot volume.

The tool makes up to 12 launch attempts by default, five minutes apart. Use
`--attempts` to set the limit. It retries explicit host-capacity rejections and
stops as soon as OCI accepts a launch. After an acceptance or an interrupted
request, inspect `lya-oracle-recovery` in Compute Instances before launching
again. Once it reaches `RUNNING`, verify SSH and the LYA service separately.
Keep the original boot volume backup and OCI signing key in their protected
locations.

Run `python -B -m unittest -v test_oci_boot_retry` for the simulated OCI checks.

T02 update (2026-09-19): an OpenRouter route is implemented but disabled. It accepts
only exact free-model IDs ending in `:free`, requires a pinned upstream provider,
sets gateway fallback false and rejects a different provider reported by the response.
Live synthetic checks verified provider pinning, then rejected both tested free
routes for latency/completion failures. Direct NVIDIA Nemotron 3.5 Lightning also
failed the eight-second gate on laptop and Oracle. See
`archive/history/reviews/2026-09-19-openrouter-live/README.md` and
`archive/history/reviews/2026-09-19-nvidia-lightning/README.md`.

T02 update (2026-09-18): local sources now include persistent token reservations,
Retry-After cooldowns, canonical upstream grouping, POSIX wall-clock bounds and an
optional cancellable stdin session. These changes are tested but NOT deployed.
Both NVIDIA candidates failed the Oracle eight-second acceptance limit and remain
disabled. Run `check-t02.cmd` for 81 offline checks. Full evidence and the deployment/
rollback gate: `archive/history/reviews/2026-09-17-T02-backup/README.md`. Do not set local
`session_protocol: true` until matching server sources are deployed and verified.

Local desktop update (2026-09-24): the default non-session SSH call now uses
the existing bounded `cloud/ssh_session.py` process helper. It closes stdin
after the JSON request, preserving the server's one-request protocol, and a
Stop event can terminate the local SSH process. A local fake-process test
proved normal completion and prompt cancellation; no live Oracle call was
made. The server's optional session cancellation protocol still requires
matching deployed server code. Local SSH termination alone does not prove an
upstream provider immediately stops computing or releases quota.

Updated 2026-09-14: public-text Groq is active through the desktop/Oracle bridge.
NVIDIA routes remain disabled after failed live reliability checks; there is one
active provider. Private context is denied. See
[LYA_MODEL_STRATEGY.md](../docs/plans/LYA_MODEL_STRATEGY.md) for the current policy, shortlist
and verification limits. The version-2 `provider.example.json` is disabled by
default and differs intentionally from protected active configuration. See
`archive/history/reviews/2026-09-14-live-models/README.md` for live evidence and accuracy failures.

Prepared 2026-09-14. Uses one standard-library Python process per SSH request;
no HTTP listener, daemon, container, extra package or private-memory database.
The desktop remains responsible for identity, permissions and memory retrieval.

`inference.py` accepts one JSON object on stdin and returns one JSON response.
Only validated text messages are forwarded; no tools are enabled. Limits: 64 KiB
input, 12 messages, up to 2,048 completion tokens per route. Version 2 allows at
most two independent eligible attempts within its routing window and maintains a
daily attempt cap/cooldowns in private SQLite state. The desktop SSH timeout is
30 seconds. The attempt cap is not a dollar spending cap. Legacy single-provider
configuration still uses a 400-token default; it is not activated on this server.

`brain/oracle.py` is opt-in via ignored `desktop/oracle.local.json` containing
`host` and `key_file` (path within the project). Do not create that configuration
until the chosen provider has been configured and tested. Without it, the existing
local model selection remains unchanged. SSH uses the pinned local known-hosts
file and runs without a visible console window. The login key currently has full
Ubuntu account access; restricted deployment credentials are a later hardening
gate before wider distribution or mobile access.

Remote layout: `/home/ubuntu/lya/inference.py`; a later `provider.json` beside it
must be mode 600 and follow the version-2 template. Never commit or log that file.
The backend returns a configuration error until it exists. It supports fixed
Groq/NVIDIA/HF endpoints plus an operator-configured OmniRoute endpoint. No endpoint
is chosen by a model. Keep each gateway's upstream pinned and correctly declare
shared failure domains. Router state has counters/cooldowns, no prompt content.
Only the selected Groq credential was later transferred via encrypted SSH for
activation. NVIDIA and unrelated .env credentials were not persisted remotely.

`cloud/evaluate_models.py` is an explicit LIVE command, not an offline test. It
uses only the fixed synthetic rubric, stops on a failed request, and writes its
results to a new path under `review/`. It never executes generated code. Example:
`python -B -m cloud.evaluate_models --provider groq --output review/new-run/groq.json`.
Successful HTTP completion still requires answer review; it is not a pass score.

Provisional model recommendation: GPT-OSS 120B through Groq for text reasoning.
Reasoning, structured outputs and tool-use capabilities are documented, but LYA
has not benchmarked this model or enabled those tools. Compare it on an explicit
synthetic task set (planning, corrected facts, abstention, Tamil/English and quota
failures) before calling it the best fit. Keep the current single-client council
labelled as multiple perspectives, not independent confirmation.

- [Groq model capabilities](https://console.groq.com/docs/model/openai/gpt-oss-120b)
- [Groq account rate limits](https://console.groq.com/docs/rate-limits)
- [Groq data handling](https://console.groq.com/docs/your-data)
- [Gemini pricing and free-tier data use](https://ai.google.dev/gemini-api/docs/pricing)

Gemini is a candidate for a later multimodal comparison. Free API availability,
account limits, privacy terms and benchmark quality must be verified for the
specific model before activation. No provider is guaranteed perfect or unlimited.

Offline checks: `.venv-ui/Scripts/python.exe -B test_oracle.py` uses mocked network
and SSH, fake credentials and no real key reads. Real SSH smoke testing must be
reported separately from these component checks.

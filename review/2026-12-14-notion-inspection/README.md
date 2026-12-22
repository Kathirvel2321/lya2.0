# Notion destination inspection

The earlier adapter matched a paragraph and its parent ID without retrieving the page. A simulated published page produced a confirmed write. After the change, the same case stopped on the first page read and made zero modifications. A [second test](../../cloud/portable_notes/check_inspection.mjs) changed a previously valid page's publication status immediately after a successful write. The queue blocked the Telegram step, stayed blocked after restart and required review. A fresh check then confirmed the existing revision without another write.

The [Windows results](windows.json) cover 68 passing Node checks and one Python test. Windows denied a file symlink fixture. Directory junctions and hard links passed. All Notion responses were simulated and the Telegram CLI test used a local loopback address. No account, live fee, external visibility or device behavior is verified by this report.

## Destination contract

The [pilot guide](../../cloud/portable_notes/README.md) uses the one-paragraph `syncDraft` from [the sample renderer](../../cloud/portable_notes/tgcloud/lib/sample.js). The multi-block display draft is deliberately ineligible. The REST contract follows the [Notion versioning documentation](https://developers.notion.com/reference/versioning) for `2026-12-01`.

| Operation | Evidence required |
| --- | --- |
| [Retrieve page](https://developers.notion.com/reference/retrieve-a-page) | Matching page ID, standard page or workspace parent, sole title property with the exact generated plain title, outside trash, no custom page definition, explicit null public URL. A returned lock flag must be false. |
| [List children](https://developers.notion.com/reference/get-block-children) | A request for up to two blocks must return a complete list of exactly one. No next cursor or additional page is allowed. The block must match the configured ID and parent, have no children and contain a single unformatted sample paragraph. |
| [Update block](https://developers.notion.com/reference/update-a-block) | Only the approved synthetic revision can be sent. Verify the returned block and exact new content. Then repeat the page and child reads before treating the delivery as confirmed. |

Antigravity drafted the [target validators](../../cloud/portable_notes/notion_target.mjs) and [initial tests](../../cloud/portable_notes/check_notion_target.mjs) using only requirements and API field names. Review added custom-page and equation rejection and shared the plain-text validator with the paragraph reader. The [adapter](../../cloud/portable_notes/notion.mjs) keeps the existing queue fingerprint, 64 KiB response ceiling, ten-second per-request timeout and redirect rejection.

## Read-only operation

An authorized controller can use the [pilot command](../../cloud/portable_notes/pilot.mjs) with `--inspect-synthetic` and supply a bounded JSON object through a noninteractive pipe. Only the two approval flags and the Notion object are accepted. The credential and identifiers stay out of arguments and output. Inspection never opens the export queue, inspects a local vault, invokes the Telegram CLI or writes to Notion. It does make external reads when used with a real credential. The tests injected [generated responses](../../cloud/portable_notes/offline_notion.mjs).

| Outcome | Interpretation |
| --- | --- |
| `matched` | The expected sample was present. Revision 0 is ready, 1 is blue, 2 is green and 3 is the removal marker. |
| `blocked` | Access or shape did not match. Review the exact destination. No automatic repair. |
| `retry` | Wait at least `retryAfter` seconds before another inspection. A standalone read does not persist a retry schedule. Follow [Notion request limits](https://developers.notion.com/reference/request-limits). |

[Notion page metadata](https://developers.notion.com/reference/page) can signal public publication. A null URL does not establish exclusive access. Review [sharing, parent and teamspace permissions](https://www.notion.com/help/sharing-and-permissions) separately. The operator still needs confirmation of no-charge access and explicit approval for the intended test page. Keep a single writer. Page and block requests are separate, so an edit or sharing change can race with a write. A later block can stop further handoff but cannot undo an earlier write. Historical versions and previous Telegram messages remain outside the sample.

## Reproduce offline

Use the [pilot dependencies](../../cloud/portable_notes/README.md#setup-and-checks) and run from the repository root.

```powershell
npm --prefix cloud/portable_notes test
.\.venv-ui\Scripts\python.exe -I -B cloud/portable_notes/check_vault.py -v
npm --prefix cloud/portable_notes run demo
```

The [live readiness assessment](../2026-12-13-portable-notes/README.md) still requires an independently verified integration and a real device trial. Any connector-only exercise is separate from the runtime REST integration.

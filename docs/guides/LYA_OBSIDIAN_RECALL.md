# Recall LYA project notes from Obsidian

For ordinary project conversation that saves to LYA’s encrypted store, use [automatic project memory](LYA_PROJECT_MEMORY.md). With that feature enabled, new phone approval observations go to the encrypted store.

Since 2026-12-24 LYA also [writes project news here and checks it before answering](../../review/2026-12-24-automatic-memory/README.md), without a command. She adds dated lines at the end of a note and never changes your own text.

Use a dedicated local Obsidian vault for project knowledge. LYA reads UTF-8 Markdown in `Projects`, `Decisions`, `Known Fixes`, `Learned` and `Ideas`, including their visible subfolders. Use ordinary local files. Linked folders, hidden files, Windows reparse points and notes larger than 64 KiB are skipped. Keep the five folders within the 512-entry search budget.

Markdown is plain text. The desktop selected-note backup excludes these files. The [synthetic restore rehearsal](../../review/2026-12-14-local-notes/README.md) uses a disposable folder and leaves the configured vault alone. See [Obsidian's backup guidance](https://obsidian.md/help/backup).

Create the vault in Obsidian, then start LYA from PowerShell in the LYA checkout with the actual local folder path.

```powershell
$env:LYA_OBSIDIAN_VAULT = 'C:\path\to\LYA Knowledge'
.\launch-lya.cmd
```

Keep your usual launcher flags if you use Bitwarden or local speech recognition.

After owner verification, type **Ask Obsidian why did phone approval fail last time?** or **Obsidian recall Atlas deployment**. LYA lists the best matching notes with their vault-relative filenames and excerpts. If a note contains a line starting with `Next step:`, LYA labels it as a recorded next step. It uses the note as reference text. The search runs entirely on the laptop without a model call or a persistent search index.

For a first test, create `Known   Fixes/Phone Approval.md` with sample content.

```markdown
# Phone approval

The sample push provider accepted the request. Display on the sample phone is still unconfirmed.

Next step: Open the Owner app during an active approval request.
```

## Desktop snapshots and changes

After owner verification, use the exact note title, filename without the extension, or a unique alias. For example, a local `Projects/Harbor Lab.md` note could contain these rows.

```text
# Harbor Lab
Aliases: Port / துறைமுகம்
2026-02-28 | Status | Prototype
2026-03-01 | Status | Testing
2026-03-01 | Blocker | Replace cable
```

* **Obsidian snapshot Port as of 2026-02-28** returns the last recorded value of each dated field through that day. Omit the date for today's snapshot.
* **What changed in Obsidian for Harbor Lab since 2026-02-28?** shows the status moving from Prototype to Testing and flags the new blocker.
* **Obsidian changes Port since yesterday** compares yesterday's values with today's. You can also use **a week ago**, **7 days ago**, **2 weeks ago** or an ISO date. The laptop's local date sets the cutoff.

Reports read one note and cite its path and entry dates. They cover status, decision, deadline, blocker, fix, next step, lead, location, colour and count. Multiple entries for a field represent successive values. A comparison shows net changes, so a change that was reversed disappears from the comparison. Use **Obsidian timeline Port status** to inspect intermediate entries. Use **Ask Obsidian** to search prose. Duplicate names or conflicting values at a comparison boundary require clarification or a note correction.

## Phone approval troubleshooting

In the native desktop, try **Why did the phone approval fail?** LYA checks the current attempt and, in an authorized owner session, searches the relevant project notes automatically. **Send the phon aproval agin** can invoke the existing phone request. A request already waiting for the iPhone stays active. The existing passkey proof still controls owner access. If the push provider accepted the request, LYA reports that status separately from signed confirmation.

To let LYA remember clear reports such as **The approval notification didn’t appear**, also set `$env:LYA_OBSIDIAN_AUTO_CAPTURE = '1'` before launch. A phone-bound owner session is required. LYA records one standardized observation per reported outcome per UTC day in `Known Fixes`, with the time and the observation attributed to the owner. This setting does not record the conversation transcript. The notes are readable and editable in Obsidian.

Keep credentials in Bitwarden and sensitive owner records in the protected store. The Obsidian folder contains ordinary Markdown, which your operating system and any configured sync service can access. The connector is used by the native desktop. Run `connect-lya-storage.cmd` to choose the folder or connect Notion.

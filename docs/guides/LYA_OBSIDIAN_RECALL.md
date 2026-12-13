# Recall LYA project notes from Obsidian

For ordinary project conversation that saves to LYA’s encrypted store, use [automatic project memory](LYA_PROJECT_MEMORY.md). With that feature enabled, new phone approval observations go to the encrypted store.

Use a dedicated local Obsidian vault for project knowledge. LYA reads UTF-8 Markdown in `Projects`, `Decisions`, and `Known Fixes`, including their visible subfolders. Use ordinary local files. Linked folders, hidden files, Windows reparse points and notes larger than 64 KiB are skipped. Keep the three folders within the 512-entry search budget.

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

## Phone approval troubleshooting

In the native desktop, try **Why did the phone approval fail?** LYA checks the current attempt and, in an authorized owner session, searches the relevant project notes automatically. **Send the phon aproval agin** can invoke the existing phone request. A request already waiting for the iPhone stays active. The existing passkey proof still controls owner access. If the push provider accepted the request, LYA reports that status separately from signed confirmation.

To let LYA remember clear reports such as **The approval notification didn’t appear**, also set `$env:LYA_OBSIDIAN_AUTO_CAPTURE = '1'` before launch. A phone-bound owner session is required. LYA records one standardized observation per reported outcome per UTC day in `Known Fixes`, with the time and the observation attributed to the owner. This setting does not record the conversation transcript. The notes are readable and editable in Obsidian.

Keep credentials in Bitwarden and sensitive owner records in the protected store. The Obsidian folder contains ordinary Markdown, which your operating system and any configured sync service can access. The connector is used by the native desktop. Notion still needs a separate connection.

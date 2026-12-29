# Automatic project memory

## Resume a project from Desktop or Phone Chat

Verify as the owner, then ask **Where did we leave off?** or **Where did we leave off on project Atlas?** The recap reads project notes from the configured Obsidian vault and the Notion page you approved. It also uses existing encrypted project notes and open tasks tagged for that project, such as `[project atlas] Verify alert delivery`. If you omit the project name, LYA uses the saved focus or asks you to name the project when the scope is unclear.

For Obsidian, LYA reads supported Markdown notes such as `Projects/Atlas.md` or notes in `Projects/Atlas/`. Set the existing `LYA_OBSIDIAN_VAULT` to the vault location available to the laptop service. On the connected Notion page, use a heading such as **Project Atlas**, or start a block with `[project atlas]` to identify its project. LYA reads the text blocks on that page. It does not search the rest of the workspace or follow child pages. Neither source is imported into the laptop database.

When no next step is already saved, LYA proposes an eligible task and names Notion as the destination. It gives priority to tasks marked high with the existing estimate format, then picks the oldest eligible task. Reply **yes** or **save it** in the same conversation to save one Notion to-do. LYA checks that Notion returned the saved item. Check it off in Notion when finished to stop recommending that step. The original laptop task keeps its own status.

You can say **cancel** or change the subject to discard a proposal. Ask for a fresh recap if the task, project focus, approved page, or saved next step changes. When Notion is disconnected or unavailable, LYA shows the sources it could read and does not save a laptop copy. The explicit workflow works with automatic capture off.

## Save a task or private note in chat

After verifying as the owner in Desktop or Phone Chat, try **Add review the demo to my tasks** or **Remember that the practice room is Rowan**. LYA previews the text and destination. Reply **yes** or **save it** in that conversation to confirm. Reply **cancel** to discard the proposal. A new topic, an expired verification, or three minutes of waiting also clears the proposal.

For **Save this: check the demo lighting**, choose **task** or **note** first, then confirm the preview. If you omit the content, LYA asks what to save. These standalone English requests work with the local model off. The task list and private notes use the existing encrypted owner store shared by both chat surfaces. For a project next step in Notion, use the project recap above.

## Enable automatic desktop capture

Start the native desktop with automatic project memory enabled. Use your existing launch command in the same PowerShell window.

```powershell
$env:LYA_PROJECT_MEMORY_AUTO = '1'
.\launch-lya.cmd
```

Verify the owner session with your phone. Then try these messages in the desktop panel.

1. **We’re working on Atlas.** LYA uses Atlas as the current project.
2. **We decided to deploy from the home laptop.** LYA saves the decision and shows its note number.
3. **The next step is to test notification delivery.** LYA saves the next step.
4. **Where did we leave off?** LYA gives a project recap with saved note numbers. **What did we decide?** returns recorded decisions, and **What’s next?** returns the most recently saved next step.

You can also say **For Atlas, we settled on testing one device at a time**, **The fix was to renew the push subscription**, or **What was the push subscription fix for project Atlas?** LYA resumes your selected project after a restart, even if a phone approval observation was saved more recently. If an older database has several projects and no saved selection, LYA asks which one you mean. Use **Close project context** to end it without deleting notes.

## Keeping the project current

- **I finished testing notification delivery.** If it matches the open next step, LYA marks it complete. You can also say **I finished the next step** or **Complete note 12**. A new next step supersedes the previous one. Completed and superseded steps remain in note history during their retention period.
- **Replace note 12 with Deploy from the office laptop.** LYA updates the named decision in the current project and advances its revision. If you say you decided on something else without identifying the earlier decision, LYA asks which note to replace.
- **Pin note 12.** LYA keeps that note until you remove it. Unpinned automatic notes expire from recall after 90 days. Pin a note before it expires.

Notes go into the same encrypted database used for owner memory, scoped by the verified person and project. The default is `%LOCALAPPDATA%\LYA\lya.db.enc`. If you set `LYA_DATA_DIR`, the database is in that directory. Repeating the same active update within its retention period reuses the saved note.

Recognized memory turns use the desktop’s database. General questions in an active project can use the existing local model, if available. If the local model is unavailable, those questions stop there. A clear project reference with an unclear update gets a clarification before any save. Typo tolerance currently covers short recap phrases. Outside an active project, ordinary messages can follow the regular chat path. Type **private:** before a sensitive question outside project context to use private model routing. Voice transcription follows the speech engine configured in your launcher.

Use the credential entry flow for API keys and passwords. Bitwarden remains the credential store when configured. Automatic project memory needs no Obsidian vault or Notion connection. Existing Obsidian notes can still be searched with the explicit connector and are not imported automatically. This setup uses the native desktop’s configured database and does not set up cross-device sync.

To review or remove a saved note, use the existing owner memory commands. **Project atlas: show memories** lists recent retained notes and their labels, with a status for completed and superseded steps. **Project atlas: forget `<label>`** removes the specific note through the existing approval flow.

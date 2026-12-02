# Automatic project memory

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

# Keeping LYA's memory safe

## What could go wrong before

- All notes, people and settings were in one encrypted file with no spare.
- If that file was missing or empty, LYA started a blank memory without saying so.
- If the Windows-protected key file was missing, LYA made a new key that could not open the old memory.
- The only backup was manual. The owner had to select notes and store a new 44-character key each time.

## What changed

| Problem | Protection |
| --- | --- |
| Damaged or missing file | [Automatic copies](../../storage/safety.py) in `lya.db.enc.copies`: one that matches the last save, and one for each of the last seven days LYA saved something |
| Silent blank memory or new key | LYA stops and offers the newest copy. It keeps the damaged file. The key is copied too |
| Lost or broken laptop | [Daily backup](../../storage/backup.py) of all notes, tasks, reminders and routines to a folder the owner chooses, opened by a passphrase |

`check-lya-storage.cmd` shows whether the file is healthy and lists the copies. It shows counts, never notes. `check-lya-storage.cmd --go-back` can return to an earlier day.

## Turn on daily backup

1. Say or type `daily backup` in LYA as the verified owner.
2. Choose a USB drive or a cloud folder such as OneDrive.
3. Type a passphrase of at least 16 characters. Write it down away from the laptop. LYA cannot recover it.
4. Choose **Turn on daily backup** and approve it.

LYA makes and checks the first file at once, then one each day while the desktop is open. It keeps three files. On another computer, set up the owner, open **Restore** and enter the passphrase. Restore needs an empty owner profile.

## What is in the daily backup

| In it | Left out |
| --- | --- |
| Notes, tasks, reminders with their repeats, and routines with their names and older versions | The diary of what LYA did, so nothing can be undone after a restore. Also offers of a routine, storage choices, and everything listed under Privacy |

- Reminders and routines were added on 2026-12-26. A daily backup that was already on includes them from its next run. The [Backblaze copy](../2026-12-24-automatic-memory/README.md) uses the same file, so it includes them too.
- Files made before that still open and restore. A file with reminders or routines needs this version of LYA or a newer one. An older LYA says that the passphrase is wrong or the file is damaged.
- LYA never mixes a backup with what is already there. If the new laptop has a reminder or a routine of its own, delete it first or restore stops and says so.
- A reminder that rang after the last backup comes back with it, and LYA tells you about it once more.
- A restored routine gets no permission from the file. LYA reads its words again each time it runs.

## Privacy

- Copies and backups are encrypted. Backups exclude identity, faces, voices, passkeys and API keys.
- Forgetting a note, face or visitor also deletes the dated copies. A corrected or expired note can stay in a dated copy for up to seven days while LYA is used.
- A forgotten note can stay in the chosen backup folder until three newer backups replace it. A cloud service may keep its own history.
- Going back to an older copy also returns people and settings to that day.

## Checks

These ran on Linux with fake people and keys.

- [Tests](../../test_storage_safety.py) damage, empty and delete the file, remove the key, fill the disk, unplug the backup folder and restore on a second computer with a different key.
- Saving was killed at random moments 75 times. Every confirmed note was still there and every file opened.
- With 2,000 notes the file was 3.9 MB. A save took 35 ms with the copy and 28 ms without it.

For reminders and routines (2026-12-26), a second computer with only the file and the passphrase got back nine reminders and two routines, equal in every detail, and "work mode" ran there. Files moved between the previous and the new version in both directions as described above. After each of 1,979 earlier test sentences, everything LYA had saved also passed the check that a backup must pass to open.

Windows, a real USB drive or cloud folder, the real Backblaze service and the owner's real file were not tested.

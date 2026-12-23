# What LYA stores, for whom, where and how

This is the current rule for private information. The laptop's encrypted store is the only home for it. Synthetic note copies in Obsidian, Notion and Telegram stay separate, as described in [storage without Oracle](../../cloud/portable_notes/README.md).

## Whose information

| Person | What LYA may keep |
| --- | --- |
| Owner (administrator) | Identity, passkey public record, notes, projects, tasks, preferences and activity records |
| Friend or family member the owner adds | Name, role and preferences. Face or voice patterns only after separate enrollment, which is still deferred |
| Unknown visitor | Nothing by default. If the owner enables visitor photos, a pending face can be kept for 7 days |

Every note belongs to one person. LYA does not search one person's notes for another person.

## Where each kind goes

| Information | Place | Format | Kept for | Leaves the laptop? |
| --- | --- | --- | --- | --- |
| "Remember that ..." notes | `lya.db.enc`, table `memories` | Encrypted SQLite. Label and text are also encrypted one by one | 90 days, or until removed if you say "always remember" | No |
| Project decisions, fixes and next steps | Same table, with a project name | Same | 90 days unless pinned | No |
| Tasks | `lya.db.enc`, table `tasks` | Encrypted SQLite | Until removed | No |
| People, passkey record, preferences | `lya.db.enc` | Encrypted SQLite | Until removed | No |
| Face and voice patterns | `lya.db.enc` | Encrypted numbers, not photos or recordings | Until removed | No |
| Passwords and API keys | Bitwarden or Windows Credential Manager | Their own encryption | Until you remove them | Bitwarden syncs through its own service |
| Automatic copies of the database | `lya.db.enc.copies` beside it | Same encryption and Windows key | Last save, plus seven dated copies. Dated copies go when you ask LYA to forget something | No |
| Daily backup, if you turn it on | The USB or cloud folder you choose | Notes and tasks only, encrypted with your passphrase | Three newest files | Yes, if that folder syncs |
| Current conversation | Memory (RAM) only | Text | Cleared on lock, sign-out, long idle time or exit | Ordinary questions go to the chat provider you chose |
| Your voice recording | Memory (RAM) only | 16 kHz audio | Until the next recording or exit | Stays on the laptop with local hearing. The normal desktop launcher sends questions to NVIDIA |
| Your own long documents | Obsidian folder | Plain Markdown, not encrypted | You decide | Not by LYA |
| Speech and voice models | `models/` | Public model files | Until you remove them | They contain nothing about you |

The database is `%LOCALAPPDATA%\LYA\lya.db.enc`, or in the folder set by `LYA_DATA_DIR`. The desktop and LYA Phone Chat use the same file and take turns through a lock, so a note saved on one is available on the other.

## What to say

| Say | What happens |
| --- | --- |
| "Remember that my sister's birthday is on 14 March" | Saves for 90 days |
| "Always remember that I prefer short answers" | Saves until removed |
| "What do you remember about my sister's birthday?" | Reads the matching notes |
| "What do you remember?" | Reads up to six recent notes |
| "Daily backup" | Opens the backup screen for the verified owner |
| "Forget my sister's birthday" | Removes it on the desktop after the usual approval |

On the phone, choose **Verify owner** in Connection first. That approval lasts five minutes. Removing and correcting notes stays on the desktop. LYA refuses notes that look like passwords, PINs, keys or card numbers. This check uses patterns, so it can miss an unusual secret.

These requests follow fixed rules and never go to a chat model. Only the phrases above and close variants are recognized. Other wording is an ordinary question, which goes to the chat provider.

## Still open

- **Backup is off until you turn it on:** the database and its automatic copies are tied to this Windows account. Say "daily backup" to keep an encrypted copy that opens on another computer. See the [storage safety guide](../../review/2026-12-23-storage-safety/README.md).
- **Other computers:** there is no live sync between computers.

# LYA desktop credentials from Bitwarden

The normal Windows launcher uses [LYA Connections](LYA_CONNECTIONS.md). Launch with `--bitwarden` to read provider Login items from an unlocked Bitwarden session or save the NVIDIA credential after fresh phone approval.

## Owner setup

1. In a PowerShell window outside the coding agent, sign the Bitwarden CLI in once with `bw login`.
2. For manual setup, create a Bitwarden **Login** item for each provider you use. Put the API key in the item's **Password** field and use these exact item titles:

   | Provider | Item title |
   | --- | --- |
   | Groq | `LYA GROQ_API_KEY` |
   | OpenAI | `LYA OPENAI_API_KEY` |
   | NVIDIA speech | `LYA NVIDIA_API_KEY` |

3. Use each exact title once; duplicate matches are refused by the CLI.
4. From PowerShell in the project folder, run `.\launch-lya.cmd --bitwarden`. If the CLI is signed in but locked, this explicit session mode asks for the Bitwarden master password in a hidden native dialog. LYA syncs the encrypted vault and retrieves the requested values.

The CLI must be on `PATH`. Check with `bw --version`. The CLI's login, unlock, sync, retrieval and save commands are described in the [official Bitwarden CLI guide](https://bitwarden.com/help/cli/).

## Save or show a named secret

To recognize spoken commands on your laptop, launch with `--bitwarden --local-hearing` and unlock the vault. Wake LYA and say “I want to save a secret in Bitwarden” or “show me a secret.” LYA opens its form directly. Enter the name and type the value in the masked field. Approve the specific request on your phone. To reveal a secret, the phone may also request the owner passphrase. LYA shows a successful result in a temporary desktop dialog and clears it on close or after 30 seconds.

The command is recognized by a local phrase matcher. The form passes the secret to the Bitwarden CLI after phone approval. With the normal online hearing launcher, the opening phrase may go to the configured speech provider. Use the masked field for the secret value. Local hearing uses the installed English Whisper model when present and the existing Vosk recognizer otherwise.

Names Groq, OpenAI and NVIDIA use the provider items above. Other names use personal Login items named `LYA secret: <name>`. Names are matched exactly. An existing personal item with that name is updated after approval. Resolve duplicate names in Bitwarden before using LYA.

## Save the NVIDIA key from the glass panel

1. Run `./launch-lya.cmd --bitwarden` in PowerShell and unlock Bitwarden for this session. Set up [iPhone notifications in LYA](LYA_PHONE_OWNER_GATE.md#turn-on-returning-owner-notifications) if they are not already connected. Turn off private mode for the save so LYA can contact Bitwarden.
2. Say or type “Add NVIDIA key” or “I want to add a secret.” If LYA is in guest mode, approve owner sign-in first.
3. Enter the NVIDIA key in the masked field and select **Save**. Use the field for the value and chat for the command.
4. Review and approve the save on your iPhone. LYA creates the personal NVIDIA Login item or updates the password in the one existing item with that exact title. NVIDIA speech uses the saved value for later requests when NVIDIA speech is enabled.

The phone sees the action description. The typed value goes from the local form to Bitwarden through the CLI's standard input. LYA sends it to NVIDIA only when authenticating an NVIDIA request. If LYA cannot confirm a save, check the vault item before trying again.

## Scope and limits

- The normal desktop chat route uses Oracle or local inference unless you select a provider in Connections. The selected public chat route reads its Windows credential first and can use the corresponding Bitwarden item while the LYA vault session is unlocked.
- A second laptop needs its own Bitwarden CLI sign-in and unlock. The LYA owner passkey does not unlock the Bitwarden vault. Provider selection is stored separately on each Windows laptop.
- The independently started laptop phone service has its own process and reads Windows credentials. Unlocking Bitwarden in the desktop launcher does not unlock that service.
- In Bitwarden mode, NVIDIA hearing uses the vault key when available, then falls back to the key already saved in Windows, an environment key, or the hidden session prompt. A vault key saved after phone approval takes effect on the next NVIDIA speech request in that session.
- Credentials are cached only in the running LYA process and forgotten when it exits. No credential or Bitwarden session is written to a project file. LYA does not send vault data to its model provider; provider keys are sent only to their respective API when that route is used.
- This first connection does not wire Supabase, phone tokens, TLS private keys, Telegram runner credentials, NTFY, or optional Gemini/Jina/You/Hugging Face integrations. Those belong to separate processes or are not part of the default desktop provider route.
- The project-root `.env` was not inspected or removed. The default NVIDIA launcher no longer reads it, but separate provider diagnostic tools still support it. Remove the file only after the owner has saved the needed replacements in Bitwarden and confirmed LYA can start from them.
- Bitwarden CLI and LYA still run as the same Windows user. This removes plaintext keys from the workspace, but it is not a hard boundary against arbitrary code running with that same user's permissions. Use a separate Windows account for stronger separation from a coding agent.

Development uses simulated Bitwarden CLI output and signed phone approval fixtures. Verify actual iPhone delivery and vault changes on the owner's device before migrating the existing file.

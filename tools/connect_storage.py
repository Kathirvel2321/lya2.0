"""Set up where LYA keeps things: Obsidian, Notion and Backblaze. Or bring your notes back from Backblaze.

Keys are typed here, on your laptop, and are not shown. They are checked, then
kept in Windows Credential Manager. Nothing is sent from your notes by this tool.
"""
import getpass
import os
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from brain import obsidian
from security import provider_credentials
from storage import offsite, places, safety, store


def keep_key(name, value):
    try:
        provider_credentials.write(name, value)
        return True
    except Exception:
        print('Windows Credential Manager could not save the key. Nothing was changed.')
        return False


def status():
    chosen = places.choices()
    print('\nWhere LYA keeps things')
    print(f"  1. Obsidian:  {'ready, ' + str(obsidian._vault_root()) if obsidian.available() else 'not set up'}")
    for number, name, key in ((2, 'notion', 'NOTION_TOKEN'), (3, 'backblaze', 'BACKBLAZE_KEY')):
        setup = chosen.get(name)
        state = ('not set up' if not setup else 'key missing, set it up again or unlock Bitwarden' if not places.key(key) else
                 'connected' if setup.get('on') else f'ready. Say "connect {name.capitalize()}" to LYA to start')
        if setup and setup.get('last'):
            state += ', last copy ' + time.strftime('%d %b %Y %H:%M', time.localtime(setup['last']))
        print(f"  {number}. {name.capitalize() + ':':<10} {state}")
    print('  4. Bring my notes back from Backblaze (for example on a new laptop)')


def set_obsidian(ask):
    suggested = Path.home() / 'Documents' / 'LYA Knowledge'
    answer = ask(f'Folder for LYA\'s Obsidian notes [{suggested}]: ').strip().strip('"')
    folder = Path(answer) if answer else suggested
    if not folder.is_absolute():
        print('Type the whole path, such as C:\\Users\\you\\Documents\\LYA Knowledge.')
        return
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == 'win32':
        subprocess.run(['setx', 'LYA_OBSIDIAN_VAULT', str(folder)], check=True, capture_output=True)
    os.environ['LYA_OBSIDIAN_VAULT'] = str(folder)
    if not obsidian.available():
        print('LYA cannot use that folder. Choose an ordinary folder on this laptop.')
        return
    print(f'Ready. In Obsidian choose "Open folder as vault" and pick {folder}. Then close and open LYA.')


def set_notion(ask, secret, page_type=places.NotionPage):
    print('\n1. Open notion.so/profile/integrations and make a new internal connection called LYA.\n'
          '   Allow it to read, update and insert content.\n'
          '2. Make an empty Notion page called LYA. Open its ... menu, choose Connections, and add LYA.\n'
          '3. Use Share, then Copy link, on that page.')
    page = places.page_id(ask('Paste the page link: '))
    if not page:
        print('That is not a Notion page link. Nothing was changed.')
        return
    token = secret('Paste the connection secret (it stays hidden): ').strip()
    try:
        notion = page_type(token, page)
        block = notion.add('LYA connection test. You can delete this line.')
        notion.remove(block)
        notion.lines()
    except places.PlaceUnavailable as problem:
        print(f'{problem} Nothing was changed.')
        return
    if keep_key('NOTION_TOKEN', token):
        places.choose('notion', {'page': page, 'on': False})
        print('Notion works. Now open LYA, verify yourself, and say "connect Notion".')


def set_backblaze(ask, secret, bucket_type=offsite.Bucket):
    print('\n1. In Backblaze, make a Private bucket.\n'
          '2. Under Application Keys, add a new key. Limit it to that one bucket and choose Read and Write.\n'
          '   Do not use the master key.')
    key_id = ask('Paste the keyID: ').strip()
    key = secret('Paste the applicationKey (it stays hidden): ').strip()
    if not offsite.KEY_ID.fullmatch(key_id):
        print('That is not a Backblaze keyID. Nothing was changed.')
        return
    try:
        bucket = bucket_type().open(key_id, key)
        bucket.names()
    except (ValueError, OSError, TimeoutError) as problem:
        print(f'{problem} Nothing was changed.')
        return
    if keep_key('BACKBLAZE_KEY', key):
        places.choose('backblaze', {'key_id': key_id, 'bucket': bucket.bucket_name, 'on': False})
        print('Backblaze works. Now open LYA, verify yourself, and say "connect Backblaze".')


def bring_back(ask, secret, bucket_type=offsite.Bucket):
    setup = places.choices().get('backblaze') or {}
    key_id = setup.get('key_id') or ask('Paste the Backblaze keyID: ').strip()
    key = places.key('BACKBLAZE_KEY') if setup else ''
    key = key or secret('Paste the applicationKey (it stays hidden): ').strip()
    folder = Path(ask(f'Put them in which folder? [{Path.home() / "Documents"}]: ').strip().strip('"') or Path.home() / 'Documents')
    phrase = secret('Your LYA backup passphrase (it stays hidden): ')
    try:
        done = offsite.bring_back(bucket_type().open(key_id, key), phrase, folder)
    except (ValueError, OSError, TimeoutError) as problem:
        print(f'{problem} Nothing was changed.')
        return
    print(f"Done: {done['notes']} notes, {done['tasks']} tasks and {done['files']} Obsidian notes are in {done['folder']}.\n"
          'Open the .lya-notes file with "restore notes" in LYA. The LYA Knowledge folder opens in Obsidian.')


def main(argv=None, ask=input, secret=getpass.getpass):
    try:
        status()
        if safety.copies(store.get_data_dir() / 'lya.db.enc') and not (store.get_data_dir() / 'lya.db.enc').exists():
            print("LYA's memory file is missing. Run check-lya-storage.cmd first.")
            return 1
        step = {'1': lambda: set_obsidian(ask), '2': lambda: set_notion(ask, secret), '3': lambda: set_backblaze(ask, secret),
                '4': lambda: bring_back(ask, secret)}.get(ask('Type a number, or press Enter to finish: ').strip())
        if step:
            step()
    except (KeyboardInterrupt, EOFError):
        print('\nNothing more was changed.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

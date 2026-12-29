"""Where LYA may keep things outside the laptop: choices, keys and the Notion page.

Choices are encrypted in LYA's own database. Keys stay in Windows Credential
Manager or Bitwarden. A connected place is used only after the owner approves it.
"""
import json
from pathlib import Path
import re
import threading
from urllib import error, parse, request

from security import vault
from storage import store

NOTION, BACKBLAZE = 'Notion', 'Backblaze'
_notion_write_lock = threading.Lock()


def notion_write_lock(db_path):
    """Serialize a Notion read and append across LYA clients sharing a store."""
    db = Path(db_path) if db_path else store.get_data_dir() / 'lya.db.enc'
    return store.locked(db.with_name(db.name + '.notion'), mutex=_notion_write_lock)


def _table(db):
    db.execute('CREATE TABLE IF NOT EXISTS storage_choices (name TEXT PRIMARY KEY, value_enc TEXT NOT NULL)')


def choices(db_path=None):
    with store.store_connection(db_path, read_only=True) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='storage_choices'").fetchone():
            return {}
        return {name: json.loads(vault.decrypt_text(value)) for name, value in
                db.execute('SELECT name,value_enc FROM storage_choices').fetchall()}


def choose(name, value, db_path=None, check=lambda: None, *, expected=None):
    """Remember one choice. None removes it."""
    with store.store_connection(db_path) as db:
        check()
        _table(db)
        if expected is not None:
            # A background job must not overwrite a newer choice made during its upload.
            row = db.execute('SELECT value_enc FROM storage_choices WHERE name=?', (name,)).fetchone()
            if not row or json.loads(vault.decrypt_text(row[0])) != expected:
                return
        if value is None:
            db.execute('DELETE FROM storage_choices WHERE name=?', (name,))
        else:
            db.execute('INSERT OR REPLACE INTO storage_choices VALUES (?,?)', (name, vault.encrypt_text(json.dumps(value))))


def key(name):
    from security import bitwarden_secrets, provider_credentials
    return provider_credentials.read(name) or bitwarden_secrets.get_password(name)


class PlaceUnavailable(RuntimeError):
    pass


def page_id(link):
    """The page ID inside a Notion link, or ''."""
    path = parse.urlsplit(link.strip()).path if '://' in link else link.strip()
    found = re.search(r'([0-9a-f]{32})$', path.replace('-', '').rstrip('/').casefold())
    return found[1] if found else ''


class NotionPage:
    """Dated lines at the end of one page the owner shared with LYA's own integration."""
    API, VERSION = 'https://api.notion.com/v1/', '2026-12-01'
    PAGES = 10  # 1,000 lines is the most LYA reads.

    def __init__(self, token, page, send=None):
        if not re.fullmatch(r'[!-~]{8,4096}', token or '') or not re.fullmatch(r'[0-9a-f]{32}', page or ''):
            raise PlaceUnavailable('Notion is not set up on this laptop.')
        self.token, self.page, self.send = token, page, send or self._send

    def _send(self, method, path, body=None):
        from cloud.probe_models import NoRedirect
        headers = {'Authorization': 'Bearer ' + self.token, 'Notion-Version': self.VERSION, 'User-Agent': 'LYA/1.0'}
        if body is not None:
            headers['Content-Type'] = 'application/json'
        opener = request.build_opener(request.ProxyHandler({}), NoRedirect())
        with opener.open(request.Request(self.API + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode()), timeout=6) as response:
            raw = response.read(4_000_001)
        if len(raw) > 4_000_000:
            raise ValueError('Notion sent too much.')
        return json.loads(raw)

    def call(self, method, path, body=None):
        try:
            return self.send(method, path, body)
        except error.HTTPError as problem:
            reason = {401: 'Notion did not accept the key.', 403: 'The Notion key is not allowed to do that.',
                      404: 'Share the Notion page with your LYA connection first.', 429: 'Notion is busy.'}
            raise PlaceUnavailable(reason.get(problem.code, 'Notion refused the request.')) from None
        except Exception:
            raise PlaceUnavailable('Notion did not answer.') from None

    def add(self, line):
        """Add one line and return its Notion ID."""
        return self._append(line, 'bulleted_list_item')

    def add_todo(self, line):
        return self._append(line, 'to_do', checked=False)

    def _append(self, line, kind, **fields):
        fields['rich_text'] = [{'type': 'text', 'text': {'content': line}}]
        reply = self.call('PATCH', f'blocks/{self.page}/children', {'children': [
            {'object': 'block', 'type': kind, kind: fields}]})
        try:
            return str(reply['results'][0]['id'])
        except (KeyError, IndexError, TypeError):
            raise PlaceUnavailable('Notion did not confirm the note.') from None

    def confirmed_todo(self, block_id, line):
        if not re.fullmatch(r'[0-9a-f-]{32,36}', block_id):
            return False
        block = self.call('GET', 'blocks/' + block_id)
        try:
            return (block.get('id') == block_id and block.get('type') == 'to_do'
                    and block.get('parent', {}).get('page_id', '').replace('-', '') == self.page
                    and not block.get('archived') and not block.get('in_trash')
                    and block.get('to_do', {}).get('checked') is False
                    and self.block_text(block) == line)
        except (TypeError, AttributeError):
            return False

    def remove(self, block):
        if not re.fullmatch(r'[0-9a-f-]{32,36}', block or ''):
            raise PlaceUnavailable('That Notion note is unknown.')
        self.call('DELETE', 'blocks/' + block)

    @staticmethod
    def block_text(block):
        content = block.get(block.get('type'), {})
        return ' '.join(''.join(part.get('plain_text', '') for part in content.get('rich_text', [])).split())

    def blocks(self, check=lambda: None, *, complete=False):
        cursor = ''
        for _ in range(self.PAGES):
            check()
            reply = self.call('GET', f'blocks/{self.page}/children?page_size=100'
                              + ('&start_cursor=' + parse.quote(cursor, safe='') if cursor else ''))
            try:
                found = reply['results']
                if not isinstance(found, list) or any(not isinstance(block, dict) for block in found):
                    raise TypeError
                more = reply.get('has_more')
                cursor = reply.get('next_cursor') if more else ''
                if more and (not isinstance(cursor, str) or not cursor):
                    raise TypeError
            except (KeyError, TypeError, AttributeError):
                raise PlaceUnavailable('Notion sent an unexpected reply.') from None
            yield from found
            if not cursor:
                return
        if complete:
            raise PlaceUnavailable('The connected Notion page exceeds the read limit.')

    def lines(self, check=lambda: None):
        try:
            return [text for block in self.blocks(check) if (text := self.block_text(block))]
        except (TypeError, AttributeError):
            raise PlaceUnavailable('Notion sent an unexpected reply.') from None


def notion(chosen, send=None):
    """The approved Notion page, or None when it is not connected."""
    setup = chosen.get('notion')
    if not setup or not setup.get('on'):
        return None
    try:
        return NotionPage(key('NOTION_TOKEN'), setup['page'], send)
    except PlaceUnavailable:
        return None

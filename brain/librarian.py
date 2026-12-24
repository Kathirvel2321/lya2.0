"""File what the owner says in the right place, and check those places before answering.

Private facts go to the encrypted store on the laptop. Project news goes to
Obsidian. Ideas, plans and lists go to Notion once the owner connects it.
Passwords are never kept; Bitwarden is for those. Saved notes are quoted in the
owner's own words and are never sent to a chat model from here.
Callers check identity and permission first, as for every other private store.
"""
from dataclasses import dataclass, field
import datetime
import re

from brain import about_me, filing, notes, obsidian, retention, spoken_memory
from storage import places

FRESH = 600           # Seconds a Notion page stays in memory before it is read again.
RECENT = 5            # Seconds the owner's choices stay in memory. The phone and desktop share them.
SAID, LONG = 5, 600    # Notes quoted in one answer, and the most characters of each.
ONE_NOW = {'Status', 'Next step', 'Blocker', 'Deadline'}  # Only the newest one is still true.
EXACT = {'Next step', 'Blocker', 'Idea', 'List'}  # Another kind of note does not answer a question about these.
HOMES = {'Decision': ('Decisions', 'Decisions'), 'Fix': ('Known Fixes', 'Fixes'), 'Learned': ('Learned', 'Learned'),
         'Idea': ('Ideas', 'Ideas'), 'Plan': ('Ideas', 'Plans'), 'List': ('Ideas', 'Lists')}
ROW = re.compile(r'(?:- )?(\d{4}-\d{2}-\d{2}) \| ([^|]{1,40}) \| (.+)')
SINGLE = re.compile(r"home|work|name|(?:.+ )?(?:address|phone|number|phone number|job|salary|rent|goal|boss|manager|favou?rite .+)", re.I)

COMMAND = [(action, re.compile(spoken_memory.POLITE + pattern + r'$', re.I)) for action, pattern in (
    ('undo', r"(?:undo (?:that|it|the last one)|(?:don'?t|do not) (?:save|store|keep) (?:that|it|this)|take that back|that was not for saving)"),
    ('where', r"where (?:did|have) you (?:save|saved|store|stored|keep|kept|put) (?:that|it|this)"),
    ('today', r"what (?:did|have) you (?:save|saved|store|stored)(?: today| now| from this chat| automatically)?"),
    ('places', r"where do you (?:save|store|keep) (?:my |all |the |every)?(?:things|data|notes|everything|thing|information|memory|memories|stuff)"),
    ('off', r"(?:stop|turn off|disable) (?:saving automatically|automatic saving|auto ?saving|saving (?:things|everything)(?: automatically)?)"),
    ('on', r"(?:start|turn on|enable) (?:saving automatically|automatic saving|auto ?saving|saving (?:things|everything)(?: automatically)?)"),
    ('connect notion', r"(?:connect|start using|turn on) (?:to )?notion"), ('disconnect notion', r"(?:disconnect|stop using|turn off) notion"),
    ('connect backblaze', r"(?:connect|start using|turn on) (?:to )?back ?blaze"),
    ('disconnect backblaze', r"(?:disconnect|stop using|turn off) back ?blaze"),
)]


@dataclass
class Filed:
    text: str
    local: bool = False  # True when the message must not go on to a chat model.
    new: bool = True


@dataclass
class Found:
    text: str
    complete: bool       # False when a model should still answer a general question.
    missing: bool = False


@dataclass
class Note:
    text: str
    place: str
    title: str = ''
    kind: str = ''
    day: str = ''
    order: float = 0
    stems: frozenset = field(default_factory=frozenset)


def command(text):
    text = ' '.join(text.replace('’', "'").split()).rstrip(' .!?')
    return next((action for action, pattern in COMMAND if pattern.match(text)), '')


class Librarian:
    """One owner's filing for one Brain. Everything held here is forgotten on lock or sign-out."""

    def __init__(self, brain):
        self.brain = brain
        self.clear()

    def clear(self):
        self.saved = []       # (sentence, place, way to undo) from this conversation, oldest first.
        self.project = ''
        self.files = {}       # Unchanged Obsidian notes, so a question does not read them again.
        self.page = None      # (time read, lines) of the Notion page.
        self.chosen = None    # (time read, choices).

    @property
    def db(self):
        return self.brain.db_path

    def choices(self):
        now = self.brain.clock()
        if not self.chosen or not 0 <= now - self.chosen[0] < RECENT:
            self.chosen = now, places.choices(self.db)
        return self.chosen[1]

    def choose(self, name, value, check=lambda: None):
        places.choose(name, value, self.db, check)
        self.chosen = None

    def on(self):
        return self.choices().get('automatic') != 'off'

    def today(self):
        return datetime.date.fromtimestamp(self.brain.clock())

    def notion(self):
        return places.notion(self.choices())

    # Saving

    def projects(self, check=lambda: None):
        if not obsidian.available():
            return ()
        return tuple(source.split('/')[-1][:-3] for source, _, _ in
                     obsidian.read_notes(obsidian._vault_root(), check, self.files) if source.startswith('Projects/'))

    def current_project(self, known):
        active = self.brain.active_project.replace('-', ' ')
        return next((name for name in known if name.casefold() == active.casefold()), active) or self.project

    def file(self, text, person, check=lambda: None):
        """Sort one message and save what is worth keeping. Return None for ordinary talk."""
        today = self.today()
        if not filing.sort(text, today, (), 'any'):
            return None  # Most messages stop here, before any file is opened.
        known = self.projects(check)
        items = filing.sort(text, today, known, self.current_project(known))
        if not items:
            return None
        if items[0].kind == 'Secret':
            return Filed('That looks like a password or key, so I did not keep it and did not send it to chat. '
                         'To store it in Bitwarden, say "save a secret".', True)
        first, said = not self.saved, []
        for item in items:
            check()
            if item.kind == filing.PASSED:
                continue
            if item.project and item.kind != 'Personal':
                self.project = item.project
            reply = self.keep(item, person, check)
            if reply and reply not in said:
                said.append(reply)
        alone = len(items) == len(filing.sentences(text))
        local = alone and all(item.private for item in items)
        if all(item.kind == filing.PASSED for item in items):
            return Filed('That sounds private, so I did not send it to chat. I did not save it either. To keep it, say "remember that" and then the sentence.', local, new=False)
        if not said:
            return Filed('I already have that.', local, new=False)
        if first and self.saved:
            said.append('Say "undo that" if you do not want it.')
        return Filed(' '.join(said), local)

    def keep(self, item, person, check):
        value = filing.exact_dates(item.text, self.today())
        if item.place == filing.LAPTOP:
            return self.keep_here(item, value, person, check)
        line = f'{self.today().isoformat()} | {item.kind} | {value}'
        problem = ''
        if item.place == filing.NOTION and (page := self.notion()):
            try:
                if any(ROW.fullmatch(row) and row.casefold().partition('|')[2] == line.casefold().partition('|')[2]
                       for row in self.notion_lines(page, check)):
                    return ''
                check()
                block = page.add(line)
                self.page[1].append(line)
                self.remember(value, 'Notion', lambda check: self.take_from_notion(page, block))
                return f'Saved in Notion, as {"an" if item.kind == "Idea" else "a"} {item.kind.casefold()}.'
            except places.PlaceUnavailable as error:
                problem = f'{error} '
        if obsidian.available():
            folder, title = ('Projects', item.project) if item.project else HOMES[item.kind]
            try:
                return problem + self.keep_in_obsidian(folder, title, item.kind, value, check)
            except (OSError, ValueError):
                problem += 'I could not write in Obsidian. '
        return problem + self.keep_here(item, value, person, check)

    def take_from_notion(self, page, block):
        page.remove(block)
        self.page = None  # Read the page again before the next answer.

    def keep_in_obsidian(self, folder, title, kind, value, check):
        source, line, created = obsidian.add_line(folder, title, kind, value, self.today().isoformat(), check)
        if not line:
            return ''
        name = source.split('/')[-1][:-3]
        self.remember(value, f'Obsidian, under {name}', lambda check: obsidian.remove_line(source, line, created, check))
        return f'Saved in Obsidian, under {name}.'

    def mirror(self, project, kind, value, check=lambda: None):
        """Also keep a project note in Obsidian. The encrypted note stays the main one."""
        if not obsidian.available():
            return ''
        known = self.projects(check)
        name = project.replace('-', ' ')
        title = next((title for title in known if title.casefold().replace('-', ' ') == name.casefold()), name)
        value = ' '.join(value.replace('|', '/').split())[:filing.MAX_CHARS]
        self.project = title
        if filing.private_reason(value, kind):
            return ''
        try:
            return self.keep_in_obsidian('Projects', title, kind, value, check)
        except (OSError, ValueError):
            return 'I could not write in Obsidian.'

    def label(self, text):
        if re.match(r"i (?:now |currently )?(?:live|stay)\b", text, re.I):
            return 'home'
        if re.match(r"i (?:now |currently )?work (?:at|for|as|in)\b", text, re.I):
            return 'work'
        return spoken_memory.label_for(text)

    def keep_here(self, item, value, person, check):
        now, today = self.brain.clock(), self.today()
        chosen = retention.decide(item.text, now)
        if item.kind != 'Personal':
            chosen = retention.Decision('permanent', None, '')
        label = self.label(item.text)
        rows = notes.everyday(person, db_path=self.db, now=now)

        def same(text):
            return re.sub(r' \([^)]*\)', '', text).casefold().rstrip(' .!')
        old = next((row for row in rows if row['key'].casefold() == label.casefold()), None)
        if any(same(row['value']) == same(value) and row['value'].casefold() == value.casefold() for row in rows):
            return ''
        until = chosen.until or (now + notes.LIFETIMES[chosen.retention] if chosen.retention in ('short', 'long') else None)
        dated = old and retention.dates(retention.clean(old['value']), today)[0] and retention.dates(retention.clean(value), today)[0]
        if old and (dated or SINGLE.fullmatch(label)):
            notes.save(person, label, value, db_path=self.db, now=now, correct=True, check=check)
            notes.set_expiry(person, old['id'], until, db_path=self.db, now=now, check=check)

            def back(check):
                notes.save(person, label, old['value'], db_path=self.db, now=self.brain.clock(), correct=True, check=check)
                notes.set_expiry(person, old['id'], old['expires_at'], db_path=self.db, now=self.brain.clock(), check=check)
            self.remember(value, 'your locked notes', back)
            return f"Updated in your locked notes. Before, it was: {old['value'].rstrip(' .!')}."
        if old:
            label = ' '.join(value.split()[:12])[:150]
            taken = {row['key'].casefold() for row in rows}
            label = next(name for name in (label, *(f'{label} ({number})' for number in range(2, 99))) if name.casefold() not in taken)
        note = notes.save(person, label, value, 'until' if until else 'permanent', until=until, db_path=self.db, now=now, check=check)

        def remove(check):
            from storage import store
            check()
            with store.store_connection(self.db, erase=True) as db:
                db.execute("DELETE FROM memories WHERE id=? AND person_id=? AND project_id=''", (note['id'], person))
        self.remember(value, 'your locked notes', remove)
        kept = f' until {retention.day_of(until, now)}' if until else ''
        return (f'Kept only on the laptop, in your locked notes{kept}: {value}.' if item.private
                else f'Saved in your locked notes{kept}.')

    def remember(self, text, place, back):
        """Keep the way back for "undo that", and tell the action diary where the note went."""
        self.saved.append((text, place, back))
        self.brain.core.filed(place)

    # Looking up

    def notion_lines(self, page, check):
        now = self.brain.clock()
        if not self.page or not 0 <= now - self.page[0] < FRESH:
            self.page = now, page.lines(check)
        return self.page[1]

    @staticmethod
    def note(line, place, title, order):
        row = ROW.fullmatch(line)
        if row:
            day, kind, text = row.groups()
        else:
            day, kind, text = '', 'Next step' if line.casefold().removeprefix('- ').startswith('next step:') else '', line
        return Note(text.strip(), place, title, kind.strip().capitalize(), day, order,
                    frozenset(filing.words_of(f'{title} {text}')))

    def read(self, person, check, with_notion):
        """Every note that may answer, oldest first, and the names of the places that were read."""
        found, looked = [], ['your locked notes']
        for row in sorted(notes.everyday(person, db_path=self.db, now=self.brain.clock(), projects=True), key=lambda row: row['id']):
            label, _, digest = row['key'].partition(' · ')
            title = row['project'].replace('-', ' ')
            text = row['value'] if digest and title else about_me.text_of(row['key'], row['value'])
            kind = label if digest and title else filing.cue(text)
            found.append(Note(text, 'locked notes', title, kind, '', row['id'], frozenset(filing.words_of(f"{title} {row['key']} {text}"))))
        if obsidian.available():
            looked.append('Obsidian')
            order = 0
            for source, lines, _ in obsidian.read_notes(obsidian._vault_root(), check, self.files):
                title = source.split('/')[-1][:-3]
                for line in lines:
                    if not line.startswith('#') and not line.casefold().startswith('aliases:'):
                        order += 1
                        found.append(self.note(line, 'Obsidian', title, order))
        if with_notion and (page := self.notion()):
            try:
                found += [self.note(line, 'Notion', '', order) for order, line in enumerate(self.notion_lines(page, check))]
                looked.append('Notion')
            except places.PlaceUnavailable as error:
                looked.append(f'but not Notion, because it is not available ({error})')
        return found, looked

    def choose_notes(self, asked, found):
        """The notes that really match, best first. A partial match counts only for a recall question."""
        scored = []
        for note in found:
            stems = note.stems | {'number'} if re.search(r'\d', note.text) else note.stems  # "My locker is 27" answers "my locker number".
            part = len(asked.words & stems) / len(asked.words) if asked.words else 1
            named = bool(asked.kind) and note.kind == asked.kind
            if not asked.words and not named or part < (0.6 if asked.recall else 1):
                continue
            scored.append((named, part, note.day, note.order, note))
        if any(row[0] for row in scored):
            scored = [row for row in scored if row[0]]
        elif asked.kind in EXACT:
            return []
        best = max((row[1] for row in scored), default=0)
        ranked = [row[4] for row in sorted((row for row in scored if row[1] == best), key=lambda row: (row[2], row[3]), reverse=True)]
        seen, picked = set(), []
        for note in ranked:
            text = ' '.join(filing.words_of(note.text))
            once = (note.title.casefold(), note.kind) if note.kind in ONE_NOW and note.title else text
            if text not in seen and once not in seen:
                seen |= {text, once}
                picked.append(note)
        return picked

    def answer(self, text, person, check=lambda: None, private=False):
        """Look for the answer in the owner's own notes, or return None."""
        asked = filing.question(text) and filing.question(text, (*self.projects(check), self.brain.active_project.replace('-', ' ')))
        if asked is None or not asked.words and not asked.kind or not asked.own and len(asked.words) < 2:
            return None
        found, looked = self.read(person, check, False)
        picked = self.choose_notes(asked, found)
        if not private and (asked.own and not picked or asked.own and asked.kind in ('Idea', 'Plan', 'List')) and self.notion():
            found, looked = self.read(person, check, True)
            picked = self.choose_notes(asked, found)
        if not re.search(r"\b(?:my|our)\b", text, re.I):  # "What am I studying?" is not about "my sister studies law".
            picked = [note for note in picked if not re.match(r'(?:my|our)\b', note.text, re.I)] or picked
        if picked:
            return Found(self.say(picked), asked.own)
        if asked.recall:
            return Found("I don't have that saved. I looked in " + (', '.join(looked[:-1]) + ' and ' if len(looked) > 1 else '')
                         + looked[-1] + ', and I will not guess.', True, True)
        return None

    def say(self, picked):
        def source(note):
            day = note.day and datetime.date.fromisoformat(note.day)
            return ', '.join(part for part in (note.place, note.title, day and retention.say(day, self.today())) if part)
        def quote(note):
            text = note.text.rstrip(' .!')
            return text if len(text) <= LONG else text[:LONG].rsplit(' ', 1)[0] + ' ...'
        lines = [f'{quote(note)} ({source(note)})' for note in picked[:SAID]]
        more = f'\nI have {len(picked) - SAID} more like this.' if len(picked) > SAID else ''
        return f'Your notes say: {lines[0]}.' if len(picked) == 1 else 'Your notes say:\n' + '\n'.join('• ' + line for line in lines) + more

    # Commands

    def places(self):
        setup = self.choices()
        copy = setup.get('backblaze', {})
        return ('Private facts about you: in the locked file on the laptop. '
                + ('Project news, decisions, fixes and lessons: in Obsidian. ' if obsidian.available() else
                   'Obsidian is not set up, so project news is in the locked file too. ')
                + ('Ideas, plans and lists: in Notion. ' if self.notion() else
                   'Notion is not connected, so ideas, plans and lists go ' + ('to Obsidian. ' if obsidian.available() else 'to the locked file. '))
                + 'Passwords: only in Bitwarden. '
                + ('Encrypted copies: in Backblaze.' if copy.get('on') else 'Backblaze is not connected, so there is no copy there.')
                + ('' if self.on() else ' Automatic saving is off.'))

    def run(self, action, person, check=lambda: None):
        """Carry out a command for an authorized owner."""
        if action == 'places':
            return self.places()
        if action in ('on', 'off'):
            self.choose('automatic', None if action == 'on' else 'off', check)
            return ('I will save useful things by myself again.' if action == 'on' else
                    'I stopped saving by myself. "Remember that" still works.')
        if action in ('where', 'today', 'undo') and not self.saved:
            return 'I have not saved anything by myself in this conversation.'
        if action == 'where':
            return f'"{self.saved[-1][0]}" is in {self.saved[-1][1]}.'
        if action == 'today':
            return 'In this conversation I saved:\n' + '\n'.join(f'• {text} ({place})' for text, place, _ in self.saved[-10:])
        if action == 'undo':
            text, place, back = self.saved[-1]
            try:
                done = back(check)
            except (places.PlaceUnavailable, OSError, ValueError):
                done = False
            if done is False:
                return f'I could not undo that. It is still in {place}: {text}.'
            self.saved.pop()
            return f'Undone. I changed {place} back: {text}.' if place == 'your locked notes' else f'Undone. I removed it from {place}: {text}.'
        raise ValueError('Unknown request.')

"""Read bounded project notes in place from the existing vault and Notion page."""
import os
from pathlib import PurePosixPath
import re

from brain import filing, librarian, obsidian, project_memory
from storage import places


TAG = re.compile(rf'^\[project ({project_memory.NAME})\]\s*(.*)$', re.I)
HEADING = re.compile(rf'^(?:project\s*:\s*|project\s+)({project_memory.NAME})$', re.I)
PREFIX = re.compile(rf'^(?:for|on) (?:project )?({project_memory.NAME}),\s*(.+)$', re.I)
CHECKBOX = re.compile(r'^[-*+]\s+\[([ xX])\]\s*(.*)$')
LABEL = re.compile(r'^(decision|next step|known fix|fix|plan|status|blocker)\s*:\s*(.+)$', re.I)
MARKDOWN_HEADING = re.compile(r'^(#{1,6})\s+(.+?)\s*#*$')
SECTIONS = {'next step': 'Next step', 'next steps': 'Next step', 'decisions': 'Decision',
            'known fixes': 'Fix', 'fixes': 'Fix', 'plans': 'Plan', 'blockers': 'Blocker'}


def slug(name):
    return name.casefold().replace(' ', '-')


def scoped_text(text, project, in_section, section=''):
    """Recognize dated filing rows, explicit project tags and scoped plain text."""
    if row := librarian.ROW.fullmatch(text):
        kind, text = row[2].strip().capitalize(), row[3]
    else:
        kind = ''
    if named := TAG.fullmatch(text) or PREFIX.fullmatch(text):
        if slug(named[1]) != project:
            return None
        text = named[2]
    elif not in_section:
        if slug(filing.project_in(text)) != project:
            return None
    if label := LABEL.fullmatch(text):
        kind, text = label[1].capitalize(), label[2]
    elif not kind and (turn := project_memory.classify(text, project)) and turn.action == 'capture':
        kind, text = turn.label, turn.value
    if not text or filing.SECRET.search(text):
        return None
    return kind or section or 'Note', text


def vault_notes(project, check):
    if not os.environ.get('LYA_OBSIDIAN_VAULT', '').strip():
        return []
    found = []
    for source, lines, _ in sorted(obsidian.read_notes(obsidian._vault_root(), check)):
        path = PurePosixPath(source)
        heading = next((line.lstrip('# ').strip() for line in lines if line.startswith('# ')), '')
        in_project = path.parts[0] == 'Projects' and project in (
            slug(path.stem), slug(path.parts[1]) if len(path.parts) > 2 else '',
            slug(heading),
        )
        section, section_rank, fence = '', 0, ''
        for line in lines:
            if line.startswith(('```', '~~~')):
                fence = '' if fence == line[0] else fence or line[0]
                continue
            if fence or line.casefold().startswith('aliases:'):
                continue
            if heading := MARKDOWN_HEADING.fullmatch(line):
                rank, title = len(heading[1]), heading[2].strip().casefold()
                if title in SECTIONS or not section_rank or rank <= section_rank:
                    section, section_rank = SECTIONS.get(title, ''), rank
                continue
            if box := CHECKBOX.fullmatch(line):
                if box[1].casefold() == 'x':
                    continue
                line = box[2]
            else:
                line = re.sub(r'^[-*+]\s+', '', line)
            if note := scoped_text(line, project, in_project, section):
                found.append(note)
    return found


def notion_notes(page, project, check):
    found = []
    level, in_project = 0, False
    section, section_rank = '', 0
    for block in page.blocks(check, complete=True):
        kind = block.get('type')
        if block.get('archived') or block.get('in_trash') or not isinstance(kind, str):
            continue
        try:
            text = page.block_text(block)
            checked = kind == 'to_do' and block[kind].get('checked') is True
        except (KeyError, TypeError, AttributeError):
            raise places.PlaceUnavailable('Notion sent an unexpected block.') from None
        if kind in ('heading_1', 'heading_2', 'heading_3'):
            rank = int(kind[-1])
            named = HEADING.fullmatch(text)
            if named or slug(text) == project or not level or rank <= level:
                level, in_project = rank, slug(named[1] if named else text) == project
                section, section_rank = '', 0
            elif in_project and (text.casefold() in SECTIONS or not section_rank or rank <= section_rank):
                section, section_rank = SECTIONS.get(text.casefold(), ''), rank
            continue
        if note := scoped_text(text, project, in_project, section):
            if not checked:
                found.append(note)
            elif note[0] == 'Next step':
                found.append(('Completed next step', note[1]))
    return found


def active_step(source_notes):
    return next((value for kind, value in reversed(source_notes) if kind == 'Next step'), '')


def completed_steps(source_notes):
    return {value.casefold() for kind, value in source_notes if kind == 'Completed next step'}

"""Local project-note recall and opt-in phone observations in a Markdown vault."""
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import stat


FOLDERS = ('Projects', 'Decisions', 'Known Fixes')
MAX_ENTRIES = 512
MAX_NOTE_BYTES = 64 * 1024
WORD = re.compile(r'[^\W_]+')
COMMON = frozenset('what where when why how did does were the and for have about with from last time leave off'.split())


@dataclass(frozen=True)
class Match:
    source: str
    excerpts: tuple[str, ...]
    next_step: str
    score: int
    modified: float


def _words(value: str) -> Iterator[str]:
    return (word for word in WORD.findall(value.casefold()) if len(word) > 1 and word not in COMMON)


def _mode(path: Path) -> int:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return 0
    return info.st_mode


def _markdown_files(root: Path, check: Callable[[], None]) -> Iterator[Path]:
    pending = [root / name for name in reversed(FOLDERS)]
    seen = 0
    while pending:
        check()
        folder = pending.pop()
        try:
            if not stat.S_ISDIR(_mode(folder)):
                continue
        except FileNotFoundError:
            continue
        with os.scandir(folder) as entries:
            for entry in entries:
                check()
                seen += 1
                if seen > MAX_ENTRIES:
                    raise ValueError('The LYA Obsidian folders exceed 512 entries. Narrow the vault before retrying.')
                path = Path(entry.path)
                if path.name.startswith('.'):
                    continue
                mode = _mode(path)
                if stat.S_ISDIR(mode):
                    pending.append(path)
                elif stat.S_ISREG(mode) and path.suffix.lower() == '.md':
                    yield path


def _vault_root() -> Path:
    configured = os.environ.get('LYA_OBSIDIAN_VAULT', '').strip()
    if not configured:
        raise ValueError('Set LYA_OBSIDIAN_VAULT to the local LYA knowledge vault and start LYA again.')
    root = Path(configured)
    if not root.is_absolute() or root.drive.startswith('\\\\'):
        raise ValueError('LYA_OBSIDIAN_VAULT needs an absolute local folder path.')
    if not stat.S_ISDIR(_mode(root)):
        raise ValueError('Use a local knowledge vault folder with its own real directory.')
    return root.resolve(strict=True)


def record_phone_observation(shown: bool, now: float, check: Callable[[], None]) -> None:
    root = _vault_root()
    folder = root / 'Known Fixes'
    check()
    folder.mkdir(exist_ok=True)
    if not stat.S_ISDIR(_mode(folder)) or folder.resolve(strict=True) != folder:
        raise ValueError('The Known Fixes folder must be a real folder inside the LYA vault.')
    stamp = datetime.fromtimestamp(now, timezone.utc)
    result = 'shown' if shown else 'missing'
    path = folder / f'Phone approval {stamp.date()} {result}.md'
    observation = ('The verified owner reported seeing the approval notification.' if shown
                   else 'The verified owner reported that the phone approval notification did not appear.')
    check()
    try:
        with path.open('x', encoding='utf-8') as note:
            note.write(f'# Phone approval\n\nRecorded at {stamp.isoformat()}\n\n{observation}\n')
    except FileExistsError:
        # Keep at most one note for the same reported outcome each day.
        if not stat.S_ISREG(_mode(path)):
            raise ValueError('LYA could not save to its phone approval note.') from None


def read_notes(root: Path, check: Callable[[], None]) -> Iterator[tuple[str, list[str], float]]:
    """Share the same bounded vault traversal across both local readers."""
    for path in _markdown_files(root, check):
        relative = path.relative_to(root).as_posix()
        try:
            if path.resolve(strict=True) != path or not stat.S_ISREG(_mode(path)):
                continue
            with path.open('rb') as stream:
                modified = os.fstat(stream.fileno()).st_mtime
                raw = stream.read(MAX_NOTE_BYTES + 1)
            if len(raw) > MAX_NOTE_BYTES:
                continue
            lines = [line.strip() for line in raw.decode('utf-8-sig').splitlines() if line.strip()]
        except (FileNotFoundError, UnicodeDecodeError):
            continue
        yield relative, lines, modified


def recall(query: str, check: Callable[[], None]) -> list[Match]:
    root = _vault_root()
    terms = set(_words(query[:500]))
    if not terms:
        raise ValueError('Include a project or problem to look up in Obsidian.')

    matches = []
    for relative, lines, modified in read_notes(root, check):
        title_score = len(terms.intersection(_words(relative)))
        hits = {word for line in lines for word in _words(line) if word in terms}
        if not title_score and not hits:
            continue
        next_step = next((line.split(':', 1)[1].strip()[:400] for line in lines
                          if line.removeprefix('- ').casefold().startswith('next step:') and ':' in line), '')
        ranked = sorted(lines, key=lambda line: -len(terms.intersection(_words(line))))
        excerpts = tuple(line[:400] for line in ranked[:2])
        matches.append(Match(relative, excerpts, next_step, 3 * title_score + len(hits), modified))
    return sorted(matches, key=lambda item: (-item.score, -item.modified, item.source.casefold()))[:3]

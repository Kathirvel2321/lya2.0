"""LYA's skills. Each one does a single job, with its own words and one permission.

To add a skill: write one module with find() and run(), describe it in a Skill,
and list it here. test_skill_reminders.py checks every listed skill. A skill
reads fixed phrases, so a model can never start one.
"""
from dataclasses import dataclass
import re
from typing import Callable

from brain.spoken_memory import POLITE


@dataclass(frozen=True)
class Skill:
    name: str
    about: str
    examples: tuple[str, ...]
    action: str      # The only permission it may use, as named in security/policy.py.
    find: Callable   # (text, now, state) -> request, or None when the words are not for this skill.
    run: Callable    # (request, person_id, *, db_path, now, state, check) -> reply


def skills():
    from skills import reminders
    return (reminders.SKILL,)


ASKED = re.compile(POLITE + r"(?:(?:what|which) (?:are your )?skills(?: do you have| have you got| are there)?|"
                   r"(?:show|list|tell me)(?: me)? (?:your|all|the)(?: your)? skills|(?:your )?skills|"
                   r"(?:(?:can|do) you|are you able to|do you know how to) (?:set|make|create|give me|do|have)(?: up)? (?:a )?"
                   r"(?P<name>[a-z]+)(?: skills?)?)$", re.I)


def describe(text):
    """Answer "what skills do you have?" without opening anything private."""
    match = ASKED.match(' '.join(text.split()).rstrip(' .!?'))
    known = [skill for skill in skills() if match and match['name'] in (None, skill.name)]
    return '\n'.join(f"{skill.name.capitalize()}: {skill.about} Say "
                     + ' or '.join(f'"{example}"' for example in skill.examples[:2]) + '.' for skill in known) or None


def find(text, now, state):
    """Return (skill, request) for the skill these words are for, or None."""
    text = ' '.join(text.replace('’', "'").split())
    for skill in skills():
        request = skill.find(text, now, state)
        if request is not None:
            return skill, request
    return None

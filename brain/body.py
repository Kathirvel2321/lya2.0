"""LYA's sense of its own body: which parts exist and how this message arrived.

The language model only ever receives text, so without this it truthfully but
wrongly tells the owner that it cannot hear. Callers describe the parts that are
really connected on their surface. Nothing here opens a sensor or grants access.
"""
from dataclasses import dataclass
import re

NAME = r'(?:(?:hey|hi|hello|ok|okay)[, ]+)?(?:(?:lya|laya|leya|liya|lia|leah|buddy)[, ]+)?'


@dataclass(frozen=True)
class Body:
    place: str = 'laptop'  # Where the owner is meeting LYA: 'laptop' or 'phone'.
    heard: bool = False    # This message came through the microphone.
    speaks: bool = False   # This reply will be spoken aloud.
    ears: bool = False     # Speech recognition is connected here.
    voice: bool = False    # Speech output is connected here.
    eyes: bool = False     # A camera path is connected here.
    hands: str = ''        # What LYA can operate from here, in plain words.
    memory: bool = False   # The encrypted saved notes are reachable from here.


def parts(body):
    """One plain sentence for every part, connected or not."""
    return [
        'My mind is an AI language model, joined to the parts below.',
        'My ears are the ' + body.place + ' microphone and speech recognition.' if body.ears else
        'My ears are not connected in this chat.',
        'My voice is the speech you hear from the ' + body.place + '.' if body.voice else
        'My voice is off in this chat.',
        'My eyes are the laptop camera. They stay closed until you ask me to look.' if body.eyes else
        'My eyes are not connected in this chat.',
        'My hands are ' + body.hands + '.' if body.hands else
        'My hands are not connected in this chat.',
        'My memory is the encrypted notes on your laptop. I open them after I verify it is you.' if body.memory else
        'My long-term memory is not connected in this chat.',
    ]


def prompt(body):
    """Tell the model what it is part of, and how the current message reached it."""
    if body.heard:
        arrival = ('The current message was SPOKEN to you. Your ears heard it and wrote it down as the text you see. '
                   'You did hear the person. A word may be misheard, so use the likely meaning and ask only if it is unclear.')
    else:
        arrival = 'The current message was TYPED to you.'
    arrival += (' Be warm, calm and direct. Follow the speaker’s language, including English, Tamil or mixed '
                'Tamil and English. Use the latest correction in this conversation. When a detail is ambiguous, '
                'ask one short question. Acknowledge mistakes plainly and avoid flattery.')
    if body.speaks:
        arrival += ' Use one or two short sentences for ordinary replies.'
        arrival += (' Your reply will be spoken aloud in your own voice. Use natural spoken sentences without '
                    'headings, tables or links, unless the person asks for code or written detail. '
                    'Use Tamil script for Tamil words and Latin script for English words, even when the speaker mixes them.')
    return ('\nYOUR BODY: You are LYA, one assistant made of connected parts. You are the thinking part; the parts '
            'below are yours too, written here in your own words.\n- ' + '\n- '.join(parts(body)) + '\n' + arrival +
            '\nNever say that you are only a text model, that you cannot hear or speak when that part is connected, or '
            'that the person should type instead. Saved notes and device actions run outside this reply, so never claim '
            'you just saved, recalled or did something. Do not claim a part that is not connected, and never claim that you '
            'are seeing something now. Do not bring up your parts unless it helps the answer. If someone asks what '
            'you are, be honest that you are an AI.\n')


def reflex(text, body):
    """Answer questions about LYA's own parts from facts, without asking the model."""
    low = ' '.join(re.sub(r"[^\w' ]+", ' ', text.replace('’', "'").casefold()).split())
    low = re.sub('^' + NAME.replace('[, ]+', ' +'), '', low)
    low = re.sub(r'(?: (?:lya|laya|leya|liya|buddy|now|right now|please|clearly|properly))+$', '', low)
    if re.fullmatch(r"(?:(?:can|could|do|did|are) you )?(?:able to )?(?:hear|here|hearing|listen to|listening to) (?:me|my voice|what i(?:'m| am)? say(?:ing)?)"
                    r"|are you listening|(?:do|does) your (?:ears|mic|microphone) work", low):
        if body.heard:
            return 'Yes, I can hear you.'
        if body.ears:
            return 'You typed that one, so I read it. My ears are connected here. Speak and I will hear you.'
        return 'Not in this chat. My ears are not connected here, so I am reading what you type.'
    if re.fullmatch(r'(?:can|do) you (?:speak|talk)(?: to me)?|(?:do you have a|is your) voice(?: working| on)?', low):
        return ('Yes. This is my voice.' if body.speaks else
                'Yes, I have a voice, and this reply is quiet.' if body.voice else
                'My voice is not connected in this chat.')
    if re.fullmatch(r"are you (?:there|awake|with me)|you there", low):
        return "Yes, I'm here." + (' I heard you.' if body.heard else '')
    if re.fullmatch(r"(?:what are|tell me about|describe|do you know) your (?:own )?(?:body|body parts|parts|senses)"
                    r"|do you have (?:a )?(?:body|ears|senses|body parts)", low):
        return ' '.join(parts(body))
    return None

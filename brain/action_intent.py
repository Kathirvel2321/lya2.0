"""Recognize complete local requests and return only known action targets."""
import re


_REQUEST = re.compile(
    r'(?:(?:hey )?(?:lya|laya|buddy)[ ,]+)?'
    r'(?:please[ ,]+)?'
    r'(?:(?:can|could|would|will) you |i (?:want|need) you to )?'
    r'(?:please[ ,]+)?'
    r'(?P<body>[a-z]+(?: [a-z]+)*?)'
    r'(?: for me)?(?:,? please)?'
)
_OPEN = re.compile(r'(?:open|launch|start|bring up|pull up|show me) (?:the |my )?(?P<target>.+)')
_APPS = ('calculator', 'youtube')
_CHAT = r'(?:the |my )?(?:chat(?: box| window| panel)?|conversation(?: window)?)'


def request_body(text: str) -> str:
    """Remove conversational framing without dropping punctuation inside a target."""
    if len(text) > 160:
        return ''
    match = _REQUEST.fullmatch(' '.join(text.casefold().split()).rstrip('.!?'))
    return match['body'] if match else ''


def _one_typo(word: str, target: str) -> bool:
    # One edit starts at the first mismatch. An adjacent swap counts as one typo.
    index = next((i for i, (left, right) in enumerate(zip(word, target)) if left != right),
                 min(len(word), len(target)))
    word_tail, target_tail = word[index:], target[index:]
    if len(word) < len(target):
        return word_tail == target_tail[1:]
    if len(word) > len(target):
        return word_tail[1:] == target_tail
    return (word_tail[1:] == target_tail[1:]
            or word_tail == target_tail[:2][::-1] + target_tail[2:])


def app_target(text: str) -> str | None:
    match = _OPEN.fullmatch(request_body(text))
    if not match:
        return None
    target = match['target']
    if target in _APPS:
        return target
    # Only the long, local app name is typo tolerant. URLs and paths never enter this matcher.
    if re.fullmatch(r'[a-z]{9,11}', target) and _one_typo(target, 'calculator'):
        return 'calculator'
    return None


def needs_open_target(text: str) -> bool:
    return request_body(text) in ('open', 'open it', 'open this', 'open that',
                                   'launch it', 'bring it up', 'pull it up')


def chat_control(text: str) -> str | None:
    """Resolve a chat request to one of the desktop's existing control commands."""
    body = request_body(text)
    match = _OPEN.fullmatch(body)
    if match and re.fullmatch(_CHAT, match['target']):
        return 'open chat'
    if body in ('chat', 'chat box'):
        return 'open chat'
    if re.fullmatch(rf'(?:close|hide|dismiss) {_CHAT}', body):
        return 'close chat'
    if (body in ('full screen', 'fullscreen', 'make it full screen')
            or re.fullmatch(rf'(?:maximize {_CHAT}|(?:make|show) {_CHAT} (?:in )?full ?screen)', body)):
        return 'full screen'
    if (body in ('exit full screen', 'small chat')
            or re.fullmatch(rf'(?:restore {_CHAT}|take {_CHAT} out of full ?screen)', body)):
        return 'restore chat'
    return None

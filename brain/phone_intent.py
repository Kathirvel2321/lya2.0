"""Interpret common phone requests without routing their text to a provider."""
from difflib import SequenceMatcher
import re
from brain.action_intent import request_body


SPELLINGS = ('phone', 'iphone', 'approval', 'notification', 'again', 'send',
             'connect', 'working', 'showed', 'received', 'failed')
NEGATIONS = {'no', 'not', 'never', 'dont', 'didnt', 'cant', 'cannot', 'without'}
PHONE = {'phone', 'iphone', 'approval', 'notification', 'alert', 'push'}
REQUEST = re.compile(r'^(?:(?:hey )?(?:lya|laya|buddy) )?(?:(?:can|could|would) you |i (?:want|need) you to )?(?:please )?')
RETRY_WORDS = frozenset('send resend retry restart start again the that my me phone iphone approval notification alert push to on for please it owner'.split())
REPORT_VERB = r'(?:receive|received|see|saw|get|got|show|showed|appear|appeared|arrive|arrived)'
REPORT_NOT = re.compile(rf'\b(?:didnt |never |did not ){REPORT_VERB}\b|\bno (?:phone )?(?:approval )?(?:notification|alert)\b')


def phone_intent(text: str, *, followup: bool = False) -> str | None:
    if len(text) > 240:
        return None
    if re.fullmatch(r'(?:verify|authenticate) (?:me|my sign in) (?:on|with|using) (?:my |the )?(?:phone|iphone)',
                    request_body(text)):
        return 'retry'
    words = re.findall(r'[^\W_]+', text.casefold().replace("’", "'").replace("'", ''))
    normalized = []
    for word in words:
        if word in NEGATIONS or word in PHONE or word in RETRY_WORDS or len(word) < 4:
            normalized.append(word)
            continue
        similar = [candidate for candidate in SPELLINGS if candidate[0] == word[0]
                   and SequenceMatcher(None, word, candidate, autojunk=False).ratio() >= 0.86]
        normalized.append(similar[0] if len(similar) == 1 else word)
    command = REQUEST.sub('', ' '.join(normalized)).strip()
    if re.match(r'^(?:private )?(?:ask obsidian|obsidian recall)\b', command):
        return None
    tokens = set(command.split())
    mentioned = bool(tokens & PHONE)
    if mentioned and tokens & {'approval', 'notification', 'alert', 'push'}:
        if command.startswith(('send ', 'resend ', 'retry ', 'restart ', 'start ')) and tokens <= RETRY_WORDS:
            return 'retry'
        if tokens & {'why', 'problem', 'fail', 'failed', 'wrong', 'happened', 'status', 'working', 'troubleshoot'}:
            return 'status'
        if (('approval' in tokens or followup)
                and command.startswith(('i ', 'the ', 'my ', 'notification ', 'approval ', 'no '))
                and not tokens & {'if', 'maybe', 'think', 'whether', 'might', 'hope', 'or', 'when', 'but', 'though', 'tomorrow'}
                and '?' not in text):
            if REPORT_NOT.search(command) or tokens & {'missing', 'absent'}:
                return 'report-missing'
            if not tokens & NEGATIONS and re.search(rf'\b{REPORT_VERB}\b', command):
                return 'report-shown'
    if re.fullmatch(r'(?:enable|set up) (?:my )?(?:phone|iphone) (?:approval )?(?:alerts|notifications|approvals)', command):
        return 'setup-alerts'
    if command == 'connect my phone' or re.fullmatch(r'(?:link|connect|pair) (?:my |the )?(?:phone|iphone) for chat', command):
        return 'pair-chat'
    if mentioned and re.fullmatch(r'connect (?:to )?(?:the |my )?(?:phone|iphone)(?: please)?', command):
        return 'connection-choice'
    if followup and re.fullmatch(r'(?:why did (?:it|that) (?:fail|stop)|why didnt it work|what happened)(?: last time)?', command):
        return 'status'
    if followup and '?' not in text:
        if re.fullmatch(r'it (?:didnt|did not|never) (?:show(?: up)?|appear|arrive|come through)', command):
            return 'report-missing'
        if re.fullmatch(r'it (?:showed up|appeared|arrived|came through)', command):
            return 'report-shown'
    return None

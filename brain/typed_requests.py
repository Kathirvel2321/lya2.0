"""Local spelling help for typed previews and read-only task questions."""
import re


GREETING = re.compile(r'^(?:(?:hey|buddy|bro|lya|please|can you|could you)[ ,]+)+', re.I)
PROTECTED = re.compile(
    r'["“”‘’@/\\=_\x60]|[a-z]\.[a-z]|\b(?:password|passcode|pin|secret|token|key|otp|credential|ledger)\b'
    r'|\b(?:when(?:ever)? i say|and then|routine|shortcut|verbatim|literally|exactly)\b', re.I)
WORDS = ('notebook notebooks pencil pencils charger chargers groceries tomorrow interview deadline assignment '
         'report project meeting appointment medicine homework laptop computer exam chapters documents '
         'presentation application textbook shopping stationery headphones keyboard battery').split()
TYPOS = {'noyebook': 'notebook', 'notebok': 'notebook', 'tomorow': 'tomorrow',
         'tommorow': 'tomorrow', 'intervew': 'interview', 'deadlne': 'deadline',
         'finised': 'finished', 'alredy': 'already', 'taks': 'tasks', 'tsaks': 'tasks'}


def one_edit(a, b):
    """A single insertion, deletion, substitution or adjacent key swap."""
    if len(a) > len(b):
        a, b = b, a
    if len(b) - len(a) > 1:
        return False
    i = next((i for i, char in enumerate(a) if b[i] != char), len(a))
    if len(a) != len(b):
        return a[i:] == b[i + 1:]
    return a[i + 1:] == b[i + 1:] or (
        a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


def correct_word(match):
    word = match[0]
    if word in TYPOS:
        return TYPOS[word]
    if word in WORDS or len(word) < 6 or word in ('charge', 'present', 'stationary', 'chapter'):
        return word
    if word.endswith('s') and word[:-1] in WORDS:
        return word
    choices = [candidate for candidate in WORDS
               if word[0] == candidate[0] and one_edit(word, candidate)]
    return choices[0] if len(choices) == 1 else word


def typed_request(text):
    """Only rewrite recognized requests. Keep approval words and exact commands intact."""
    if len(text) > 500 or PROTECTED.search(text) or '\n' in text:
        return text
    words = GREETING.sub('', text.strip()).rstrip(' .!?')
    if re.fullmatch(r'(?:wat|what) (?:shuld|should|shud) i do (?:nxt|next)', words, re.I):
        return 'What should I do next?'
    if re.fullmatch(r'(?:show|list) (?:my )?(?:taks|tsaks|taskz)|(?:en |my )?tasks? (?:kaatu|kattu)', words, re.I):
        return 'Show my tasks'
    if re.fullmatch(r'(?:did i|have i) (?:already |alredy )?(?:finish|complete|finised) (?:it|that one)', words, re.I):
        return 'Is it done?'

    def corrected(value):
        return re.sub(r'(?<![\w.-])[a-z]+(?![\w.-])', correct_word, value)

    if re.fullmatch(r'(?:is|was|check if) .+ (?:done|finished|finised|pending)', words, re.I):
        revised = corrected(words)
        return revised + '?' if revised != words else text

    # Never convert a compound request into an executable sequence.
    if re.search(r'\b(?:and|then|or|don.t|never|not)\b|[;:]', words, re.I):
        return text
    remember = re.fullmatch(r'(?:remember|remeber|rember|remebr|remembr|rememebr|rememeber) (.+)', words, re.I)
    if remember:
        body = remember[1]
        if re.match(r'(?:how|when|where|why|what|whether|until|for|always)\b', body, re.I):
            return text
        revised = 'Remember ' + corrected(body)
        return revised if revised.casefold() != words.casefold() else text
    save = re.fullmatch(r'(?:save|svae|saye) (.+)', words, re.I)
    if save and corrected(save[1]) != save[1]:
        body = corrected(save[1])
        if re.match(r'(?:this|that|a task|a note|task|note)\b', body, re.I):
            return 'Save ' + body
        return 'Save this ' + body
    add = re.fullmatch(r'add (.+) to (?:my )?(?:tasks|taks|tsaks)', words, re.I)
    if add:
        revised = 'Add ' + corrected(add[1]) + ' to my tasks'
        return revised if revised.casefold() != words.casefold() else text
    shopping = re.fullmatch(r'buy (.+?)(?:,? actually make it (.+))?', words, re.I)
    if shopping and not text.rstrip().endswith('?'):
        item = shopping[2] or shopping[1]
        return 'Remember to buy ' + corrected(item)
    tanglish = re.fullmatch(r'(.+?) (?:vaanganum|vanganum)(?:,? (?:task la |tasks la )?add pannu)?', words, re.I)
    if tanglish:
        return 'Remember to buy ' + corrected(tanglish[1])
    return text

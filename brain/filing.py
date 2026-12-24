"""Sort what the owner says, and what they ask, without being told to.

Fixed cue words find project news, lessons, ideas, plans and lists. A small table
of word weights, trained by tools/train_filing.py on invented sentences, tells a
fact about the owner from ordinary talk. An unclear sentence is left alone.
Nothing in this file reads, saves or sends a note.
"""
from dataclasses import dataclass
import datetime
import functools
import json
from pathlib import Path
import re

from brain import about_me, retention, spoken_memory

MODEL = Path(__file__).with_name('filing_model.json')
SURE = 0.8            # A sentence is a personal fact only above this chance.
SURE_BASIC = 0.5      # Enough for a topic About me knows, such as studies, and for family, health or money,
                      # where a missed sentence would go to chat.
MAX_ITEMS, MAX_CHARS = 3, 340  # One dated Obsidian line must stay under 400 characters.

LAPTOP, OBSIDIAN, NOTION, BITWARDEN = 'locked notes', 'Obsidian', 'Notion', 'Bitwarden'
PLACES = {'Personal': LAPTOP, 'Secret': BITWARDEN,
          'Decision': OBSIDIAN, 'Next step': OBSIDIAN, 'Status': OBSIDIAN, 'Blocker': OBSIDIAN, 'Deadline': OBSIDIAN,
          'Fix': OBSIDIAN, 'Learned': OBSIDIAN, 'Note': OBSIDIAN, 'Idea': NOTION, 'Plan': NOTION, 'List': NOTION}
PASSED = 'Passing'  # Private talk that is not worth a note. It is not saved, and it is still not sent to chat.
PROJECT_ONLY = {'Status', 'Next step', 'Blocker', 'Deadline'}  # Noise unless a project is known.
FOLLOWS = PROJECT_ONLY | {'Decision', 'Fix'}  # Belongs to the project being discussed, if none is named.

WE = r"(?:i|we)(?:'ve| have)?(?: finally| just| now| also| already)* "
AM = r"(?:i|we)(?:'m| am|'re| are)(?: now| also| still| currently)* "
VERBS = r"(?:add|build|make|create|try|design|use|put|give|connect|mount|print|write|start)"
CUES = [(kind, re.compile(pattern, re.I)) for kind, pattern in (
    ('Idea', rf"^(?:(?:i have|i've got|i got|here(?:'s| is)) )?(?:an?|my|another|one more|the|new)? ?(?:\w+ )?idea(?: for [\w ]+?)?\s*(?:is|:|,|-|to|where|about)[ :]"
             # Spoken text often has no comma after "idea".
             r"|^(?:i have|i've got|i got|here(?:'s| is)) (?:an?|another|one more) (?:\w+ )?idea (?:the|we|i|it|lya|my|our|that|a|for)\b.{8,}"
             rf"|^what if (?:i|we|it|the \w+) {VERBS}|^what if we |^(?:maybe |perhaps )?(?:i|we|lya) (?:could|should) (?:also )?{VERBS}\b"
             r"|^(?:maybe|perhaps) (?:i|we|lya) can |^it (?:would|will) be (?:so |really |very )?(?:cool|nice|great|awesome|useful|good|better) (?:if|to) "),
    ('Next step', r"^(?:(?:our|my|the) )?next step(?: for [\w ]+?| on [\w ]+?)?\s*(?:is|:)|^next,? (?:i|we)(?:'ll| will| need to| have to| must|'m going to| am going to|'re going to| are going to) "),
    ('List', r"^(?:i|we)(?:'ve| have| also)*(?: got| need| have| want| must| should)*(?: to)? (?:buy|order|purchase|pick up) (?!it\b|that\b|this\b|time\b)"
             r"|^(?:add|put) .+ (?:to|on|in) (?:my|the|our) (?:[\w-]+ )?list\b|^(?:my |the )?(?:shopping|reading|watch|movie|book|buying|grocery) list(?: is)?\s*[: ]"
             r"|^we(?:'re| are) out of |^we(?:'ve| have)? ran out of "),
    ('Plan', rf"^{AM}plan(?:ning|ned)? (?:to|on|for|a|an)\b|^(?:i|we) plan(?:ned)? (?:to|on) |^(?:my|our|the) plan (?:is|for)\b"
             rf"|^{AM}going to (?:build|make|start|learn|launch|create|publish|write|design|visit|travel|buy|open|apply)\b"
             r"|^(?:i|we) want to (?:build|make|start|launch|create|publish|learn (?!more\b|about this\b)|open (?!it\b|this\b|that\b)|visit|travel|write a|become)\b"),
    ('Decision', rf"^{WE}(?:decided|agreed|chose|chosen|settled on|went with|picked) (?!it\b|that\b(?! )|so\b)"
                 rf"|^{AM}going with |^(?:my|our|the) (?:final )?decision is |^(?:i|we)(?:'ll| will) (?:go with|switch to|stick with) (?!it\b|that\b|this\b)"),
    ('Fix', rf"^(?:the |my |our )?(?:fix|solution)(?: for [\w ]+?)? (?:was|is)\b|^{WE}(?:fixed|solved|repaired|sorted out) .+? (?:by|with|using) "
            r"|^(?!it |this |that |everything )[\w' ]+? (?:works|worked|is working|started working)(?: again| now| fine)* (?:after|when|because|once) "),
    ('Learned', rf"^{WE}(?:today |recently )?(?:learned|learnt|found out|discovered|figured out) (?:today )?(?!it\b|that\.?$|nothing\b)"
                r"|^today (?:i|we) (?:learned|learnt|found out) |^(?:it )?turns out (?:that )?|^(?:lesson learned|lesson|tip|note)\s*:"),
    ('Blocker', rf"^{AM}(?:stuck|blocked) (?:on|with|at|by|because) (?!it\b|this\b|that\b)|^(?:my|our|the) (?:main |biggest )?blocker is "
                rf"|^{AM}waiting for (?:the|my|a|an) .+ (?:to|before|for) "),
    ('Deadline', r"\b(?:deadline|due date|last date)\b.* is |\bis due (?:on|by|next|tomorrow|this)\b"),
    ('Status', rf"^{WE}(?:finished|completed|built|tested|installed|soldered|connected|printed|uploaded|deployed|launched|submitted|published|assembled|wired) (?!it\b|that\b|this\b|eating|lunch|dinner|breakfast)"
               rf"|^{AM}(?:working on|building|making|developing|designing) (?!it\b|this\b|that\b|fun\b|noise\b|food\b|lunch\b|dinner\b|tea\b|coffee\b)"
               r"|^(?:the|my|our) .+? (?:is|are)(?: now| finally| almost| half| fully)* (?:done|finished|complete|completed|ready|working|live|online|tested|built)\b"
               r"|\b\d+ ?(?:%|percent) (?:done|complete|finished|ready)\b"),
)]

LEAD = re.compile(r"^(?:(?:(?:hey|hi|hello|ok|okay|so|well|and|also|but|oh|actually|by the way|btw|yes|yeah|fyi|now)\b|"
                  r"(?:you know what|guess what|listen)\b|(?:lya|laya|leya|liya|buddy|bro)\b)[, ]+)+", re.I)
ASKS = re.compile(r"^(?:what|why|how|when|who|whom|whose|where|which|can|could|would|will|do|does|did|is|are|am|was|were|should|shall|may|"
                  r"have you|has|had)\b", re.I)
ORDER = re.compile(r"^(?:tell|show|explain|give|write|make|create|open|close|play|stop|start|find|search|help|let|let's|please|translate|"
                   r"summari[sz]e|read|check|say|call|send|speak|talk|answer|repeat|describe|compare|list|draw|turn|set|remember|forget|recall|"
                   r"remind|cancel|delete|remove|correct|undo|look|go|wait|imagine|pretend|teach|suggest|recommend|calculate|convert|define|"
                   r"use|keep|don't|do not|never|always|private|secret|project|task|link|public|shared|obsidian|council|research)\b", re.I)
EMBEDDED = re.compile(r"\b(?:can|could|would|will|do|did|are|should) you\b|\b(?:tell|help|show|give) (?:me|us)\b|\blet me know\b|\bplease\b|"
                      r"\bhow (?:do|can|should|to|would) (?:i|we)\b|\bwhat (?:do|can|should|would) (?:i|we)\b|\bi (?:want|need|asked) you\b|"
                      r"\bwhat do you\b|\bshould i\b|\bcan i\b|\bexplain\b", re.I)
UNSURE = re.compile(r"\b(?:maybe|might|perhaps|probably|possibly|hypothetically|not sure|i (?:think|guess|suppose)|for example|imagine|"
                    r"if i were|as if|not yet decided|haven't decided|have not decided)\b", re.I)
YOU = re.compile(r"\b(?:you|your|yours|you're|u)\b", re.I)
SECRET = re.compile(r"\b(?:pass ?words?|pass ?codes?|passphrases?|api[ _-]?keys?|access tokens?|private[ _-]keys?|recovery[ _-](?:codes?|keys?|phrases?)|"
                    r"seed phrase|otp|cvv)\b(?: (?:for|of|to) .{1,40}?)?\s*(?:is|was|=|:)\s*\S|"
                    r"\bpin(?: number| code)?(?: (?:for|of) .{1,40}?)? (?:is|was) ?\d{3,}|\b(?:sk-|nvapi-|gsk_|ghp_|github_pat_|ntn_)\S+|(?:\d[ -]?){12,}", re.I)
# These words are about people in private life, but parts and software in a project.
TECHNICAL = re.compile(r"\b(?:body|sleep\w*|weight|weigh\w*|life|dead|die|dying|operations?|tablets?|api|tokens?|keys?|accounts?|credit|block|door|"
                       r"flat|layout|registration|bank\w*|community|he|she|they|them|their|it|partners?|managers?|child|children|parents?|"
                       r"kill\w*|hurt\w*|failed|periods?|bills?|paid|blind|smok\w*|trans|private|hid(?:e|den|ing)|sick)\b", re.I)
SOON = re.compile(r"\b(?:today|tonight|tomorrow|day after tomorrow|(?:next )?(?:" + '|'.join(retention.DAYS) + r")|"
                  r"(?:in|after) (?:the next |a )?" + retention.COUNT + r" days?)\b", re.I)

# Moods and what someone is doing this minute.
PASSING = re.compile(r"^(?:i|we)(?:'m| am|'re| are| was| were| feel| felt)(?: (?:so|very|really|too|a (?:bit|little)|just|still|now|feeling|also))* "
                     r"(?:bored|tired|sleepy|hungry|thirsty|busy|happy|sad|angry|lazy|late|excited|confused|stressed|free|fine|okay|ready|"
                     r"looking|asking|talking|thinking|waiting|listening|sitting|standing|walking|telling|speaking)\b|"
                     r"^my \w+ (?:is|are)(?: just| still| now)* (?:calling|sleeping|cooking|laughing|watching|sitting|standing|eating|shouting|talking|singing|"
                     r"playing|crying|waiting|asking|resting|reading|here|there|outside|funny|right|wrong)\b|"
                     r"^(?:the|that|this|your|my) idea (?:is|was|sounds|looks) (?:so |very |really |not )?(?:good|bad|nice|great|cool|awesome|wrong|fine|okay|better|crazy)\b", re.I)
# What only happened today is small talk, unless it is an appointment or changes something.
MOMENT = re.compile(r"\b(?:today|tonight|this (?:morning|afternoon|evening)|last night|yesterday|(?:right|just) now)\b", re.I)
MATTERS = re.compile(r"\b(?:exams?|tests?|viva|interviews?|meetings?|appointments?|class(?:es)?|flight|train|doctor|dentist|hospital|surgery|operation|"
                     r"presentation|deadline|due|submit\w*|wedding|married|engaged|birthday|anniversary|function|ceremony|funeral|born|died|passed|failed|"
                     r"scored|won|joined|started|quit|resigned|promoted|hired|fired|moved|shifted|bought|sold|ordered|lost|stolen|broke|paid|lent|borrowed|"
                     r"owe|parked|kept|put|hid|diagnosed|fever|injured|accident|left (?:my|the) \w+|got (?:a|the|my) (?:new )?(?:job|offer|promotion|visa|licence|"
                     r"license|passport|results?|marks|scholarship|bike|car|phone|laptop|dog|cat)(?! \w+ today))\b", re.I)

# "I saw a dog in the park" happened once and is over. "I sold my bike" happened once and is still true.
# Each line is a pattern for a change that lasts, or for something the owner may ask about later.
MINE = r"(?:my|our|his|her)"
WHOSE = r"(?:my|the|his|her|our|their|a|an|all)"
SPOT = r"(?:in|on|at|under|behind|inside|near|with|beside)"
FOOD = r"(?:milk|coffee|tea|juice|bread|food|snacks?|vegetables|groceries|pizza|breakfast|lunch|dinner|sweets?|ice cream)"
STAYS = re.compile(r"\b(?:" + '|'.join((
    # Family, health and how things used to be
    r"born|(?<!battery )(?<!phone )(?<!laptop )died|passed away|married|engaged|divorced|separated|miscarriage|grew up|used to|named \w+|(?:in|since) (?:19|20)\d\d",
    r"diagnosed|admitted|injured|accident|surgery|operation|stroke|heart attack|bypass|stopped (?:eating|drinking|smoking|taking|using|going)|gave up (?:\w+ing|sugar|meat|coffee)",
    rf"broke (?:up|{MINE} (?:\w+ )?(?:arm|leg|hip|wrist|hand|ankle|foot|nose|rib|bone|finger|shoulder|tooth))|(?:hurt|kill\w*) (?:my|him|her|them)sel(?:f|ves)",
    r"had an? (?:\w+ )?(?:baby|boy|girl|son|daughter|fall|attack|abortion|seizure)",
    rf"met {MINE} (?:\w+ )?(?:wife|husband|friend|partner|boss|girlfriend|boyfriend|guide|mentor)|met (?!{WHOSE} |some)\w+ (?:at|in|through)",
    # Study and work
    r"studied|graduated|scored|won|joined|quit|retired|resigned|promoted|hired|fired|worked (?:in|at|as|for)|getting (?:a|an|my) (?:raise|promotion|job|offer)",
    rf"(?:passed|failed|cleared) (?:in |{WHOSE} )?(?:\w+ )?(?:exams?|tests?|interview|semester|year|maths|physics|chemistry|viva|class)",
    r"(?:exams?|tests?|syllabus) (?:covers?|has|have|includes?|is|are|will)|got (?:selected|placed|admission|transferred|into|\w+ (?:percent|marks|rank))",
    r"started (?:a|my|his|her|learning|studying|working|going|taking|school|college|classes)|submitted|applied (?:for|to)|registered|enrolled|signed up",
    r"(?:finished|completed|got) (?:my|his|her|a|the) (?:\w+ )?(?:degree|course|diploma|masters|phd|training|internship|job|offer|promotion|visa|licen[cs]e|"
    r"passport|scholarship|bike|car|scooter|phone|laptop|dog|cat|puppy|kitten|certificate|loan)|got an? (?:new|used|second hand)",
    # Money, things and where they are
    rf"(?:bought|ordered|sold)(?! (?:\w+ ){{0,3}}?{FOOD}\b)|lent|borrowed|ow(?:e|es|ed)|paid|donated|adopted|inherited|gave (?:\w+ )?(?:my|our) (?:\w+ ){{1,3}}?to",
    rf"renewed|cancelled {WHOSE} (?:\w+ )?(?:subscription|membership|ticket|booking|order|flight)|(?:raised|increased|reduced|cut) (?:my|the|our) (?:\w+ )?(?:rent|salary|fees|pay|pocket money)",
    rf"lost (?:{MINE}|their|a|the (?:\w+ )?(?:keys?|card|job)|weight|\d+)|stolen|stole {MINE}|parked|hid|left (?:my|the|his|her) (?:job|company|college|school|\w*band|wife)",
    rf"(?:kept|put|placed|stored|left) {WHOSE} (?:\w+ ){{1,5}}?{SPOT} \w+|kept (?:it|them) {SPOT}|(?:set|saved) (?:my|the|our|it|them) (?:\w+ ){{0,4}}?(?:to|as|{SPOT}) \w+",
    # Homes, places, promises and set-up
    rf"moved (?:to|into|in|out|back|house|(?:the|{MINE}) (?:\w+ ){{1,4}}?(?:to|into|under|behind) \w+)|shifted (?:to|into|house)|went abroad|lived in|installed|planted|promised",
    r"opened (?:a|an|his|her|my|our) (?:\w+ )?(?:shop|store|bakery|business|company|account|restaurant|clinic|office)",
    r"changed (?:my|his|her) (?:\w+ )?(?:number|name|job|address|school|college|email|department|major|bank|plan)",
)) + r")\b", re.I)
IRREGULAR = frozenset(
    'was were had did went came saw heard said told thought felt found got gave took made knew met ate drank slept woke ran sat stood spoke '
    'wrote drove rode flew fell broke lost left kept put bought brought sold sent spent paid built caught taught held led read rang sang swam '
    'threw wore won hit cut shut let set stuck stole hid grew began forgot chose drew shook smelt spilt burnt dreamt learnt bit blew froze tore'.split())
NOT_PAST = frozenset('need needed feed speed seed bed red shed hundred named called married supposed interested allowed united limited retired used '
                     'indeed embed bored tired scared worried confused excited'.split())
NOW = frozenset("am is are 'm 're 've have has do does don't doesn't will 'll won't can can't cannot must should need needs want wants like likes love loves hate hates "
                "prefer prefers live lives work works study studies play plays use uses own owns eat eats drink drinks speak speaks teach teaches know knows "
                "go goes keep keeps run runs drive drives take takes wear wears".split())
BETWEEN = frozenset('just also really finally suddenly almost then once recently already never always even still only actually accidentally nearly somehow both all'.split())
REPORT = re.compile(r"^(?:\w+ ){1,5}?(?:says?|said|told|asked|thinks|mentioned|warned|texted|complained|joked|announced)\b(?P<what>.*)$", re.I)
ADVICE_OF = re.compile(r"\b(?:doctor|dentist|physiotherapist|therapist|lawyer|bank)\b", re.I)
STRANGER = re.compile(r"^(?:someone|somebody|everyone|everybody|people|(?:an?|some|two|the) (?:\w+ )?(?:man|men|woman|women|guys?|girls?|boys?|kids?|person|people|couple|stranger|lady|driver))\b", re.I)
SERIOUS = ('health', 'money', 'something personal', 'contact or identity details')
HARMLESS = re.compile(r"(?<!\bam )(?<!\bi'm )(?<!\bis )(?<!\bare )(?<!\bwas )\bbroke\b|\b(?:party|tired)\b", re.I)  # "The cup broke", "a street party".
TROUBLE = re.compile(r"\b(?:hit|beat|slapped|kicked|attacked|touched|forced|threatened|followed|blackmail\w*|scream(?:ed|s) at|yell(?:ed|s) at) (?:me|us|her|him|my)\b|"
                     r"\bran away\b|\bcheated\b|\bleft (?:me|us)\b|"
                     r"\b(?:cried|crying|violent|abus\w+|rap(?:ed|ist)|faint(?:ed|ing)?|vomit\w*|bleed\w*|bled|lump|positive|gay|pregnant|suicid\w*|murder\w*|prison)\b", re.I)
# Parts, rooms and gadgets that misbehave. The owner will fix them or forget them.
FAULT = re.compile(r"^(?:the|my|our) (?:[\w']+ ){1,6}?(?:is|are|keeps?|has been)(?: just| still| again| so| very| really| making| a| some)* "
                   r"(?:broken|stuck|loose|noisy|slow|loud|frozen|jammed|dirty|dusty|flickering|leaking|beeping|blinking|buzzing|lagging|hanging|crashing|overheating|"
                   r"(?:\w+ )?(?:noises?|sounds?|beeps?))\b", re.I)


@dataclass(frozen=True)
class Item:
    kind: str
    text: str
    project: str = ''
    private: str = ''  # Why this stays on the laptop, or ''.

    @property
    def place(self):
        return LAPTOP if self.private and self.kind != 'Secret' else PLACES[self.kind]


@dataclass(frozen=True)
class Question:
    words: frozenset      # What it is about, as word stems.
    kind: str = ''        # A kind the question names, such as Decision.
    own: bool = False     # About the owner's own life or work.
    recall: bool = False  # Only a saved note can answer it. A model must not guess.


@functools.cache
def table():
    return json.loads(MODEL.read_text(encoding='utf-8'))


def tidy(text):
    return ' '.join(text.replace('’', "'").split())


def sentences(text):
    """Split into sentences, keeping the mark that ends each one."""
    return [LEAD.sub('', part.strip()) for part in re.split(r"(?<=[.!?])\s+(?=\S)|\n+", text.replace('’', "'")) if part.strip()]


def ordinary(text):
    """True for a question, a request or an unfinished thought."""
    words = text.split()
    return (text.endswith('?') or len(words) < 3 or len(words) > 60 or len(text) > MAX_CHARS
            or bool(ASKS.match(text) or ORDER.match(text) or EMBEDDED.search(text)))


def cue(text):
    for kind, pattern in CUES:
        if pattern.search(text):
            return kind
    return ''


def personal(text, today):
    """Chance that a sentence is a fact about the owner's life."""
    marked = retention.dates(retention.clean(text), today)[1]
    return retention.chances(marked, table())[0]


def once(text):
    """True when the main verb tells what happened, as in "my cat knocked over the cup"."""
    words = re.findall(r"[a-z]+|'(?:m|re|ve|ll)\b|\d+", re.sub(r"n't\b", 'nt', text.casefold().replace("'s ", ' ')))
    alone = bool(words) and words[0] in ('i', 'we', 'he', 'she', 'they', 'it', 'someone', 'somebody', 'everyone', 'everybody', 'nobody')
    for number, word in enumerate(words[1:12], 1):
        if word in ('didnt', 'couldnt', 'wasnt', 'werent', 'hadnt') or word in IRREGULAR:
            return True
        if word in NOW or word in ('dont', 'doesnt', 'isnt', 'arent', 'havent', 'hasnt', 'wont', 'cant', 'cannot'):
            return False
        if word.endswith('ed') and word not in NOT_PAST and (alone or number > 1):
            return True
        if alone and word not in BETWEEN:
            return False  # The verb after "I" is not a past one.
    return False


def passing(text, today):
    """True for one-time events, other people's words and faults that leave nothing to remember."""
    # Health, money and trouble at home stay as careful as before: kept on the laptop and never sent to chat.
    plain = HARMLESS.sub(' ', TECHNICAL.sub(' ', text))
    heavy = bool(TROUBLE.search(text)) or any(about_me.CHECKED[reason].search(plain) for reason in SERIOUS)
    if FAULT.search(text) and not heavy and not about_me.CHECKED['family or another person'].search(text):
        return True
    if STRANGER.match(text) and once(text) and not heavy and not re.search(r"\b(?:my|me|our|us)\b", text, re.I):
        return True
    report = REPORT.match(text)
    if report and (heavy or ADVICE_OF.search(text)):
        return False
    if not report and not once(text):
        return False
    said = report['what'] if report else text
    return not heavy and not STAYS.search(said) and not any(day > today for day in retention.dates(retention.clean(said), today)[0])


def about_owner(text, today):
    chance, moment = personal(text, today), MOMENT.search(text)
    if moment:
        return bool(MATTERS.search(text)) and chance >= SURE_BASIC
    lasting = retention.ALWAYS.search(retention.clean(text)) and about_me.FIRST.match(text)
    lasting = lasting or any(pattern.search(text) for pattern in (about_me.DETAILS, *about_me.CHECKED.values()))
    vague = re.search(r"\b(?:it|this|that|these|those|something|anything|more)$|^i (?:\w+ )?(?:it|this|that)\b", text, re.I)
    return chance >= SURE or not vague and chance >= SURE_BASIC and bool(lasting or about_me.BASIC.match(text))


def exact_dates(text, today):
    """Write the real date beside "tomorrow" or "Friday", so the note stays true later."""
    if retention.kind(text, today)[0] != 'event':
        return text

    def add(match):
        found = retention.dates(match[0].casefold(), today)[0]
        return f'{match[0]} ({retention.say(found[0], today)})' if found else match[0]
    return SOON.sub(add, text, count=2)


def words_of(text):
    return [about_me.stem(word) for word in about_me.words(text)]


def project_in(text, known=()):
    """The project a sentence names: a known one, or one introduced as such."""
    said = words_of(text)
    for name in sorted(known, key=len, reverse=True):
        part = words_of(name)
        if part and any(said[at:at + len(part)] == part for at in range(len(said) - len(part) + 1)):
            return name
    for pattern in (r"\b(?:working on|building|making|developing|designing) (?:(?:a|an|my|our|the) )?(?:project )?(?P<name>[\w -]+?)(?: (?:project|now|today|with|using|for|that|which|and|in|at|from)\b.*)?$",
                    r"\bproject (?P<name>[\w-]+(?: [\w-]+)?)$", r"\b(?:for|on|in|of|with|to) (?:my|our|the) (?P<name>[\w-]+(?: [\w-]+){0,2}) project\b", r"^(?:my|our|the) (?P<name>[\w-]+(?: [\w-]+){0,2}) project\b",
                    r"\b(?:for|on) (?:my|our) (?P<name>[\w -]+)$"):
        match = re.search(pattern, text.rstrip(' .!'), re.I)
        if match and 1 <= len(match['name'].split()) <= 4 and not re.fullmatch(
                r"(?:it|this|that|own|new|old|first|next|main|final|small|big|life|family|self|sister|brother|mother|father|friend|fun|money)", match['name'], re.I):
            return ' '.join(match['name'].split())
    return ''


def private_reason(text, kind):
    """Why a sentence must stay on the laptop, or ''. The wording comes from About me."""
    reason = about_me.private_reason(text if kind == 'Personal' else TECHNICAL.sub(' ', text))
    return reason if reason in about_me.CHECKED or reason in ('contact or identity details',) else ''


def sort(text, today=None, known=(), active='', *, limit=MAX_ITEMS):
    """Return the items worth keeping from one message, usually none or one.

    Private talk that is over by tomorrow comes back as PASSED: no note, and no chat model either.
    """
    today = today or datetime.date.today()
    found = []
    for part in sentences(text):
        if SECRET.search(part):
            return [Item('Secret', '')]  # Never repeat a secret, even in memory.
        idea = re.match(r"what if\b", part, re.I) and cue(part) == 'Idea'
        if not idea and ordinary(part):
            continue
        said = tidy(part).rstrip(' .!?;,').replace('|', '/')
        if PASSING.match(said) and cue(said) != 'Blocker':
            continue
        kind = cue(said)
        if (kind != 'Idea' and UNSURE.search(said)) or YOU.search(said) and not re.search(r"\blya\b", said, re.I):
            continue
        project = project_in(said, known) or (active if kind in FOLLOWS else '')
        if kind in PROJECT_ONLY and not project:
            kind = ''
        if not kind and spoken_memory.CREDENTIAL.search(said):
            continue
        if not kind and project_in(said, known) in known and not MOMENT.search(said) and personal(said, today) >= SURE_BASIC:
            kind = 'Note'  # About a project the owner already has, such as "I moved my robot arm to the lab".
        if not kind and about_owner(said, today):
            kind = 'Personal'
            if passing(said, today):
                kind = PASSED if private_reason(said, kind) else ''
        if kind:
            personal_kind = kind in ('Personal', PASSED)
            found.append(Item(kind, said, '' if personal_kind else project, private_reason(said, 'Personal' if personal_kind else kind)))
    return sorted(found, key=lambda item: item.kind == PASSED)[:limit]


def private_turn(text, today):
    """Check the entire turn, including sentences beyond the filing limit."""
    return any(item.private or item.kind == 'Secret'
               for item in sort(text, today, (), 'any', limit=None))


def worth_keeping(text, today=None):
    """True when at least one sentence would become a note."""
    return any(item.kind != PASSED for item in sort(text, today, (), 'any'))


NAMES = [(kind, re.compile(rf"\b(?:{pattern})\b", re.I)) for kind, pattern in (
    ('Next step', r'next steps?|(?:do|work on) next'), ('Decision', r'decid\w*|decisions?|cho(?:o)?sen?|chose|agreed?|settled?'),
    ('Idea', r'ideas?'), ('Learned', r'learn(?:ed|t)|lessons?|found out|discovered'), ('Fix', r'fix(?:ed|es)?|solved?|solutions?|repair(?:ed)?'),
    ('List', r'(?:shopping|reading|watch|movie|book|buying|grocery|my) lists?|(?:need|have|supposed|want(?:ed)?) to buy'),
    ('Blocker', r'stuck|blockers?|blocked|blocking'), ('Deadline', r'deadlines?|due(?: date)?|last date'),
    ('Plan', r'plans?|planned|planning'), ('Status', r'status|progress|how far'))]
ASKING = re.compile(r"^(?:what|what's|whats|why|how|when|when's|who|who's|whom|whose|where|where's|which|did|do|does|have|has|am|is|are|was|were|can|could|will|should|"
                    r"tell me|show(?: me)?|remind me what|give me|list|any)\b", re.I)
OWN = re.compile(r"\b(?:my|mine|our|ours)\b|\b(?:did|have|had|was|were|do|am|are) (?:i|we)\b|\b(?:i|we) (?:told|said|decided|saved|planned|chose|"
                 r"fixed|used|need|have|had|bought|kept|put|left|learned|learnt|wanted)\b|\bdo you (?:know|remember)\b", re.I)
VERB = r"(?:decide|decided|say|said|tell|told|plan|planned|choose|chose|agree|save|saved|learn|learned|learnt|note|mention|fix|fixed|buy|bought|keep|kept|put|finish|finished|leave|settle)"
RECALL = re.compile(rf"\b(?:did|have|had) (?:i|we)\b.*\b{VERB}\b|\b(?:i|we) {VERB}\b|\bwhat(?:'s| is| are| was| were) (?:my|our)(?: \w+){{0,3}} (?:ideas?|plans?|decisions?|next steps?|lists?|deadlines?|blockers?)\b|"
                    r"\b(?:show|tell|give|list)(?: me)? (?:my|our)(?: \w+){0,2} (?:ideas?|plans?|decisions?|next steps?|lists?)\b|\bdo you (?:know|remember) (?:my|when|where|what i|which)\b", re.I)
# "What is my locker number" has one true answer, and only the owner's notes can hold it.
FACT = re.compile(r"^(?:what|what's|whats|who|who's|whos|when|when's|whens|where|where's|wheres|which|how old|what time)(?: (?:is|are|was|were|does|did))? my "
                  r"(?!.*\b(?:best|worst|better|options?|chances?|mistakes?|errors?|faults?|questions?|answers?|code|problems?)\b)[\w' -]+$", re.I)
# Advice and general knowledge, even when the sentence says "my" or "I".
ADVICE = re.compile(r"\b(?:how (?:do|can|should|to|would)|should i|can i|could i|what should|which .*should|best way|why (?:is|are|does|do|did) my|improve|recommend|suggest|explain|mean|meaning|define)\b|"
                    r"^what(?:'s|s| is| are) an? |\bhow (?:do|does) .+ work\b", re.I)
EMPTY = about_me.PLAIN | frozenset(
    'mine our ours we us he she they them their there here any some all every also show give list anything something everything please '
    'thing things say said saying told mention mentioned save saved note notes noted keep kept put about regarding thought think '
    'project projects decide decided decision decisions choose chose chosen agree agreed idea ideas plan plans planned planning '
    'learn learned learnt lesson lessons fix fixed solve solved solution step steps next buy bought need needed supposed '
    'status progress far stuck blocker blocked deadline due last latest new first time today yesterday ago week month then than when '
    'may might must shall make made use used using get got go going went want wanted like as by from up out off if into not no yes '
    'why date day name anyone someone person exactly again before after obsidian notion lya s t re ve ll d m'.split())
EMPTY_STEMS = frozenset(about_me.stem(word) for word in EMPTY)


def question(text, known=()):
    """Understand a question before answering it, or return None for anything else.

    A question that names one of the owner's projects is about the owner's own work.
    """
    text = LEAD.sub('', tidy(text)).strip()
    text = re.sub(r"^(?:please |(?:can|could|would) you (?:please )?(?=tell|show|give|list))", '', text, flags=re.I)
    if not text or len(text) > 400 or not (text.endswith('?') or ASKING.match(text)) or SECRET.search(text):
        return None
    if ORDER.match(text) and not ASKING.match(text):
        return None
    said = text.rstrip(' .!?')
    kind = next((kind for kind, pattern in NAMES if pattern.search(said)), '')
    advice = bool(ADVICE.search(said))
    stems = frozenset(stem for word, stem in zip(about_me.words(said), words_of(said)) if word not in EMPTY and stem not in EMPTY_STEMS)
    project = bool(known) and project_in(said, known) in known
    own = bool(OWN.search(said) or project) and not advice
    return Question(stems, kind if own or kind in ('Next step', 'Idea', 'Decision', 'Blocker') else '', own,
                    own and bool(RECALL.search(said) or FACT.search(said) or project and kind))

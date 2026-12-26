"""Short-lived exam conversation shared by the desktop and laptop-hosted phone."""
from dataclasses import dataclass, replace
import datetime
import re
import unicodedata

from brain import advice, filing, spoken_memory
from brain.abilities import Step
from skills import reminders, when

START = re.compile(r"(?:(?:buddy|lya|hey)[, ]+)*(?:tomorrow[,]? i have (?:an? |my )?(?:exam|test)|"
                   r"i have (?:an? |my )?(?:exam|test) tomorrow|my exam is tomorrow|"
                   r"naa?la(?:i|y)?(?:kku|ki)? (?:enakku )?(?:exam|test)(?: irukku)?|"
                   r"enakku naa?la(?:i|y)?(?:kku|ki)? (?:exam|test)(?: irukku)?|"
                   r"(?:எனக்கு )?நாளை(?:க்கு)? (?:எனக்கு )?(?:தேர்வு|பரீட்சை|எக்ஸாம்|exam)(?: இருக்கு| இருக்கிறது| உள்ளது)?)", re.I)
NUMBERS = {**when.NUMBERS, 'zero': 0}
for value, pair in enumerate(('ondru ஒன்று', 'rendu இரண்டு', 'moonu மூன்று', 'naalu நான்கு',
                              'anju ஐந்து', 'aaru ஆறு', 'ezhu ஏழு', 'ettu எட்டு', 'onbadhu ஒன்பது', 'pathu பத்து'), 1):
    NUMBERS.update(dict.fromkeys(pair.split(), value))
NUMBERS.update(irandu=2, moonru=3, naangu=4, aindhu=5, ainthu=5, onbathu=9, patthu=10)
NUMBERS.update({'பூஜ்ஜியம்': 0, 'பதினொன்று': 11, 'பன்னிரண்டு': 12, 'pathinonnu': 11, 'pannirandu': 12})
NUMBER = r"(?:\d{1,3}|" + '|'.join(map(re.escape, NUMBERS)) + ')'
UNIT = r"(?:chapters?|units?|lessons?|பாடங்கள்?|அத்தியாயங்கள்?|பகுதிகள்?)"
FINISHED = r"(?:done|finished|mudich(?:iten|itten|utten)|முடித்தேன்|முடிச்சிட்டேன்|முடிச்சேன்)"
COUNTS = re.compile(rf"(?:total |motham |மொத்தம் )?(?P<total>{NUMBER})(?: {UNIT})?(?:[, ]+(?:but |and |ஆனால் |aana )?"
                    rf"(?:(?:i(?:'ve| have)? )?(?:already )?(?:finished|completed|done) (?P<done>{NUMBER})|"
                    rf"(?P<finished>{NUMBER})(?: {UNIT})? {FINISHED}))?")
CORRECTION = re.compile(r"^(?:no[, ]+|actually[, ]+|i meant |make that |sorry[, ]+|correction[: ]+|illa[, ]+|இல்லை[, ]+)")
EXAM_DATE = re.compile(r"(?:my |the )?(?:exam|test) (?:is|was moved to|will be) (?:on )?(?P<day>.+)")
APPROVE = re.compile(r"(?:yes|yeah|yep|sure|okay|ok|go ahead|seri|sari|aama|ஆம்|ஆமாம்|ஆமா|சரி)"
                     r"(?:[, ]+(?:and )?(?:remind me|set a reminder|remind pannu(?:nga)?|நினைவூட்டு(?:ங்கள்)?)(?P<time>.*))?")
CLOCK = re.compile(r"(?:at |tonight at |today at )?(\d{1,2}(?::\d{2})?)\s*([ap]m)(?:\s*(?:ku|க்கு))?"
                   r"|(?P<period>காலை|மாலை|இரவு|kaalai|maalai|iravu|raatthiri) "
                   rf"(?P<hour>{NUMBER})(?::(?P<minute>\d{{2}}))?(?: மணி(?:க்கு)?| mani(?:kku)?| ku)?")
CANCEL = {'no', 'stop', 'cancel', 'never mind', 'not now', 'vendam', 'venaam', 'வேண்டாம்', 'ரத்து செய்'}
REPEAT = {'continue', 'resume', 'say that again', 'repeat that', 'thodarunga', 'marubadi sollu', 'தொடரவும்', 'மறுபடியும் சொல்லு'}


@dataclass(frozen=True)
class Study:
    day: datetime.date
    subject: str = ''
    total: int = 0
    done: int = 0
    saved: bool = False
    language: str = 'en'


def number(word):
    return int(word) if word.isdigit() else NUMBERS[word]


def normalize(text):
    return ' '.join(unicodedata.normalize('NFC', text).replace('’', "'").split()).strip(' .!?,').casefold()


def clock_phrase(match):
    if match['period']:
        hour = number(match['hour'])
        minute = f":{match['minute']}" if match['minute'] else ''
        period = match['period']
        morning = period in ('காலை', 'kaalai') or hour == 12 and period in ('இரவு', 'iravu', 'raatthiri')
        half = 'am' if morning else 'pm'
    else:
        hour = int(match[1].split(':')[0])
        minute = ':' + match[1].split(':')[1] if ':' in match[1] else ''
        half = match[2]
    return f'today at {hour}{minute} {half}' if 1 <= hour <= 12 else ''


def handle(core, text, pending, check, stages):
    """Return a local reply, or hand a new topic back to normal routing."""
    brain = core.brain
    said = normalize(text)
    today = brain.librarian.today()
    if not brain._files_itself() or brain.private_mode:
        return None

    def ask(study, question, save=None):
        check()
        core.waiting = dict(at=core.now, study=study, question=question, save=save,
                            owner=brain.session.person_id, until=brain.session.verified_until)
        return question, 'core'

    if START.fullmatch(said):
        brain._authorize('tasks', text)
        filed = brain.file(text, check)
        prefix = filed.text + ' ' if filed else ''
        language = 'ta' if 'நாளை' in said else 'mixed' if 'tomorrow' not in said else 'en'
        question = {'ta': 'எந்தப் பாடம்? இன்று படிக்கத் திட்டமிடலாமா?',
                    'mixed': 'Enna subject? Innaikku study plan podalama?',
                    'en': 'Which subject? I can help you plan tonight’s study.'}
        return ask(Study(today + datetime.timedelta(days=1), language=language), prefix + question[language])
    if not pending or 'study' not in pending:
        return None
    if (pending['owner'] != brain.session.person_id or core.now >= pending['until']
            or pending['study'].day <= today):
        return 'That study session expired. Please tell me the exam date again.', 'core'
    brain._authorize('tasks', text)
    study, save = pending['study'], pending['save']

    def words(english, tamil, mixed):
        return {'en': english, 'ta': tamil, 'mixed': mixed}[study.language]

    if said in CANCEL:
        if study.saved:
            return words('Okay, no reminder.', 'சரி, நினைவூட்டல் வேண்டாம்.', 'Seri, reminder vendaam.'), 'core'
        return words('Okay, I dropped the draft.', 'சரி, திட்டத்தைச் சேர்க்கவில்லை.', 'Seri, plan save pannala.'), 'core'
    if said in REPEAT:
        return ask(study, pending['question'], save)
    if filing.SECRET.search(text) or spoken_memory.CREDENTIAL.search(text):
        return 'I left that out of the study plan.', 'core'
    prefix = ''
    if save and (answer := APPROVE.fullmatch(said)):
        timing = (answer['time'] or '').strip()
        previous = core.done
        reply, route = core.do([save], save.words, check, stages)
        if route != 'core' or core.done is previous:
            return reply, route
        if answer['time'] is None:
            return words(reply, 'படிப்புத் திட்டத்தைப் பணிகளில் சேர்த்துவிட்டேன்.', 'Study plan tasks-la add pannitten.'), route
        prefix = words(reply, 'படிப்புத் திட்டத்தைப் பணிகளில் சேர்த்துவிட்டேன்.', 'Study plan tasks-la add pannitten.') + ' '
        study = replace(study, saved=True)
        said = timing
    if study.saved:
        if match := CLOCK.fullmatch(said):
            phrase = clock_phrase(match)
            parts = when.read(phrase)
            invalid = words('Please give a valid time today with AM or PM.',
                            'இன்று எந்த நேரம்? காலை, மாலை அல்லது இரவு என்று சொல்லுங்கள்.',
                            'Innaikku sariyana time sollunga. AM illa PM nu sollunga.')
            try:
                if not parts:
                    return ask(study, prefix + invalid)
                when.settle(parts, core.now)
            except when.Unclear:
                return ask(study, prefix + invalid)
            request = reminders.Request('add', text=f'Study for the {study.subject} exam', phrase=phrase)
            step = Step('reminder', phrase, {'request': request})
            reply, route = core.do([step], phrase, check, stages)
            return prefix + reply, route
        if prefix or re.fullmatch(rf'(?:at )?{NUMBER}(?::\d{{2}})?(?: மணிக்கு| mani)?|after dinner|dinner ap(?:p)?ram|சாப்பிட்ட பிறகு', said):
            return ask(study, prefix + words('What time today should I remind you to study? Include AM or PM.',
                       'இன்று எத்தனை மணிக்கு நினைவூட்ட வேண்டும்? காலை, மாலை அல்லது இரவு என்று சொல்லுங்கள்.',
                       'Innaikku ethana manikku remind pannanum? AM illa PM nu sollunga.'))
        return None

    corrected = CORRECTION.sub('', said)
    changed_date = EXAM_DATE.fullmatch(corrected) if corrected != said else None
    if changed_date:
        day, remainder = advice.day_in(changed_date['day'], today)
        if not day or remainder.strip(' ,.!') or not today < day <= today + datetime.timedelta(days=advice.FARTHEST):
            return ask(study, 'Give a future exam date within the planning window. The draft has not changed.', save)
        study = replace(study, day=day)

    completed = re.fullmatch(rf"(?:i(?:'ve| have)? )?(?:already )?(?:finished|completed|done) ({NUMBER})(?: chapters?)?", corrected)
    completed = completed or re.fullmatch(rf"({NUMBER})(?: {UNIT})? {FINISHED}", corrected)
    if completed and study.total:
        corrected = f'{study.total} finished {completed[1]}'
    if changed_date:
        if not study.subject:
            return ask(study, 'Which subject is the exam for?')
    elif match := COUNTS.fullmatch(corrected):
        if not study.subject:
            return ask(study, 'Which subject is the exam for?')
        total = number(match['total'])
        done = number(match['done'] or match['finished'] or '0')
        if not 1 <= total <= advice.PARTS or done > total:
            return ask(study, f'How many chapters in total, from 1 to {advice.PARTS}, and how many are finished?')
        study = replace(study, total=total, done=done)
    elif not study.subject or corrected != said:
        subject = re.sub(r"^(?:it is |it's |the subject is |subject is |பாடம் |subject )", '', corrected)
        if (not re.fullmatch(r'[\w\u0b80-\u0bff][\w\u0b80-\u0bff &-]{0,59}', subject) or len(subject.split()) > 5
                or re.match(r'(?:yes|ok|yeah|what|how|why|can|show|tell|open|close|add|mark|cancel|remind|stop|i|my|set|play|search|forget|remember|undo|give|list|turn|mute)\b', subject)
                or filing.private_turn(subject, today)):
            return None
        study = replace(study, subject=subject)
    else:
        return None
    if not study.total:
        question = {'ta': f'{study.subject} பாடத்தில் மொத்தம் எத்தனை பகுதிகள்? எத்தனை முடித்தீர்கள்?',
                    'mixed': f'{study.subject} la ethana chapters? Ethana mudichinga?',
                    'en': f'How many chapters are in {study.subject}, and how many have you finished?'}
        return ask(study, question[study.language])
    left = study.total - study.done
    # A count alone does not say which chapters were finished.
    part = f"the remaining {left} chapter{'s' if left != 1 else ''}"
    about = f'{study.subject} exam'
    if not left:
        return words('All chapters finished. You can use the remaining time for revision.',
                     'எல்லாப் பகுதிகளும் முடிந்துவிட்டன. இப்போது மறுபார்வை செய்யலாம்.',
                     'Ella chapters-um mudinjiduchu. Ippo revise pannalaam.'), 'core'
    step = Step('plan', f'Plan my {about}', dict(about=about, day=study.day, parts=[part]))
    reply, route = core.do([step], step.words, check, stages)
    proposal = core.waiting
    if proposal and proposal.get('steps') and proposal['steps'][0].name == 'plan save':
        if study.language == 'ta':
            reply = f'இன்னும் {left} பகுதிகள் உள்ளன. இந்தத் திட்டத்தை உங்கள் பணிகளில் சேர்க்கலாமா?\n\n{reply}'
        elif study.language == 'mixed':
            reply = f'Innum {left} chapters irukku. Plan-a tasks-la add pannalama?\n\n{reply}'
        return ask(study, reply, proposal['steps'][0])
    return reply, route

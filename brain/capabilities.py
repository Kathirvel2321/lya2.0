"""Commands exposed by the native brain. Matchers also drive its help text."""
from dataclasses import dataclass
import re
from security.policy import Session, allowed


@dataclass(frozen=True)
class Capability:
    example: str
    action: str | None = None
    exact: tuple[str, ...] = ()
    prefixes: tuple[str, ...] = ()

    def matches(self, text: str) -> bool:
        return text in self.exact or any(text.startswith(prefix) for prefix in self.prefixes)


COMMANDS = {
    "help": Capability("what can you do", exact=("brain help", "help", "what can you do")),
    "time": Capability("what time is it / date", exact=
                       ("time", "what time is it", "date", "what date is it", "day")),
    "identity": Capability("who am i", exact=("who am i",)),
    "its_me": Capability("lya it's me (face check makes you admin)", "its_me",
                          prefixes=("its me", "it's me", "it is me", "i am back")),
    "registration_data": Capability("show my saved data / show my registration", "memory_read", exact=
                                     ("show my saved data", "show my registration", "show my profiles")),
    "visitor_photos": Capability("enable visitor photos / disable visitor photos", "memory_write",
                                 exact=("enable visitor photos", "disable visitor photos")),
    "visitor_list": Capability("show visitors / show friends and family", "memory_read",
                               exact=("show visitors", "show friends", "show family", "show friends and family")),
    "personalization": Capability("call me <name> / set nickname for <person> to <name>", "memory_write",
                                   prefixes=("call me ", "address me as ", "set nickname for ",
                                             "set greeting for ", "set style for ")),
    "mobile_connect": Capability("connect my phone / disconnect my phone", "mobile_connect", exact=
                                 ("connect my phone", "pair my phone", "disconnect my phone")),
    "status": Capability("brain status", exact=("brain status",)),
    "privacy_on": Capability("private mode", exact=
                             ("private mode", "private mode on", "go private")),
    "privacy_off": Capability("public mode", exact=
                              ("public mode", "private mode off", "go public")),
    "privacy_status": Capability("privacy status", exact=("privacy status",)),
    "stop": Capability("stop / sleep", exact=("stop", "sleep", "cancel", "forget session")),
    "device_status": Capability("device status / battery status", "device_status", exact=
                                ("device status", "battery status", "memory usage", "disk space")),
    "volume": Capability("volume up / volume down / mute volume", "volume", exact=("volume", "mute"),
                         prefixes=("volume ",)),
    "note_save": Capability("remember short label = note (or session / long / until / permanent)",
                            "memory_write", prefixes=("remember ",)),
    "note_correct": Capability("correct label = replacement", "memory_write", prefixes=("correct ",)),
    "note_forget": Capability("forget label", "memory_forget", prefixes=("forget ",)),
    "note_recall": Capability("recall words / show memories / show graph", "memory_read", exact=
                              ("show memories", "show graph"), prefixes=("recall ",)),
    "about_me": Capability("open about me / what do you know about me / use it in chat / don't use it in chat", "memory_read",
                           exact=("about me", "open about me", "what do you know about me")),
    "skills": Capability("what skills do you have", exact=("skills", "what skills do you have")),
    "reminders": Capability("remind me at 6 to call the bank / what are my reminders / cancel my bank reminder", "reminders",
                            exact=("reminders", "what are my reminders"), prefixes=("remind me ",)),
    "core": Capability("several jobs in one sentence, such as: volume down and open calculator / what is left today / "
                       "pick the most urgent task and remind me about it at 7 pm / open chrome and search for ... / what should I do first / "
                       "give me my morning summary / make a plan for my ... exam / how far am I with my ... project", "tasks"),
    "routines": Capability("when I say work mode, open Chrome and mute the volume / work mode / what are my routines / "
                           "add open Notepad to work mode / go back to the old work mode / delete work mode", "tasks"),
    "diary": Capability("what did you do today / why did you do that / undo that / do the same thing you did yesterday / clear your diary", "memory_read"),
    "filing": Capability("I save useful things by myself / undo that / where did you save that / stop saving automatically / where do you keep my data",
                         "memory_write", exact=("undo that", "stop saving automatically", "start saving automatically")),
    "note_link": Capability("link 1 depends_on 2", "memory_write", prefixes=("link ",)),
    "project_memory": Capability("project atlas: remember short label = note / recall words", "memory_read", prefixes=("project ",)),
    "public_archive": Capability("public archive atlas: find words / read document-id revision (requires configured remote archive)", "memory_read", prefixes=("public archive ",)),
    "task_add": Capability("task add <what to do>", "tasks", prefixes=("task add ",)),
    "task_list": Capability("tasks / tasks all", "tasks", exact=("tasks", "tasks all", "show tasks")),
    "task_done": Capability("task done <number>", "tasks", prefixes=("task done ",)),
    "day_plan": Capability("plan my day for 90 minutes assuming 20 minutes per task", "tasks",
                           exact=("plan my day",), prefixes=("plan my day ",)),
    "project_brief": Capability("brief me on project Atlas (with project memory enabled)", "memory_read",
                                prefixes=("brief me on project ",)),
    "project_session": Capability("plan a session for project Atlas for 60 minutes", "memory_read",
                                  prefixes=("plan a session for project ",)),
    "dated_recall": Capability("Obsidian answer Atlas status / Obsidian timeline Atlas decision", "memory_read",
                               prefixes=("obsidian answer ", "obsidian timeline ")),
    "dated_report": Capability("Obsidian snapshot Atlas as of yesterday / What changed in Obsidian for Atlas since 7 days ago?",
                               "memory_read", prefixes=("obsidian snapshot ", "obsidian changes ",
                                                        "what changed in obsidian for ")),
    "council": Capability("council: important question (local model required)", "council",
                          prefixes=("council:",)),
}


def system_power(text: str) -> str | None:
    """Basic power verbs spoken at the owner's own laptop: restart, sleep.
    Recognizes the whole explicit request, never a quoted or negated one.
    Returns the action name for skills.device.system_power, or None."""
    text = " ".join(re.sub(r"[.,!?]", " ", text.casefold()).split())
    prefix = (r"(?:(?:hey )?(?:lya|laya|leya) )?(?:please )?"
              r"(?:(?:can|could|would|will) you )?(?:please )?")
    restart = (rf"(?:{prefix}(?:restart|reboot)(?: (?:the|my|this) (?:laptop|computer|pc|system))?"
               rf"(?: now| right now)?(?: for me)?(?: please)?|restart now)")
    sleep = (rf"(?:{prefix}(?:go to sleep|sleep(?: now)?|take a nap)"
             rf"(?: for me)?(?: please)?|(?:put the (?:laptop|computer|pc) )?to sleep)")
    # A quoted or negated mention must never trigger: build a cheap veto first.
    if re.search(r"(?:n't|not |dont |do not |never |said |quote|tell me about)", text):
        return None
    if re.fullmatch(restart, text):
        return "restart"
    if re.fullmatch(sleep, text):
        return "sleep"
    return None


def volume_action(text: str) -> str | None:
    """Recognize a whole explicit request, never a quoted/negated mention."""
    text = " ".join(re.sub(r"[.,!?]", " ", text.casefold()).split())
    prefix = (r"(?:(?:hey )?(?:lya|laya|leya) )?"
              r"(?:(?:your|the|my) volume (?:is )?(?:so |too )?(?:low|down|high|loud) )?"
              r"(?:please )?(?:(?:can|could|would|will) you )?(?:please )?")
    noun = r"(?:(?:the|my|your|system|device|speaker) )?volume"
    suffix = r"(?: (?:on|in) (?:this|my|the) (?:device|computer|laptop))?(?: for me)?(?: please)?"
    directions = {
        "up": (rf"(?:turn |put |bring )?{noun} (?:up|high|higher|louder)",
               rf"(?:increase|raise) {noun}", rf"turn up {noun}",
               rf"(?:make|set) {noun} (?:high|higher|up|louder)"),
        "down": (rf"(?:turn |put |bring )?{noun} (?:down|low|lower|quieter)",
                 rf"(?:lower|decrease|reduce) {noun}", rf"turn down {noun}",
                 rf"(?:make|set) {noun} (?:low|lower|down|quieter)"),
        "mute": (rf"mute(?: {noun})?", rf"{noun} mute"),
    }
    for action, patterns in directions.items():
        if any(re.fullmatch(prefix + pattern + suffix, text) for pattern in patterns):
            return action
    return None


def matches(name: str, text: str) -> bool:
    return COMMANDS[name].matches(text)


def help_text(*, verified: bool, session: Session) -> str:
    available = [item.example for item in COMMANDS.values()
                 if item.action is None or verified and allowed(session, item.action, phone_approved=True)]
    lines = ["Connected brain commands:", *("• " + item for item in available)]
    if not verified:
        lines.append("Device readings and volume controls require a verified session; personal memory needs a verified admin and approval.")
    elif allowed(session, "memory_read", phone_approved=True):
        lines.append("Personal memory and council requests still require approval; model availability is checked when used.")
    lines.append("Model replies are not automatically saved as facts.")
    return "\n".join(lines)

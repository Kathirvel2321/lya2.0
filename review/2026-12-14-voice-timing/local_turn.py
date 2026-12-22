"""Measure local phone hearing and speech with generated audio, without a device."""
import base64
import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from questions import CASES, ROOT
sys.path.insert(0, str(ROOT))


def millis(start):
    return round((time.perf_counter_ns() - start) / 1e6, 3)


def peak_mib():
    # Windows cumulative peak resident working set including native model allocations.
    class Counters(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD),
                    ("peak", ctypes.c_size_t), ("rest", ctypes.c_size_t * 7)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    get = kernel.K32GetProcessMemoryInfo
    get.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    get.restype = wintypes.BOOL
    info = Counters()
    info.size = ctypes.sizeof(info)
    if not get(kernel.GetCurrentProcess(), ctypes.byref(info), info.size):
        raise ctypes.WinError(ctypes.get_last_error())
    return round(info.peak / 2**20, 2)


def headers_ms(reply, name):
    timing = reply.getheader("Server-Timing", "")
    values = re.findall(r"(?:^|, )" + name + r";dur=(\d+\.\d{3})(?=, |$)", timing)
    if len(values) != 1:
        raise ValueError("Missing server timing.")
    return float(values[0])


def normalized(text):
    return re.findall(r"[a-z0-9']+", text.casefold())


def classify(words, question=CASES[0][0]):
    """Keep the exact score separate from the one spelling variant under study."""
    if words == normalized(question):
        return "exact"
    if words == normalized(question.replace("color", "colour")):
        return "alternate_spelling"
    return "other" if words else "uncertain"


def edit_count(expected, observed):
    """Word edit distance without retaining any transcript in the report."""
    previous = list(range(len(expected) + 1))
    for i, word in enumerate(observed, 1):
        row = [i]
        for j, reference in enumerate(expected, 1):
            row.append(min(previous[j] + 1, row[-1] + 1, previous[j - 1] + (word != reference)))
        previous = row
    return previous[-1]


def measure(check, token, index, mode, source, number):
    from test_mobile import COOKIE, ORIGIN
    from voice_packets import read_voice, read_buffered

    question, answer = CASES[index]
    asr_id, chat_id = f"{number*2:032x}", f"{number*2+1:032x}"
    headers = {"Host": ORIGIN.split("://")[1], "Origin": ORIGIN, "Cookie": COOKIE + "=" + token}
    port = check.http.server_port
    def connection():
        return http.client.HTTPConnection("127.0.0.1", port, timeout=60)

    row = dict(case=index, mode=mode, input_ms=round((len(source) - 44) / 32, 3))
    start = time.perf_counter_ns()
    cpu = time.process_time_ns()
    link = connection()
    try:
        link.request("POST", "/transcribe", source,
                     headers | {"Content-Type": "audio/wav", "X-LYA-Request": asr_id})
        with link.getresponse() as reply:
            if reply.status != 200:
                raise ValueError("Transcription request failed.")
            result = json.loads(reply.read(32001))
            row.update(asr_ms=headers_ms(reply, "asr"), transcript_ms=millis(start))
    finally:
        link.close()
    if result.get("id") != asr_id or type(result.get("text")) is not str:
        raise ValueError("Unexpected transcription packet.")
    expected, observed = normalized(question), normalized(result["text"])
    row.update(match=classify(observed, question), reference_words=len(expected), heard_words=len(observed),
               word_errors=edit_count(expected, observed))
    if row["word_errors"]:
        # Do not send a mistaken transcript or count an incorrect response as a fast one.
        return {**row, "failed": "unrecognized" if result["text"] else "uncertain"}

    payload = json.dumps(dict(id=chat_id, text=result["text"], spoken=True))
    stream = mode == "stream"
    mime = "application/x-ndjson" if stream else "application/json"
    check.app.infer = lambda messages, cancelled: answer
    link = connection()
    try:
        post = time.perf_counter_ns()
        link.request("POST", "/chat", payload, headers | {"Content-Type": "application/json", "Accept": mime})
        with link.getresponse() as reply:
            reader = read_voice if stream else read_buffered
            metrics = reader(reply, chat_id, answer, lambda: millis(post))
            row.update(metrics, stub_ms=headers_ms(reply, "inference"))
            row["turn_to_audio_ms"] = round((post - start) / 1e6 + row["first_audio_ms"], 3)
            row["turn_to_eof_ms"] = round((post - start) / 1e6 + row["total_ms"], 3)
            row["process_cpu_ms"] = round((time.process_time_ns() - cpu) / 1e6, 3)
            row["peak_mib"] = peak_mib()
            return row
    finally:
        link.close()


def run(order, repeats):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("LYA_WHISPER_MODEL", None)
    start = time.perf_counter_ns()
    from audio import local_whisper
    from cloud import mobile_local
    from test_mobile_timing import TimingChecks
    imports = millis(start)
    # Mirror the phone startup order. Never run the real application entry point.
    start = time.perf_counter_ns()
    local_whisper.load(str(local_whisper.DEFAULT_MODEL))
    load_asr = millis(start)
    start = time.perf_counter_ns()
    mobile_local.load_voice(mobile_local.VOICE_MODEL)
    preloaded = dict(imports_ms=imports, load_asr_ms=load_asr, load_tts_ms=millis(start), peak_mib=peak_mib())
    inputs = [base64.b64decode(x, validate=True) for x in json.loads(sys.stdin.buffer.read(2**21))]
    if len(inputs) != len(CASES):
        raise ValueError("Missing synthetic input.")
    check = TimingChecks()
    rows = []
    try:
        check.setUp()
        check.app.laptop_hosted = True
        check.app.transcriber = mobile_local.transcribe
        check.app.stream_speaker = mobile_local.stream_speech
        check.app.speaker = mobile_local.speak
        token = check.start_http()
        modes = ("stream", "buffered")
        # First request uses the same two-sentence case for both fresh processes.
        sequence = [(1, modes[order])]
        for cycle in range(repeats):
            for index in range(len(CASES)):
                first = (order + cycle + index) % 2
                sequence.extend((index, modes[k]) for k in (first, 1 - first))
        for number, (index, mode) in enumerate(sequence):
            row = measure(check, token, index, mode, inputs[index], number)
            rows.append(row)
    finally:
        check.doCleanups()
    return dict(preloaded=preloaded, first=rows[0], warm=rows[1:])


if __name__ == "__main__":
    order, repeats = map(int, sys.argv[1:])
    if order not in (0, 1) or repeats not in (1, 2, 3):
        raise SystemExit("Invalid benchmark options.")
    print(json.dumps(run(order, repeats)))

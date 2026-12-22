"""Fixed English garden questions. Inputs and output speech stay in memory."""
import base64
import io
import json
from pathlib import Path
import sys
import wave

ROOT = Path(__file__).resolve().parents[2]
CASES = (
    ("What color are the garden pots?", "The garden pots are green."),
    ("How can I keep the soil moist?", "Water the soil slowly. Add a thin layer of mulch."),
    ("What tools do I need for planting?",
     "Use a small shovel and a watering can. Bring a pair of gloves. Keep the tools clean and dry."),
)


def make_inputs(cases=CASES):
    """Use another installed voice for the test questions in this process only."""
    import numpy as np
    from scipy.signal import resample_poly

    sys.path.insert(0, str(ROOT))
    from cloud.mobile_tts import pcm_chunks

    model = ROOT / "models/voice/en_US-ljspeech-medium.onnx"
    result = []
    for question, _ in cases:
        raw = b"".join(pcm_chunks(question, model=model))
        samples = np.frombuffer(raw, dtype="<i2").astype(np.float64)
        pcm = resample_poly(samples, 320, 441).round().clip(-32768, 32767).astype("<i2")
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as writer:
            writer.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
            writer.writeframes(pcm.tobytes())
        result.append(base64.b64encode(buffer.getvalue()).decode("ascii"))
    return json.dumps(result).encode("ascii")

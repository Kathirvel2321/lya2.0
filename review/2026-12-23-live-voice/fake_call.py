"""Serve the real page against a synthetic voice provider for check.cjs."""
import asyncio
import base64
import json
from pathlib import Path
import sys
import threading

import numpy as np
from websockets.asyncio.server import serve

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cloud.live_voice import create_server


def say(event, **values):
    print(json.dumps({'event': event, **values}), flush=True)


async def provider(socket):
    say('setup', message=json.loads(await socket.recv()))

    async def send(**content):
        await socket.send(json.dumps({'serverContent': content}).encode())  # Binary, like Google.

    await socket.send(b'{"setupComplete": {}}')
    heard, loud = 0, 0
    async for raw in socket:
        audio = json.loads(raw)['realtimeInput']['audio']
        samples = np.frombuffer(base64.b64decode(audio['data']), np.int16)
        heard += len(samples)
        loud = max(loud, int(np.abs(samples.astype(int)).max()))
        if heard == 16000:
            say('heard', loud=loud, rate=audio['mimeType'], block=len(samples))
            await send(inputTranscription={'text': 'Can you '})
            await send(inputTranscription={'text': 'hear me?'})
            tone = (np.sin(np.arange(24000 * 5) / 12) * 6000).astype('<i2').tobytes()
            await send(modelTurn={'parts': [{'inlineData': {
                'mimeType': 'audio/pcm;rate=24000', 'data': base64.b64encode(tone).decode()}}]})
            await send(outputTranscription={'text': 'Yes, I can <b>hear</b> you.'})
        if heard == 32000:
            await send(interrupted=True)
            await send(turnComplete=True)
            say('interrupted')
        if heard == 48000:
            await send(inputTranscription={'text': 'Second turn'})
            await socket.close(1011, 'Resource exhausted: synthetic quota')
            return


async def main():
    async with serve(provider, '127.0.0.1', 0) as sockets:
        url = f'ws://127.0.0.1:{sockets.sockets[0].getsockname()[1]}/live'
        page = create_server('synthetic', lambda key: 'auth_tokens/synthetic', url)
        threading.Thread(target=page.serve_forever, daemon=True).start()
        say('ready', address=f'http://127.0.0.1:{page.server_port}')
        await asyncio.Future()


asyncio.run(main())

"""Free live voice conversation with LYA in a browser window on this laptop.

Google's Gemini Live model listens and speaks over one connection, so nothing
heavy runs here. The API key stays in this process. The page receives only a
single-use token whose model, voice and instructions are already fixed.
"""
import argparse
import getpass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.body import Body, parts
from security import provider_credentials

KEY_NAME = 'GEMINI_API_KEY'
MODEL = 'gemini-4-live'  # Listed with free input and output when the project has no billing.
VOICE = 'Kore'
HOST = 'generativelanguage.googleapis.com'
TOKEN_URL = f'https://{HOST}/v1alpha/auth_tokens'
SOCKET_URL = (f'wss://{HOST}/ws/google.ai.generativelanguage.v1alpha.'
              'GenerativeService.BidiGenerateContentConstrained')
ASSETS = {'/': ('live_voice.html', 'text/html; charset=utf-8'),
          '/live_voice.js': ('live_voice.js', 'text/javascript; charset=utf-8'),
          '/live_voice_mic.js': ('live_voice_mic.js', 'text/javascript; charset=utf-8')}


class LiveVoiceError(RuntimeError):
    """A message that is safe to show on the page."""


def instructions():
    body = Body(place='laptop', heard=True, speaks=True, ears=True, voice=True)
    return ('You are LYA, one assistant made of connected parts, in a live voice conversation. '
            'These parts are yours, in your own words:\n- ' + '\n- '.join(parts(body)) + '\n'
            'You hear the person directly and answer in your own voice. Sound warm, natural and direct.\n'
            'Use short sentences and everyday words. A greeting needs only a brief reply.\n'
            'Reply in the language the person uses. If they mix Tamil and English, mix them the same way.\n'
            'A short pause can be part of a thought. When the person interrupts or corrects you, answer what they just said.\n'
            'If you missed important words, ask one short question.\n'
            'In this call you cannot open apps, see, search the web or reach saved notes. Say so if asked, and never '
            'claim to have done it. If someone asks what you are, be honest that you are an AI.')


def setup():
    return {
        'model': 'models/' + MODEL,
        'generationConfig': {
            'responseModalities': ['AUDIO'],
            'speechConfig': {'voiceConfig': {'prebuiltVoiceConfig': {'voiceName': VOICE}}}},
        'systemInstruction': {'parts': [{'text': instructions()}]},
        # Wait through a natural pause so a question is not cut short.
        'realtimeInputConfig': {'automaticActivityDetection': {
            'endOfSpeechSensitivity': 'END_SENSITIVITY_LOW', 'silenceDurationMs': 800}},
        'inputAudioTranscription': {}, 'outputAudioTranscription': {},
        # Keep a long conversation inside the free tokens-per-minute limit.
        'contextWindowCompression': {'triggerTokens': '16000', 'slidingWindow': {'targetTokens': '8000'}},
    }


def create_token(key, open_url=urllib.request.urlopen):
    request = urllib.request.Request(
        TOKEN_URL, method='POST',
        data=json.dumps({'uses': 1, 'bidiGenerateContentSetup': setup()}).encode(),
        headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
    try:
        with open_url(request, timeout=15) as response:
            name = json.loads(response.read(65536)).get('name')
    except urllib.error.HTTPError as error:
        detail = error.read(65536).decode('utf-8', 'replace')
        if 'API_KEY_INVALID' in detail or error.code in (401, 403):
            raise LiveVoiceError('Google did not accept the Gemini key. Restart with --forget-key and paste a new one.') from None
        if error.code == 429:
            raise LiveVoiceError('The free limit is used up for now. Wait a minute and try again.') from None
        raise LiveVoiceError(f'Google refused the call (HTTP {error.code}).') from None
    except (OSError, ValueError):
        raise LiveVoiceError('Could not reach Google. Check the internet connection.') from None
    if not isinstance(name, str) or not name.startswith('auth_tokens/'):
        raise LiveVoiceError('Google returned an unexpected answer.')
    return name


def create_server(key, token=create_token, socket_url=SOCKET_URL):
    policy = ("default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; connect-src 'self' "
              + '/'.join(socket_url.split('/')[:3]))

    class Handler(BaseHTTPRequestHandler):
        timeout = 20

        def log_message(self, *args):
            pass

        def reply(self, status, content_type, body):
            self.send_response(status)
            for name, value in (('Content-Type', content_type), ('Content-Length', str(len(body))),
                                ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                                ('Content-Security-Policy', policy), ('Referrer-Policy', 'no-referrer'),
                                ('Permissions-Policy', 'microphone=(self), camera=()')):
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def reply_json(self, status, value):
            self.reply(status, 'application/json', json.dumps(value).encode())

        def local(self):
            """Refuse other hostnames, so a website cannot reach this server by DNS rebinding."""
            if self.headers.get('Host') == f'127.0.0.1:{self.server.server_port}':
                return True
            self.reply_json(403, {'error': 'Open the address printed by the launcher.'})
            return False

        def do_GET(self):
            if not self.local():
                return
            if self.path not in ASSETS:
                return self.reply_json(404, {'error': 'Page not found.'})
            name, content_type = ASSETS[self.path]
            self.reply(200, content_type, Path(__file__).with_name(name).read_bytes())

        def do_POST(self):
            if not self.local():
                return
            if self.path != '/call':
                return self.reply_json(404, {'error': 'Page not found.'})
            if self.headers.get('Origin') != f'http://127.0.0.1:{self.server.server_port}':
                return self.reply_json(403, {'error': 'Open the live voice page to start.'})
            try:
                name = token(key)
            except LiveVoiceError as error:
                return self.reply_json(502, {'error': str(error)})
            self.reply_json(201, {'url': socket_url + '?access_token=' + name,
                                  'setup': {'model': 'models/' + MODEL}})

    return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


def find_key():
    key = os.environ.get(KEY_NAME, '').strip() or provider_credentials.read(KEY_NAME).strip()
    if key:
        return key
    key = getpass.getpass('Paste your free Gemini API key (hidden), then press Enter: ').strip()
    if key and input('Save it in Windows Credential Manager for next time? [y/N] ').strip().lower() == 'y':
        try:
            provider_credentials.write(KEY_NAME, key)
        except Exception:
            print('It could not be saved. It will be used for this session only.')
    return key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--forget-key', action='store_true', help='Remove the saved Gemini key first.')
    parser.add_argument('--no-browser', action='store_true', help='Print the address without opening it.')
    args = parser.parse_args()
    if args.forget_key:
        try:
            provider_credentials.remove(KEY_NAME)
        except Exception:
            print('The saved key could not be removed.')
            return 1
    key = find_key()
    if not key:
        print('No key was entered.')
        return 1
    server = create_server(key)
    address = f'http://127.0.0.1:{server.server_port}'
    print(f'LYA live voice: {address}\nKeep this window open during the call. Press Ctrl+C to stop.')
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

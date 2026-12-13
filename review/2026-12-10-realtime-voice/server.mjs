import { randomBytes, timingSafeEqual } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';

const assets = new Map([
  ['/', ['text/html; charset=utf-8', readFileSync(new URL('index.html', import.meta.url))]],
  ['/voice.js', ['text/javascript; charset=utf-8', readFileSync(new URL('voice.js', import.meta.url))]],
]);
const maxOfferBytes = 65_536;
const instructions = [
  'You are Lya in a casual voice conversation. Sound warm and direct.',
  'Reply in natural spoken Tamil when the user speaks Tamil. Match their mix of Tamil and English.',
  'Use short sentences and everyday words. Brief greetings and acknowledgements need brief replies.',
  'A short pause can be part of a thought. Let the user finish before answering.',
  'When the user interrupts or corrects you, respond to what they just said.',
  'If you missed important words, ask a short clarifying question.',
  'Handle casual conversation yourself. You have no tools or access to LYA data or devices.',
].join(' ');

export function createVoiceServer(apiKey, request = fetch, phoneOrigin) {
  const phone = phoneOrigin && new URL(phoneOrigin);
  if (phone && (phone.origin !== phoneOrigin || phone.protocol !== 'https:' ||
      !phone.hostname.endsWith('.ts.net') || phone.port !== '9443')) {
    throw new Error('Use the laptop’s private Tailscale HTTPS origin on port 9443.');
  }
  const ticket = phone && randomBytes(24).toString('base64url');
  let creating = false;
  const server = createServer(async (req, res) => {
    function send(status, contentType, body) {
      res.writeHead(status, {
        'Content-Type': contentType,
        'Cache-Control': 'no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        'Permissions-Policy': 'microphone=(self), camera=()',
        'Referrer-Policy': 'no-referrer',
      }).end(body);
    }
    const fail = (status, message) => send(status, 'application/json', JSON.stringify({ error: message }));
    const host = `127.0.0.1:${server.address().port}`;
    if (req.headers.host !== host && (!phone || req.headers.host !== phone.host)) {
      return fail(403, 'Open the address printed by the launcher.');
    }
    const asset = assets.get(req.url);
    if (req.method === 'GET' && asset) return send(200, ...asset);
    if (req.method !== 'POST' || req.url !== '/session') return fail(404, 'Page not found.');
    if (req.headers.origin !== (phoneOrigin || `http://${host}`)) return fail(403, 'Open the voice trial page to start.');
    if (ticket) {
      const supplied = Buffer.from(req.headers['x-lya-trial'] ?? '');
      if (supplied.length !== ticket.length || !timingSafeEqual(supplied, Buffer.from(ticket))) {
        return fail(403, 'Open the current private trial link.');
      }
    }
    if (req.headers['content-type'] !== 'application/json') return fail(415, 'Expected a JSON offer.');
    const size = Number(req.headers['content-length']);
    if (!Number.isInteger(size) || size < 1 || size > maxOfferBytes) return fail(400, 'Invalid offer size.');

    let sdp;
    try {
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      ({ sdp } = JSON.parse(Buffer.concat(chunks)));
      if (typeof sdp !== 'string' || !sdp.startsWith('v=0\r\n')) throw new Error('Invalid offer');
    } catch {
      return fail(400, 'Invalid WebRTC offer.');
    }

    if (creating) return fail(409, 'A voice connection is already starting.');
    creating = true;
    const abort = new AbortController();
    res.once('close', () => abort.abort());
    try {
      const response = await request('https://api.openai.com/v1/live/sessions', {
        method: 'POST',
        redirect: 'error',
        headers: { Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
        signal: AbortSignal.any([abort.signal, AbortSignal.timeout(15_000)]),
        body: JSON.stringify({
          session: {
            model: 'gpt-live-1.1', instructions, store: false,
            wake_policy: { type: 'speech' },
            client: { data_channel: { allowed_client_events: ['session.close'] } },
          },
          transport: { type: 'webrtc', sdp },
        }),
      });
      if (!response.ok) return fail(502, `Voice provider refused the call (HTTP ${response.status}).`);
      const { transport } = await response.json();
      if (transport?.type !== 'webrtc' || typeof transport.sdp !== 'string' || !transport.sdp) {
        return fail(502, 'Voice provider returned an invalid answer.');
      }
      return send(201, 'application/json', JSON.stringify({ sdp: transport.sdp }));
    } catch {
      if (!res.destroyed) return fail(502, 'Could not reach the voice provider.');
    } finally {
      creating = false;
    }
  });
  server.setTimeout(20_000);
  if (phone) server.phoneLink = `${phoneOrigin}/#${ticket}`;
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const apiKey = process.env.OPENAI_API_KEY?.trim();
  if (!process.argv.includes('--allow-cloud-audio') || !apiKey) {
    console.error('Set an OpenAI project key in this process and pass --allow-cloud-audio. Calls may incur charges.');
    process.exitCode = 1;
  } else {
    try {
      const phoneOrigin = process.argv.find(arg => arg.startsWith('--phone-origin='))?.slice('--phone-origin='.length);
      const server = createVoiceServer(apiKey, fetch, phoneOrigin);
      server.listen(0, '127.0.0.1', () => {
        const address = `http://127.0.0.1:${server.address().port}`;
        if (server.phoneLink) {
          console.log(`Run in an Administrator terminal: tailscale serve --https=9443 ${address}`);
          console.log(`Private iPhone link: ${server.phoneLink}`);
        } else {
          console.log(`Open ${address}`);
        }
      });
    } catch (error) {
      console.error(error.message);
      process.exitCode = 1;
    }
  }
}

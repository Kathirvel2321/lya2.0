// Run by loopback.py with only disposable session details on standard input.
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import {retry} from './handlers.mjs';

const {port, cookie} = JSON.parse(fs.readFileSync(0, 'utf8'));
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535);
const statuses = [];
function send(path, options) {
  assert.ok(['/stop', '/chat'].includes(path));
  return new Promise((resolve, reject) => {
    const req = http.request({hostname: '127.0.0.1', port, method: 'POST', path, agent: false,
      headers: {...options.headers, Host: 'lya.synthetic.ts.net', Origin: 'https://lya.synthetic.ts.net',
        Cookie: cookie, 'Content-Length': Buffer.byteLength(options.body)}}, res => {
      let raw = '';
      res.setEncoding('utf8');
      res.on('data', part => {raw += part;});
      res.on('error', reject);
      res.on('end', () => {
        const status = res.statusCode;
        statuses.push([path, status]);
        resolve({status, ok: status === 200, json: async () => JSON.parse(raw)});
      });
    });
    req.setTimeout(4000, () => req.destroy(new Error('Loopback timed out.')));
    req.on('error', reject);
    req.end(options.body);
  });
}

const ui = await retry(undefined, send);
console.log(JSON.stringify({statuses, ui}));

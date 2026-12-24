// Real Chromium audio path with a fake microphone and synthetic voice provider.
// Run: node check.cjs <python with numpy and websockets> [screenshot.png]
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const path = require('node:path');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

(async () => {
  const provider = spawn(process.argv[2], [path.join(__dirname, 'fake_call.py')], { stdio: ['ignore', 'pipe', 'inherit'] });
  const events = {};
  const waiting = {};
  createInterface({ input: provider.stdout }).on('line', line => {
    const value = JSON.parse(line);
    events[value.event] = value;
    waiting[value.event]?.(value);
  });
  const seen = name => events[name] ?? new Promise(resolve => { waiting[name] = resolve; });
  const guard = setTimeout(() => { console.error('Timed out', events); provider.kill(); process.exit(1); }, 40_000);
  const browser = await chromium.launch({ args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] });
  try {
    const { address } = await seen('ready');
    const page = await browser.newPage({ viewport: { width: 760, height: 620 }, deviceScaleFactor: 2 });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => { if (message.type() === 'error' && !message.text().includes('favicon') && !message.text().includes('404')) errors.push(message.text()); });
    const status = text => page.waitForFunction(value => document.querySelector('#status').textContent.includes(value), text);
    await page.goto(address);
    await page.click('#start');
    assert.equal((await seen('setup')).message.setup.model, 'models/gemini-4-live');
    const heard = await seen('heard');
    assert.equal(heard.rate, 'audio/pcm;rate=16000');
    assert.equal(heard.block, 640);
    assert.ok(heard.loud > 500, 'microphone audio reached the provider');
    await status('LYA is speaking');
    if (process.argv[3]) await page.screenshot({ path: process.argv[3] });
    await seen('interrupted');
    await status('Listening'); // Five seconds of speech stopped after about one.
    await status('free limit');
    assert.deepEqual(await page.locator('#words p').allTextContents(),
      ['You: Can you hear me?', 'LYA: Yes, I can <b>hear</b> you.', 'You: Second turn']);
    assert.ok(await page.locator('#start').isEnabled());

    await page.click('#start'); // A new call works, and End call releases it.
    await status('Listening');
    await page.click('#stop');
    await status('Call ended');
    assert.deepEqual(errors, []);
    console.log('live voice browser check passed');
  } finally {
    clearTimeout(guard);
    await browser.close();
    provider.kill();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });

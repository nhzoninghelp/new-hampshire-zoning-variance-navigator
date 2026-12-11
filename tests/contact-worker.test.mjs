// Tests for the contact form Worker. Run: node --test tests/
// Invented data only.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { handle, parseForm, buildMime, HOST, MAX_MESSAGE } from '../contact-worker/handler.js';

const URL_OK = `https://${HOST}/api/contact`;
const env = { TURNSTILE_SECRET: 'test-secret', CONTACT_TO: 'inbox@example.com', EMAIL: null };

function fields(over = {}) {
  const f = new FormData();
  const base = { topic: 'question', message: 'Hello there', reply: 'someone@example.org', website: '', 'cf-turnstile-response': 'tok' };
  for (const [k, v] of Object.entries({ ...base, ...over })) if (v !== undefined) f.set(k, v);
  return f;
}

function setup({ turnstile = { success: true, hostname: HOST, action: 'contact' }, sendFails = false } = {}) {
  const sent = [];
  const calls = [];
  const e = {
    ...env,
    EMAIL: { async send(m) { if (sendFails) throw new Error('fail'); sent.push(m); } },
  };
  const deps = {
    fetch: async (url, init) => { calls.push({ url, init }); return new Response(JSON.stringify(turnstile), { status: 200 }); },
    makeMessage: (from, to, raw) => ({ from, to, raw }),
    now: () => new Date('2026-01-02T03:04:05Z'),
    uuid: () => 'id-1',
  };
  return { e, deps, sent, calls };
}

const post = (form, url = URL_OK, headers = {}) => new Request(url, { method: 'POST', body: form, headers });

test('valid message is sent and redirects to the sent page', async () => {
  const { e, deps, sent, calls } = setup();
  const r = await handle(post(fields()), e, deps);
  assert.equal(r.status, 303);
  assert.equal(r.headers.get('location'), `https://${HOST}/contact-sent`);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].from, 'contact-form@nhzoninghelp.com');
  assert.equal(sent[0].to, 'inbox@example.com');
  assert.match(sent[0].raw, /Reply-To: <someone@example.org>/);
  assert.equal(calls.length, 1);
});

test('other paths and hosts are 404, GET is 405', async () => {
  const { e, deps } = setup();
  assert.equal((await handle(post(fields(), `https://${HOST}/api/other`), e, deps)).status, 404);
  assert.equal((await handle(post(fields(), 'https://example.com/api/contact'), e, deps)).status, 404);
  assert.equal((await handle(new Request(URL_OK), e, deps)).status, 405);
});

test('the hidden field makes a quiet fake success with nothing sent', async () => {
  const { e, deps, sent, calls } = setup();
  const r = await handle(post(fields({ website: 'spam' })), e, deps);
  assert.equal(r.headers.get('location'), `https://${HOST}/contact-sent`);
  assert.equal(sent.length, 0);
  assert.equal(calls.length, 0);
});

test('invalid input goes to the error page', async () => {
  for (const over of [{ topic: 'nope' }, { topic: 'constructor' }, { message: '  ' }, { message: 'x'.repeat(MAX_MESSAGE + 1) }, { reply: 'not an address' }, { reply: 'a@b.c\r\nBcc: x@y.z' }, { 'cf-turnstile-response': '' }]) {
    const { e, deps, sent } = setup();
    const r = await handle(post(fields(over)), e, deps);
    assert.equal(r.headers.get('location'), `https://${HOST}/contact-error`, JSON.stringify(over));
    assert.equal(sent.length, 0);
  }
});

test('Turnstile must pass for this host and action', async () => {
  for (const t of [{ success: false }, { success: true, hostname: 'example.com', action: 'contact' }, { success: true, hostname: HOST, action: 'other' }]) {
    const { e, deps, sent } = setup({ turnstile: t });
    const r = await handle(post(fields()), e, deps);
    assert.equal(r.headers.get('location'), `https://${HOST}/contact-error`);
    assert.equal(sent.length, 0);
  }
});

test('missing secrets, wrong content type, big body and send failure give the error page', async () => {
  const { deps } = setup();
  const { e } = setup();
  const r1 = await handle(post(fields()), { ...e, CONTACT_TO: '' }, deps);
  assert.equal(r1.headers.get('location'), `https://${HOST}/contact-error`);
  const r2 = await handle(new Request(URL_OK, { method: 'POST', body: '{}', headers: { 'content-type': 'application/json' } }), e, deps);
  assert.equal(r2.headers.get('location'), `https://${HOST}/contact-error`);
  const r3 = await handle(post(fields(), URL_OK, { 'content-length': '999999' }), e, deps);
  assert.equal(r3.headers.get('location'), `https://${HOST}/contact-error`);
  const s = setup({ sendFails: true });
  const r4 = await handle(post(fields()), s.e, s.deps);
  assert.equal(r4.headers.get('location'), `https://${HOST}/contact-error`);
});

test('the MIME message has no header injection and a base64 body', () => {
  const form = parseForm(fields({ message: 'Line one\nSubject: injected' }));
  const { raw, subject } = buildMime(form, 'inbox@example.com', new Date('2026-01-02T03:04:05Z'), 'id-1');
  assert.equal(subject, '[nhzoninghelp] Question (contact form)');
  const headers = raw.split('\r\n\r\n')[0];
  assert.doesNotMatch(headers, /injected/);
  assert.match(headers, /Content-Transfer-Encoding: base64/);
});

test('a long message in any language is accepted; a huge body without a length header is not', async () => {
  const a = setup();
  const r = await handle(post(fields({ message: 'é'.repeat(MAX_MESSAGE) })), a.e, a.deps);
  assert.equal(r.headers.get('location'), `https://${HOST}/contact-sent`);
  assert.equal(a.sent.length, 1);
  const b = setup();
  const body = new URLSearchParams({ topic: 'question', message: 'x'.repeat(200_000), 'cf-turnstile-response': 'tok' }).toString();
  const big = new Request(URL_OK, { method: 'POST', body, headers: { 'content-type': 'application/x-www-form-urlencoded' } });
  const r2 = await handle(big, b.e, b.deps);
  assert.equal(r2.headers.get('location'), `https://${HOST}/contact-error`);
  assert.equal(b.calls.length, 0);
});

test('reply addresses with control or non-ASCII characters are refused', async () => {
  for (const reply of ['a\u0000b@example.org', 'é@example.org', 'a@b', 'a..b@example.org']) {
    const { e, deps, sent } = setup();
    const r = await handle(post(fields({ reply })), e, deps);
    assert.equal(r.headers.get('location'), `https://${HOST}/contact-error`, JSON.stringify(reply));
    assert.equal(sent.length, 0);
  }
});

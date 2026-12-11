// Contact form handler for nhzoninghelp.com (a Cloudflare Worker on the route
// nhzoninghelp.com/api/contact). Flow: POST form -> checks -> Turnstile siteverify ->
// e-mail to the project's verified inbox through Email Routing -> 303 redirect.
// Nothing is stored and nothing is logged.
//
// Bindings, set in the Cloudflare dashboard (not in this repository):
//   EMAIL             send_email binding
//   TURNSTILE_SECRET  secret: the Turnstile widget's secret key
//   CONTACT_TO        secret: the verified inbox that receives the messages
//
// The handler takes its Workers-only pieces through `deps`, so it can be tested in Node
// (see tests/contact-worker.test.mjs). index.js is the Worker entry point.

export const HOST = 'nhzoninghelp.com';
export const SENDER = 'contact-form@nhzoninghelp.com';
export const SENT_PAGE = '/contact-sent';
export const ERROR_PAGE = '/contact-error';
export const MAX_BODY_BYTES = 64_000;
export const MAX_MESSAGE = 5000;

export const TOPICS = {
  question: 'Question',
  correction: 'Correction',
  thanks: 'Thank you',
  other: 'Message',
};

// Printable ASCII only, without the characters that have a meaning in a mail header.
const EMAIL_RE =
  /^[!#-'*+\-/-9=?A-Z^-~]+(\.[!#-'*+\-/-9=?A-Z^-~]+)*@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

/** Validates the submitted fields. Returns the form, 'bot' for the hidden trap, or 'invalid'. */
export function parseForm(form) {
  const get = (k) => {
    const v = form.get(k);
    return typeof v === 'string' ? v : '';
  };
  if (get('website').trim() !== '') return 'bot';
  const topic = get('topic');
  const message = get('message').replace(/\r\n?/g, '\n').trim();
  const reply = get('reply').trim();
  const token = get('cf-turnstile-response');
  if (!Object.hasOwn(TOPICS, topic)) return 'invalid';
  if (message.length === 0 || message.length > MAX_MESSAGE) return 'invalid';
  if (reply !== '' && (reply.length > 254 || !EMAIL_RE.test(reply))) return 'invalid';
  if (token === '' || token.length > 4096) return 'invalid';
  return { topic, message, reply: reply === '' ? null : reply, token };
}

/** Asks Turnstile whether the token is valid for this site and this form. */
export async function verifyTurnstile(doFetch, secret, token, ip) {
  const body = new FormData();
  body.set('secret', secret);
  body.set('response', token);
  if (ip) body.set('remoteip', ip);
  try {
    const res = await doFetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', {
      method: 'POST',
      body,
    });
    if (!res.ok) return false;
    const out = await res.json();
    return out.success === true && out.hostname === HOST && out.action === 'contact';
  } catch {
    return false;
  }
}

const base64 = (text) => {
  const bytes = new TextEncoder().encode(text);
  let bin = '';
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
};

/** Builds a plain-text MIME message. Header values come only from fixed text or validated input. */
export function buildMime(form, to, date, id) {
  const subject = `[nhzoninghelp] ${TOPICS[form.topic]} (contact form)`;
  const body = `${form.message}\n\n--\nTopic: ${TOPICS[form.topic]}\nReply to: ${form.reply ?? '(no address given)'}\nSent through the contact form on ${HOST}.\n`;
  const lines = [
    `From: nhzoninghelp contact form <${SENDER}>`,
    `To: <${to}>`,
    ...(form.reply ? [`Reply-To: <${form.reply}>`] : []),
    `Subject: ${subject}`,
    `Message-ID: <${id}@${HOST}>`,
    `Date: ${date.toUTCString().replace('GMT', '+0000')}`,
    'MIME-Version: 1.0',
    'Content-Type: text/plain; charset=utf-8',
    'Content-Transfer-Encoding: base64',
    '',
    ...(base64(body).match(/.{1,76}/g) ?? []),
    '',
  ];
  return { subject, raw: lines.join('\r\n') };
}

export async function handle(request, env, deps) {
  const url = new URL(request.url);
  if (url.pathname !== '/api/contact' || url.hostname !== HOST) {
    return new Response('Not found', { status: 404 });
  }
  const redirect = (path) =>
    new Response(null, { status: 303, headers: { Location: `https://${HOST}${path}` } });
  if (request.method !== 'POST') {
    return new Response('Method not allowed', { status: 405, headers: { Allow: 'POST' } });
  }
  const type = request.headers.get('content-type') ?? '';
  if (!/^(application\/x-www-form-urlencoded|multipart\/form-data)/i.test(type)) {
    return redirect(ERROR_PAGE);
  }
  const length = Number(request.headers.get('content-length') ?? '0');
  if (length > MAX_BODY_BYTES) return redirect(ERROR_PAGE);

  let form;
  try {
    // The Content-Length header can be missing or wrong: measure the body itself.
    const body = await request.arrayBuffer();
    if (body.byteLength > MAX_BODY_BYTES) return redirect(ERROR_PAGE);
    form = await new Response(body, { headers: { 'content-type': type } }).formData();
  } catch {
    return redirect(ERROR_PAGE);
  }
  const parsed = parseForm(form);
  if (parsed === 'bot') return redirect(SENT_PAGE); // say nothing useful to bots
  if (parsed === 'invalid') return redirect(ERROR_PAGE);

  if (!env.TURNSTILE_SECRET || !env.CONTACT_TO) return redirect(ERROR_PAGE);
  const ok = await verifyTurnstile(
    deps.fetch,
    env.TURNSTILE_SECRET,
    parsed.token,
    request.headers.get('cf-connecting-ip'),
  );
  if (!ok) return redirect(ERROR_PAGE);

  const { raw } = buildMime(
    parsed,
    env.CONTACT_TO,
    deps.now?.() ?? new Date(),
    deps.uuid?.() ?? crypto.randomUUID(),
  );
  try {
    await env.EMAIL.send(deps.makeMessage(SENDER, env.CONTACT_TO, raw));
  } catch {
    return redirect(ERROR_PAGE);
  }
  return redirect(SENT_PAGE);
}

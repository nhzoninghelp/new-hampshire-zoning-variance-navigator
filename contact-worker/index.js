// Worker entry point for the nhzoninghelp.com contact form; the logic is in handler.js.
import { EmailMessage } from 'cloudflare:email';
import { handle } from './handler.js';

export default {
  fetch(request, env) {
    return handle(request, env, {
      fetch: (input, init) => fetch(input, init),
      makeMessage: (from, to, raw) => new EmailMessage(from, to, raw),
    });
  },
};

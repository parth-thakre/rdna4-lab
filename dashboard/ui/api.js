// Browser boundary. A native shell can replace the transport and system actions here.
export const phone = document.documentElement.dataset.runtime === 'phone';
const sessionKey = 'exl3:session';
let token;
let launch = 0;
try { localStorage.removeItem('exl3:token'); } catch { /* Remove the old persistent key when possible. */ }
try { token = sessionStorage.getItem(sessionKey); } catch { /* Read only until launched. */ }

export async function consumeLaunchKey() {
  if (phone) return false;
  const fragment = location.hash.slice(1).split(/[&#?]/);
  const params = new URLSearchParams(fragment.join('&'));
  if (!params.has('c') && !params.has('k')) return false;
  const route = fragment.find(part => ['models','embeddings','chat','activity','benchmarks','apps','settings','setup','picker','leaderboard','troubleshoot','live'].includes(part));
  history.replaceState(history.state, '', location.pathname + location.search + (route ? '#' + route : ''));

  const current = ++launch;
  token = null;
  try { sessionStorage.removeItem(sessionKey); } catch { /* Storage may be disabled. */ }
  const next = params.has('c') ? (await post('system/redeem', {code:params.get('c')})).token : params.get('k');
  if (current !== launch) return false;
  if (!next || typeof next !== 'string') throw new Error('Launch RDNA4 Lab again to make changes.');
  token = next;
  try { sessionStorage.setItem(sessionKey, token); } catch { /* Keep the token in memory. */ }
  return true;
}

export const demo = !phone && new URLSearchParams(location.search).get('demo') === '1';
export const standalone = !demo && document.documentElement.dataset.runtime === 'standalone';
export const baseURL = (demo ? 'http://127.0.0.1:8097' : location.origin) + '/v1';
const mock = demo ? await import('./demo.js') : null;

async function request(path, body, signal) {
  if (mock) return mock.request(path, body);
  const headers = {};
  if (!phone && token) headers['X-EXL3-Token'] = token;
  const pdf = body instanceof Blob;
  if (body) headers['Content-Type'] = pdf ? 'application/pdf' : 'application/json';
  const timeout = AbortSignal.timeout(path.startsWith('diagnostics/') ? 120000 : 60000);
  const response = await fetch('/api/' + path, {
    method: body ? 'POST' : 'GET', headers, body: pdf ? body : JSON.stringify(body),
    cache: 'no-store', redirect: 'error', signal: signal ? AbortSignal.any([signal, timeout]) : timeout
  });
  const raw = await response.text();
  let data;
  try { data = JSON.parse(raw); } catch { data = raw; }
  if (!response.ok) {
    const error = data?.error || {};
    throw Object.assign(new Error(error.message || 'The controller returned HTTP ' + response.status + '.'),
      error, { status: response.status });
  }
  return data;
}

export const get = (path, signal) => request(path, undefined, signal);
export const post = (path, body = {}, signal) => request(path, body, signal);
// Only ask the local tokenizer for long text. Image data URLs are not prompt text.
export async function chatBudget(messages, context, signal) {
  const text = messages.map(m => Array.isArray(m.content)
    ? {role:m.role, content:m.content.find(p => p.type === 'text').text} : m);
  const length = text.reduce((n,m) => n + m.content.length, 0);
  if (demo || !context || length < context / 4) return;
  // TabbyAPI encodes synchronously and returns every token ID. Don't stall other chats
  // with a multi-megabyte document far beyond the expected size of this context.
  if (length > context * 16) throw new Error('Too much text to check at once. Try a smaller file or a new chat.');
  const response = await fetch('/v1/messages/count_tokens', {
    method:'POST', headers:{'Content-Type':'application/json'}, signal,
    // Keep the default fetch mode for Firefox, as in streamChat.
    credentials:'omit', redirect:'error', cache:'no-store',
    body:JSON.stringify({model:'exl3-local', messages:text})
  });
  const data = response.ok && await response.json().catch(() => null);
  const count = data?.input_tokens;
  if (!Number.isInteger(count)) throw new Error('Could not check the chat length. Try a smaller file or a new chat.');
  const available = context - count - 64; // leave room for template differences
  if (available < 1) throw new Error('This chat exceeds the model’s context. Try a smaller file or a new chat.');
  return Math.min(8192, available);
}

export const folders = path => get('system/folders?path=' + encodeURIComponent(path));
export function subscribe(path, handlers) {
  if (mock) return mock.subscribe(path, handlers);
  const stream = new EventSource('/api/' + path);
  for (const [name, handler] of Object.entries(handlers)) {
    stream.addEventListener(name, event => {
      if (name === 'open' || name === 'error') return handler();
      let data;
      try { data = JSON.parse(event.data); } catch { data = event.data; }
      handler(data);
    });
  }
  return () => stream.close();
}
export function openApp(address) {
  const url = new URL(address, location.origin);
  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('Invalid app address.');
  window.open(url.href, '_blank', 'noopener,noreferrer');
}
export const copy = value => navigator.clipboard.writeText(value);
export function preference(name, value) {
  try {
    if (value !== undefined) localStorage.setItem('exl3:' + name, value);
    return localStorage.getItem('exl3:' + name);
  } catch { return value; }
}

import { demo, get, post, chatBudget } from '../api.js';
import { $, esc, mutate } from '../elements.js';
import { modelLogo, modelName } from './models.js';

const available = (bar, id) => bar.model?.id === id && ['idle','reading','generating','sleeping'].includes(bar.state);
const canChat = active => active?.state === 'ready' || active?.auto_resume;

export function createChat(s, tools, refresh) {
  const log = $('#messages');
  const form = $('#composer');
  const input = $('#prompt');
  const send = form.querySelector('[type="submit"]');
  const picker = $('#chat-file');
  const attach = $('#attach-file');
  const chip = $('#attachment');
  const fileError = $('#file-error');
  let attachment;
  const stop = $('#stop-reply');
  const reset = $('#new-chat');
  const history = [];
  let model, request, waking;
  const name = id => modelName(s.models.find(m => m.id === id)) || id;

  function notice() {
    const active = s.active;
    if (s.offline || !s.writable) return ''; // The dashboard already explains why.
    if (active?.state === 'paused' && !active.auto_resume) {
      return esc(name(active.id)) + ' is paused. ' + mutate('resume','Resume','','primary');
    }
    if (active?.draining) return 'Finishing current replies before pausing…';
    if (active?.state === 'starting') return 'Starting ' + esc(name(active.id)) + '…';
    if (active?.state === 'stopping') return active.pausing ? 'Pausing…' : 'Stopping…';
    if (!active?.id || !canChat(active)) {
      return 'Start a model to chat. <a class="button primary" href="#models">Choose a model</a>';
    }
    if (model && model !== active.id) {
      return esc(name(active.id)) + ' is running. Start a new chat to use it, or switch back in <a href="#models">Models</a>.';
    }
    if (!available(s.bar, active.id)) return 'Checking the running model…';
    return '';
  }

  // This view stays mounted. Refreshes must not replace a draft, selection or streamed reply.
  function update() {
    if ($('#conversation').hidden && !request) return;
    const state = notice();
    const id = model || s.active?.id;
    const title = id ? modelLogo(id) + esc(name(id)) : '';
    for (const [el, html] of [[$('#chat-state'), state], [$('#chat-model'), title]]) {
      if (el.dataset.html !== html) {
        el.dataset.html = html;
        el.innerHTML = html;
      }
    }
    // The proxy holds the first request while it reloads the sleeping model.
    const reloading = waking && s.active?.state === 'starting';
    if (request && (s.active?.id !== model || (!canChat(s.active) && !reloading))) request.abort();
    reset.hidden = !log.childElementCount;
    input.disabled = !!state || s.offline || !s.writable;
    form.hidden = input.disabled && !request;
    attach.hidden = demo || !!attachment;
    attach.disabled = input.disabled || !!request;
    send.disabled = attach.disabled || (!input.value.trim() && !attachment);
    stop.hidden = !request;
    send.hidden = !!request;
  }

  function select(file) {
    attachment = file;
    fileError.textContent = '';
    chip.hidden = !file;
    chip.firstElementChild.textContent = file ? file.name + ' · ' + sizeLabel(file.size) : '';
    input.placeholder = file ? 'Ask about this file…' : 'Type a message…';
  }
  attach.onclick = () => picker.click();
  picker.onchange = () => {
    const file = picker.files[0];
    picker.value = '';
    if (!file || attach.disabled) return;
    if (!file.size) fileError.textContent = 'This file is empty.';
    else if (file.size >= 20_000_000) fileError.textContent = 'Choose a file under 20 MB.';
    else select(file);
    update();
    input.focus();
  };
  chip.querySelector('button').onclick = () => {
    select(null);
    update();
    input.focus();
  };
  input.oninput = update;
  input.onkeydown = e => {
    if (e.key !== 'Enter' || e.shiftKey || e.isComposing) return;
    e.preventDefault();
    if (!send.disabled) form.requestSubmit();
  };
  stop.onclick = () => {
    request?.abort();
    input.focus();
  };
  reset.onclick = () => {
    request?.abort();
    request = model = null;
    history.length = 0;
    select(null);
    log.replaceChildren();
    log.removeAttribute('aria-busy');
    input.value = '';
    update();
    input.focus();
  };

  form.onsubmit = async e => {
    e.preventDefault();
    update();
    if (send.disabled) return;
    const controller = new AbortController();
    request = controller;
    const {signal} = controller;
    model = s.active.id;
    waking = s.active.auto_resume;
    const file = attachment;
    const prompt = input.value.trim();
    const user = {role:'user', content:prompt || 'Describe this file.'};
    select(null);
    input.value = '';
    const question = document.createElement('p');
    question.className = 'question';
    if (file) {
      const label = document.createElement('small');
      label.textContent = file.name;
      question.append(label);
    }
    question.append(user.content);
    const answer = document.createElement('p');
    const content = document.createTextNode('');
    answer.append(content);
    const status = document.createElement('small');
    status.textContent = file ? 'Reading file…' : 'Waiting for a reply…';
    log.setAttribute('aria-busy', 'true');
    log.append(question, answer, status);
    update();
    input.focus();
    log.scrollTop = log.scrollHeight;

    function display(message, {text = '', restore = false} = {}) {
      // Restoring a multiline prompt can shrink the log. Measure before resizing.
      const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
      if (restore && !input.value) {
        input.value = prompt;
        if (file) select(file);
      }
      if (text.length > content.length) content.appendData(text.slice(content.length));
      if (status.textContent !== message) status.textContent = message;
      if (follow) log.scrollTop = log.scrollHeight;
    }
    function progress({text, reasoning}) {
      if (signal.aborted) return;
      if (text) display('', {text});
      else if (reasoning) display('Thinking…');
    }
    try {
      if (file) {
        user.content = await fileContent(file, user.content, s.active.vision, signal);
        if (signal.aborted) return;
        display('Waiting for a reply…');
      }
      const messages = [...history, user];
      if (messages.some(m => Array.isArray(m.content)) && !s.active?.vision) {
        throw new Error('This chat includes an image. Use a vision model or start a new chat.');
      }
      // The public alias follows the server. Check it again if another tab switched between samples.
      async function checkModel() {
        if (!available(await get('usage/bar', signal), model)) throw new Error('The running model changed. Check Models and try again.');
        signal.throwIfAborted();
      }
      await checkModel();
      const maxTokens = await chatBudget(messages, s.active.context, signal);
      if (maxTokens != null) await checkModel();
      if (signal.aborted) return;
      const result = demo ? await demoReply(signal, progress)
        : await tools.localChat(messages, signal, progress, maxTokens);
      if (signal.aborted) return;
      if (result.error) throw new Error(result.error);
      if (!result.text.trim()) throw new Error(result.finish === 'length'
        ? 'The model reached the token limit before answering.' : 'No answer came back. Try again.');
      history.push(user, {role:'assistant', content:result.text});
      if (result.finish === 'length') display('Reply reached the token limit.');
    } catch (error) {
      if (signal.aborted) return;
      display((content.length ? 'Reply interrupted. ' : '') + error.message, {restore:true});
      refresh();
    } finally {
      if (request === controller) {
        if (signal.aborted) {
          // Keep the part the user saw so they can ask to continue.
          const partial = content.data.trim();
          if (partial) history.push(user, {role:'assistant', content:content.data});
          display('Reply stopped.', {restore:!partial});
        }
        log.removeAttribute('aria-busy');
        request = null;
        update();
      }
    }
  };
  return {update};
}

async function demoReply(signal, progress) {
  let text = '';
  for (const word of 'This is a sample reply. Launch RDNA4 Lab to chat with a model on your computer.'.split(' ')) {
    await new Promise(resolve => setTimeout(resolve, 90));
    if (signal.aborted) break;
    text += (text ? ' ' : '') + word;
    progress({text});
  }
  return {text};
}

function sizeLabel(bytes) {
  return bytes < 1e6 ? Math.ceil(bytes / 1000) + ' KB' : (bytes / 1e6).toFixed(1) + ' MB';
}

async function fileContent(file, prompt, vision, signal) {
  const head = String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer()));
  signal.throwIfAborted();
  const type = head.startsWith('\x89PNG\r\n\x1a\n') ? 'png' : head.startsWith('\xff\xd8\xff') ? 'jpeg'
    : /^GIF8[79]a/.test(head) ? 'gif' : head.startsWith('RIFF') && head.slice(8) === 'WEBP' ? 'webp' : null;
  if (type) {
    if (!vision) throw new Error('This model cannot read images. Start a model with Vision in Models.');
    const url = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Could not read this image.'));
      reader.readAsDataURL(file.slice(0, file.size, 'image/' + type));
    });
    return [{type:'image_url', image_url:{url}}, {type:'text', text:prompt}];
  }
  let text;
  if (head.startsWith('%PDF-') || file.type === 'application/pdf' || /\.pdf$/i.test(file.name)) {
    ({text} = await post('chat/pdf', file, signal));
  } else {
    try {
      text = new TextDecoder('utf-8', {fatal:true}).decode(await file.arrayBuffer());
      if ((file.type.startsWith('image/') && file.type !== 'image/svg+xml') || text.includes('\0')) throw new Error();
    } catch {
      throw new Error('Choose UTF-8 text or code, a PDF, or a PNG, JPEG, GIF or WebP image.');
    }
  }
  if (!text.trim()) throw new Error('This file has no readable text.');
  return 'Attached file ' + JSON.stringify(file.name) + '\n\n' + text + '\n\n' + prompt;
}

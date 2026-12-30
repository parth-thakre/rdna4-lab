import { demo, get } from '../api.js';
import { $, esc, mutate } from '../elements.js';
import { modelLogo, modelName } from './models.js';

const ready = (bar, id) => bar.model?.id === id && ['idle','reading','generating'].includes(bar.state);

export function createChat(s, tools, refresh) {
  const log = $('#messages');
  const form = $('#composer');
  const input = $('#prompt');
  const send = form.querySelector('button');
  const stop = $('#stop-reply');
  const reset = $('#new-chat');
  const history = [];
  let model, request;
  const name = id => modelName(s.models.find(m => m.id === id)) || id;

  function notice() {
    const active = s.active;
    if (s.offline || !s.writable) return ''; // The dashboard already explains why.
    if (active?.state === 'paused') {
      return esc(name(active.id)) + ' is paused. ' + mutate('resume','Resume','','primary');
    }
    if (active?.draining) return 'Finishing current replies before pausing…';
    if (active?.state === 'starting') return 'Starting ' + esc(name(active.id)) + '…';
    if (active?.state === 'stopping') return active.pausing ? 'Pausing…' : 'Stopping…';
    if (active?.state !== 'ready' || !active.id) {
      return 'Start a model to chat. <a class="button primary" href="#models">Choose a model</a>';
    }
    if (model && model !== active.id) {
      return esc(name(active.id)) + ' is running. Start a new chat to use it, or switch back in <a href="#models">Models</a>.';
    }
    if (!ready(s.bar, active.id)) return 'Checking the running model…';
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
    if (request && (s.active?.id !== model || s.active.state !== 'ready')) request.abort();
    reset.hidden = !log.childElementCount;
    input.disabled = !!state || s.offline || !s.writable;
    form.hidden = input.disabled && !request;
    send.disabled = input.disabled || !!request || !input.value.trim();
    stop.hidden = !request;
    send.hidden = !!request;
  }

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
    const user = {role:'user', content:input.value.trim()};
    input.value = '';
    const question = document.createElement('p');
    question.className = 'question';
    question.textContent = user.content;
    const answer = document.createElement('p');
    const content = document.createTextNode('');
    answer.append(content);
    const status = document.createElement('small');
    status.textContent = 'Waiting for a reply…';
    log.setAttribute('aria-busy', 'true');
    log.append(question, answer, status);
    update();
    input.focus();
    log.scrollTop = log.scrollHeight;

    function display(message, {text = '', restore = false} = {}) {
      // Restoring a multiline prompt can shrink the log. Measure before resizing.
      const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 48;
      if (restore && !input.value) input.value = user.content;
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
      // The public alias follows the server. Check it again if another tab switched between samples.
      if (!ready(await get('usage/bar', signal), model)) throw new Error('The running model changed. Check Models and try again.');
      if (signal.aborted) return;
      const result = demo ? await demoReply(signal, progress)
        : await tools.localChat([...history, user], signal, progress);
      if (signal.aborted) return;
      if (result.error) throw new Error(result.error);
      if (!result.text.trim()) throw new Error(result.finish === 'length'
        ? 'The model reached the token limit before answering.' : 'No answer came back. Try again.');
      history.push(user, {role:'assistant', content:result.text});
      if (result.finish === 'length') display('Reply reached the token limit.');
    } catch (error) {
      if (signal.aborted) return;
      display('Reply interrupted. ' + error.message, {restore:true});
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

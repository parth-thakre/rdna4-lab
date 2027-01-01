import { createTools } from '../app.js';
import { consumeLaunchKey, demo, standalone, phone, baseURL, get, post, folders, subscribe, preference, openApp, copy } from './api.js';
import { $, esc, dialog, feedback, button, icon, commandBlock } from './elements.js';
import { models, modelTools, modelName, canUseFullGpu } from './views/models.js';
import { createEmbeddingPreview } from './views/embeddings.js';
import { createChat } from './views/chat.js';
import { apps, defaults, connecting, preview, appName } from './views/apps.js';
import { settings, folderList, healthTools, updateNotice, exl3Defaults } from './views/settings.js';
import { usage, jobs, finished, shortcuts } from './views/usage.js';

const s = {
  phone, demo, theme: preference('theme') || 'system', last: demo ? null : preference('last'),
  mode: null, jobs: new Map(), drafts: new Map(), connecting: new Map(), apps: [], models: [], bar: {},
  writable: false, offline: false, sending: false
};
const embeddingPreview = createEmbeddingPreview(baseURL);
const views = {models, embeddings:embeddingPreview.view, apps, settings};
const toolbars = {models:modelTools, embeddings:embeddingPreview.tools, apps:() => button('refresh','Refresh'), settings:healthTools};
const sections = {
  models: [...(standalone ? [] : [['models','Library'], ['embeddings','Embeddings']]), ['leaderboard','Leaderboard'], ['picker','Recipes']],
  ...(!phone && !standalone && {chat:[['chat','Chat']]}),
  activity: [['activity','Activity']],
  benchmarks: [['benchmarks','Benchmarks']],
  apps: [['apps','Integrations'], ['setup','Client setup']],
  settings: [['settings','Settings'], ['troubleshoot','Troubleshooting']]
};
const panels = {activity:'live', benchmarks:'benchmarks', leaderboard:'leaderboard', picker:'picker', setup:'setup', troubleshoot:'troubleshoot'};
const aliases = {live:'activity', recipes:'picker', health:'settings', fixes:'troubleshoot'};
function route() {
  const hash = location.hash.slice(1);
  const page = Object.hasOwn(aliases,hash) ? aliases[hash] : hash;
  if (phone) return page === 'activity' ? 'activity' : 'models';
  if (Object.hasOwn(panels,page)) return page;
  if (standalone) return page === 'apps' ? 'setup' : page === 'settings' ? 'troubleshoot' : 'picker';
  if (page === 'chat') return page;
  return Object.hasOwn(views,page) ? page : location.pathname.startsWith('/advanced') ? 'picker' : 'models';
}
const tools = createTools($('#tools'), {
  demo, standalone, phone, baseURL,
  openModel(id) {
    if (!s.models.some(model => model.id === id)) return;
    s.browse = true;
    s.reveal = id;
    location.hash = 'models';
  }
});
const chat = phone || standalone ? null : createChat(s, tools, refresh);
$('nav [href="#chat"]').hidden = !chat;
if (phone || standalone) $('#api').hidden = true;
if (phone) {
  for (const link of document.querySelectorAll('nav a')) link.hidden = !['#models','#activity'].includes(link.hash);
  sections.models = [['models','Library']];
  $('.hardware').href = '#activity';
  $('.hardware').title = 'Open Activity';
}
if (standalone) {
  $('#monitor').hidden = true;
  $('#readonly').hidden = true;
  for (const [key,items] of Object.entries(sections)) {
    const [hash,label] = items.at(-1);
    const link = $('nav [href="#' + key + '"]');
    link.setAttribute('href','#'+hash);
    link.lastChild.textContent = label;
  }
}
const streams = new Map();
const segment = encodeURIComponent;
const modelPath = id => 'models/' + segment(id);
const appPath = id => 'apps/' + segment(id);
const jobPath = id => 'jobs/' + segment(id);
const getApp = id => s.apps.find(app => app.id === id);
// Which tasks each button has to wait for. An app can install, and a model download, while another model starts or stops.
const appJobs = ['_app'], modelJobs = ['_model'], runJobs = ['storage_model', 'start_model', 'stop_model', 'pause_model'];
const waits = {triage:[], report:[], preference:[], updates:[], pause:runJobs, resume:runJobs, 'pause-now':[], ablation:modelJobs, start:runJobs, restart:runJobs, stop:runJobs, download:modelJobs, folder:modelJobs, move:modelJobs, delete:modelJobs, configure:appJobs, connect:appJobs, saved:appJobs, 'exl3-setting':runJobs, 'exl3-reset':runJobs, protection:[], 'stop-request':[]};
const hasActiveJob = (kinds = ['']) => [...s.jobs.values()].some(j => !finished(j) && (!j.kind || kinds.some(k => j.kind.endsWith(k))));
const canWrite = () => s.writable && !s.offline;
const media = matchMedia('(prefers-color-scheme: dark)');
for (const el of document.querySelectorAll('[data-icon]')) el.innerHTML = icon(el.dataset.icon);
function appearance() {
  for (const el of document.querySelectorAll('[data-action="theme"]')) {
    el.setAttribute('aria-pressed', String(s.theme === el.dataset.id));
  }
  document.documentElement.dataset.theme = s.theme === 'system' ? (media.matches ? 'dark' : 'light') : s.theme;
}
appearance();
media.addEventListener('change', appearance);
$('#demo').hidden = !demo;
const endpoint = $('#endpoint');
endpoint.dataset.id = baseURL;
endpoint.firstElementChild.textContent = endpoint.dataset.id.replace(/^https?:\/\//, '');
endpoint.setAttribute('aria-label', 'Copy base URL ' + endpoint.dataset.id);

// Dock activity beside the catalog on a wide screen. On smaller ones it is a separate view.
const dock = matchMedia('(min-width: 1100px)');
const monitor = $('#monitor');
function updateTitle() {
  $('h1').textContent = $('#content').hidden ? 'GPU and activity' : $('nav [aria-current]')?.textContent || 'Models';
  document.title = $('h1').textContent + ' · RDNA4 Lab';
}
function showMonitor(open) {
  monitor.setAttribute('aria-expanded', String(open));
  $('#inspector').hidden = !open;
  $('#content').hidden = open && !dock.matches;
  const takeover = $('#content').hidden;
  $('#toolbar').hidden = takeover;
  $('#close-monitor').hidden = !takeover;
  monitor.querySelector('[data-icon="panel"]').hidden = takeover;
  monitor.title = takeover ? 'Close GPU and activity' : 'GPU and activity';
  monitor.setAttribute('aria-label', monitor.title);
  updateTitle();
}
function layout() {
  showMonitor(!standalone && dock.matches && preference('monitor') !== 'closed');
}
layout();
dock.addEventListener('change', layout);
monitor.onclick = () => {
  showMonitor($('#inspector').hidden);
  if (dock.matches) preference('monitor', $('#inspector').hidden ? 'closed' : 'open');
};
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && $('#content').hidden && !document.querySelector('dialog[open]')) {
    showMonitor(false);
    monitor.focus();
  }
});
document.addEventListener('click', e => {
  if (!dock.matches && e.target.closest('nav a, #activity-link, .hardware, .skip, #quick [data-action]')) showMonitor(false);
});

const drawer = $('#drawer');
const sidebar = $('#sidebar');
$('#menu').onclick = () => {
  drawer.append(sidebar);
  drawer.showModal();
};
$('#close-menu').onclick = () => drawer.close();
drawer.addEventListener('click', event => {
  if (event.target === drawer || event.target.closest('a, [data-action="open"], .copy-value')) drawer.close();
});
drawer.addEventListener('close', () => $('#workspace').prepend(sidebar));
matchMedia('(min-width: 760px)').addEventListener('change', ({matches}) => {
  if (matches && drawer.open) drawer.close();
});

function controls() {
  chat?.update();
  $('#readonly').hidden = !s.system || s.writable;
  document.querySelectorAll('[data-write]').forEach(el => {
    const action = el.dataset.action || '';
    const downloads = action === 'start' && s.models.some(m => m.id === el.dataset.id && !m.downloaded);
    const kinds = action.startsWith('app-') || el.dataset.config || el.dataset.connect ? appJobs : downloads ? modelJobs : waits[action];
    el.disabled = !canWrite() || s.sending || (action !== 'cancel' && action !== 'phone' && hasActiveJob(kinds));
  });
}
function render(focus = false) {
  if (!s.system && !standalone) return;
  const view = route();
  if (focus && !dock.matches) showMonitor(false);
  const [section, pages] = Object.entries(sections).find(([,items]) => items.some(([hash]) => hash === view));
  for (const a of document.querySelectorAll('nav a')) {
    if (a.hash === '#' + (standalone ? pages.at(-1)[0] : section)) a.setAttribute('aria-current', 'page');
    else a.removeAttribute('aria-current');
  }
  const main = $('#content');
  const prior = document.activeElement;
  const restore = !focus && $('#canvas').contains(prior);
  const expanded = new Set(focus ? [] : [...main.querySelectorAll('details[open]')].map(d => d.id || d.className));
  updateTitle();
  $('#triage').hidden = standalone || section !== 'settings';
  $('#toolbar').innerHTML = toolbars[view]?.(s) || '';
  $('#subnav').innerHTML = pages.length < 2 || (standalone && section !== 'models') ? '' : pages.map(([hash,label]) =>
    `<a href="#${hash}" ${hash === view ? 'aria-current="page"' : ''}>${label}</a>`).join('');
  const panel = panels[view];
  $('#tools').hidden = !panel;
  $('#conversation').hidden = view !== 'chat';
  $('#view').hidden = !!panel || view === 'chat';
  $('#view').innerHTML = views[view]?.(s) || '';
  tools.show(panel, s);
  main.querySelectorAll('details').forEach(d => { d.open = expanded.has(d.id || d.className); });
  if (focus) {
    main.scrollTop = 0;
    main.focus({preventScroll:true});
    if (view === 'models' && s.reveal) {
      const row = document.getElementById('recipe-' + s.reveal);
      s.reveal = null;
      if (row) {
        row.open = true;
        row.querySelector('summary').focus({preventScroll:true});
        row.scrollIntoView({block:'center'});
      }
    }
  } else if (restore && !prior.isConnected) {
    const priorForm = prior.form?.dataset.connect;
    const same = [...document.querySelectorAll('#canvas :is(button, input, summary, a[href])')].find(el =>
      (el.dataset.action && el.dataset.action === prior.dataset.action && el.dataset.id === prior.dataset.id) ||
      (el.name && el.name === prior.name && el.form?.dataset.connect === priorForm && el.closest('fieldset')?.dataset.config === prior.closest('fieldset')?.dataset.config && el.value === prior.value) ||
      (el.matches('a[href]') && el.href === prior.href && el.textContent === prior.textContent) ||
      (el.matches('summary') && prior.matches('summary') && el.textContent === prior.textContent));
    const next = prior.dataset.action === 'requirements'
      ? document.querySelector(`.model button[data-id="${CSS.escape(prior.dataset.id)}"]`) : null;
    queueMicrotask(() => {
      const control = same || next;
      (control && !control.disabled ? control : main).focus({preventScroll:true});
    });
  }
  if (standalone) return;
  $('#update').innerHTML = updateNotice(s.system.desktop?.update);
  shortcuts(s);
  usage(s);
  jobs(s);
  controls();
  if (view === 'chat' && focus) $('#prompt').focus();
}
function errorMessage(e) {
  if (!dock.matches) showMonitor(false);
  if (e.code === 'token_required' || e.status === 401) s.writable = false;
  $('#alerts').innerHTML = `<section class="notice"><div class="line"><strong>${esc(e.message)}</strong>
    ${button('clear', 'Dismiss', '', 'quiet')}</div>
    ${commandBlock(e.action)}
    </section>`;
  controls();
  $('#alerts').scrollIntoView({block:'nearest'});
}
function offline(value) {
  s.offline = value;
  document.body.classList.toggle('offline', value);
  $('#connection').innerHTML = value ? `<div class="notice line">Reconnecting to RDNA4 Lab…
    ${button('refresh', 'Try again')}</div>` : '';
  controls();
}
function selectMode(mode) {
  s.mode = mode;
  s.models = s.modelsResponse.models.map(m => {
    const recipe = m.modes?.[mode];
    return recipe ? {...m, ...recipe} : m;
  });
}

// While requests finish the model still runs, and while it frees the GPU it is on its way out like any other stop.
function lifecycleOf(active) {
  if (active?.state === 'draining') return {...active, state:'ready', draining:true};
  if (active?.state === 'pausing') return {...active, state:'stopping', pausing:true};
  return active;
}
let revision = 0;
let retry;
async function refresh(detect = false) {
  const current = ++revision;
  // A job submitted during this refresh may be newer than the list response.
  const watched = [...streams.keys()];
  clearTimeout(retry);
  try {
    const [auth, system, catalog, list, tasks, bar, protection] = await Promise.all([
      get('system/auth'), get('system/detect' + (detect ? '?refresh=1' : '')), get('models'),
      phone ? {apps:[]} : get('apps').catch(e => {
        if (![401, 404, 503].includes(e.status)) throw e;
        return {apps:[], notice:e.message};
      }),
      get('jobs'), get('usage/bar'), phone ? null : get('protection')
    ]);
    if (current !== revision) return;
    const chat = list.apps.find(app => app.id === 'open-webui');
    s.credentials = chat?.credentials_once;
    if (chat) delete chat.credentials_once;
    Object.assign(s, { writable: auth.writable === true, phoneURL: auth.phone_url, system, apps: list.apps, appNotice: list.notice,
      modelsResponse: catalog, active: lifecycleOf(catalog.active), bar, protection });
    selectMode(s.mode ?? catalog.default_mode ?? 'desktop');
    if (s.active?.state === 'ready' && s.active.id) {
      s.last = s.active.id;
      if (!demo) preference('last', s.last);
    }
    const listed = tasks.jobs || tasks;
    for (const id of watched) {
      if (!streams.has(id) || listed.some(job => job.id === id)) continue;
      closeStream(id);
      s.jobs.delete(id);
      document.getElementById('job-' + id)?.remove();
    }
    for (const job of listed) {
      const previous = s.jobs.get(job.id);
      if (finished(job) && previous && !finished(previous)) {
        complete(job).catch(errorMessage);
      } else if (!finished(job) && !finished(previous || {})) watch(job);
      else if (!previous) s.jobs.set(job.id, {...job, hidden:true});
    }
    offline(false);
    render();
  } catch (e) {
    if (current !== revision) return;
    offline(true);
    if (e.status || !(e instanceof TypeError || e.name === 'TimeoutError')) errorMessage(e);
    retry = setTimeout(() => refresh(), 5000);
  }
}

function closeStream(id) {
  streams.get(id)?.();
  streams.delete(id);
}
function watch(job) {
  const id = job.id;
  if (streams.has(id)) return; // its events say more
  s.jobs.set(id, { ...s.jobs.get(id), ...job });
  jobs(s);
  controls();
  function update(payload) {
    if (!streams.has(id)) return;
    const data = payload.job || payload;
    const next = {...s.jobs.get(id), ...data, id};
    if (finished(next)) return complete(next).catch(errorMessage);
    s.jobs.set(id, next);
    jobs(s);
    controls();
  }
  streams.set(id, subscribe(jobPath(id) + '/events', {
    snapshot: update, progress: update, done: update,
    log: data => {
      const item = s.jobs.get(id);
      if (item) item.lastLog = data.line || data.message || data;
    },
    error: () => { if (streams.has(id)) setTimeout(() => { if (streams.has(id)) refresh(); }, 3000); }
  }));
}
async function complete(job) {
  if (finished(s.jobs.get(job.id) || {})) return;
  closeStream(job.id);
  s.jobs.set(job.id, job);
  jobs(s);
  controls();
  if (job.state === 'succeeded') {
    const result = job.result || job;
    if (result.checks) s.report = result;
    if (result.report_id && !result.checks) s.report = {report_id: result.report_id};
    if (job.kind?.includes('configure')) s.drafts.delete(job.target);
    if (job.kind?.includes('connect')) linked(job.target);
    const target = s.models.find(m => m.id === job.target);
    const label = job.kind === 'download_model' ? ' downloaded' : ' started';
    feedback(job.message || (target ? modelName(target) + label : 'Changes applied'));
  } else if (job.kind === 'pause_model' && job.state === 'cancelled') {
    job.hidden = true;
    jobs(s);
    feedback(modelName(s.models.find(m => m.id === job.target)) + ' keeps running');
  } else if (job.error?.action) errorMessage(job.error);
  await refresh(true);
  if (job.state === 'succeeded' && job.target === s.active?.id && s.active?.state === 'ready' &&
      !phone && !s.system.onboarding_complete && canWrite()) {
    await post('system/onboarding', {complete:true});
    s.system.onboarding_complete = true;
  }
}

const confirmations = {
  desktop_vram_held: 'Desktop is using GPU memory', remote_installer: 'Run external installer?',
  uncached_hip: 'Start without the Desktop VRAM limit?', gpu_not_stock: 'Review GPU settings', requests_in_flight: 'Interrupt active requests?',
  low_ram: 'Memory is low', large_download: 'Start a large download?',
  replace_running: 'Switch the running model?', apply_changes: 'Apply changes?',
  lan_http_warning: 'Share Open WebUI over plain HTTP on your local network?'
};
async function send(path, body = {}) {
  if (!canWrite()) return;
  let data;
  try { data = await post(path, body); }
  catch (e) {
    if (e.code === 'busy' && e.job_id) watch({id:e.job_id, state:'running'});
    if (e.status !== 409 || e.code !== 'needs_confirm') throw e;
    if (e.choices) {
      const labels = {now:'Pause now', finish:'Finish current requests'};
      const when = await dialog('Pause ' + modelName(s.models.find(m => m.id === s.active?.id)) + '?',
        `<p>${esc(e.message)}</p><p>Pausing now cuts ${e.requests === 1 ? 'it' : 'them'} off. Either way, new requests are refused until you resume.</p>`,
        ['now', 'finish'].filter(c => e.choices.includes(c)).map(c => [c, labels[c]]));
      return when ? send(path, {...body, when}) : undefined;
    }
    const reason = e.confirm_code || e.confirm;
    const code = Array.isArray(reason) ? reason.find(item => !body.confirm?.includes(item)) : reason;
    if (!code || typeof code !== 'string' || body.confirm?.includes(code)) throw e;
    let message = '<p>' + esc(e.message) + '</p>';
    if (code === 'desktop_vram_held') {
      message += '<p>For more room, close apps that use the GPU or choose a recipe with Desktop headroom.</p>';
    }
    const accept = code === 'remote_installer' ? 'Run installer' : e.action?.label || 'Continue';
    const target = code === 'replace_running' && s.models.find(m => modelPath(m.id) + '/start' === path);
    const title = target ? (target.id === s.active?.id ? 'Restart ' : 'Switch to ') + modelName(target) + '?' : confirmations[code];
    if (!await dialog(title || (code.startsWith('storage_') ? accept + '?' : 'Confirm action'), message, accept)) return;
    return send(path, {...body, confirm:[...(body.confirm || []), code]});
  }
  if (data?.job_id) {
    const [, target, action] = path.split('/');
    watch({id:data.job_id, state:'queued', target:action && target});
  } else {
    if (data?.checks || data?.report_id) s.report = data;
    await refresh(true);
  }
  return data;
}
// Connected or disconnected: forget what was typed, which may be a password.
function linked(id) {
  s.connecting.delete(id);
  s.drafts.delete(id);
  if (s.expanded === id) s.expanded = null;
}
async function connect(app) {
  const values = s.connecting.get(app.id) || connecting(app);
  const body = Object.fromEntries(Object.entries(values).filter(([, value]) => value));
  const sent = await send(appPath(app.id) + '/connect', body);
  if (sent && !sent.job_id) {
    linked(app.id);
    render();
    feedback(appName(app) + ' is connected');
  }
}
async function configure(app) {
  const path = appPath(app.id) + '/configure';
  const body = {...(s.drafts.get(app.id) || defaults(app))};
  // Only the controller knows whether an install kept earlier settings.
  if (body.mode === '') delete body.mode;
  const diff = await post(path + '?dry_run=1', body);
  if (!diff.changes?.length) return feedback('No changes to apply.');
  if (!await dialog('Review ' + appName(app) + ' changes', preview(diff, app.id), 'Apply changes')) return;
  const confirm = ['apply_changes'];
  if (app.id === 'open-webui' && diff.changes.some(c => c.key === 'share' && c.to === 'lan')) {
    const port = app.url && new URL(app.url).port;
    const warning = `<p>Anyone on your local network can reach the sign-in page. HTTP doesn’t encrypt your connection,
      so others on the network could read your password and chats.</p>
      <p>You may need to open ${port ? 'port ' + esc(port) : 'the Open WebUI port'} in your firewall. Tailscale is safer.</p>`;
    if (!await dialog(confirmations.lan_http_warning, warning, 'Share anyway')) return;
    confirm.push('lan_http_warning');
  }
  if (await send(path, {...body, confirm})) {
    s.drafts.delete(app.id);
    render();
  }
}

async function chooseFolder(move = false) {
  const modal = $('#modal');
  const result = dialog(move ? 'Move downloads to an empty folder' : 'Choose model storage', `<form id="path-form" class="line">
    <input id="path" aria-label="Absolute folder path" required value="${esc(s.system.storage.models_dir)}">
    <button>Go</button></form><div id="directories" role="status"></div>
    <small>${move ? 'Copies are verified before the originals are removed.' : 'Existing files stay in their current folder.'}</small>`, move ? 'Review move' : 'Use folder');
  const save = modal.querySelector('[value=yes]');
  const input = $('#path');
  const list = $('#directories');
  let request = 0;
  const validPath = path => /^\/+[^/]/.test(path) && !/[:,\x00-\x1f]/.test(path) && path.length <= 4096;
  async function browse(path, initial = false) {
    const n = ++request;
    save.disabled = true;
    list.textContent = 'Checking folder…';
    try {
      const data = await folders(path);
      if (n !== request) return;
      input.value = data.path;
      list.innerHTML = folderList(data);
      save.disabled = !data.writable || !validPath(data.path);
    } catch (e) {
      if (n !== request) return;
      // Before the first download the configured folder may not exist yet.
      if (initial && e.status === 404) return browse('');
      if (e.status === 404 && validPath(path)) {
        list.textContent = 'The last folder will be created if its parent exists and is writable.';
        save.disabled = false;
      } else list.textContent = e.message;
    }
  }
  input.oninput = () => {
    ++request;
    save.disabled = !validPath(input.value);
    list.textContent = save.disabled ? 'Enter an absolute folder path.' : 'Use Go to browse. A missing last folder will be created.';
  };
  $('#path-form').onsubmit = e => { e.preventDefault(); browse(input.value); };
  list.onclick = e => {
    const entry = e.target.closest('button');
    if (entry) browse(entry.dataset.id);
  };
  browse(input.value, true);
  if (await result && validPath(input.value)) {
    s.report = null;
    await send(move ? 'system/storage/move' : 'system/storage', {models_dir:input.value});
  }
}

async function clipboard(value) {
  try { await copy(value); feedback('Copied to clipboard'); }
  catch { await dialog('Copy manually', '<pre tabindex="0">' + esc(value) + '</pre>'); }
}
async function handle(action, id) {
  const app = getApp(id);
  switch (action) {
    case 'clear': $('#alerts').replaceChildren(); break;
    case 'refresh':
      s.report = null;
      return refresh(true);
    case 'browse':
      s.browse = true;
      render(true);
      if (canWrite()) await send('system/onboarding', {complete:true});
      break;
    case 'theme':
      s.theme = preference('theme', id) || id;
      appearance();
      break;
    case 'mode': selectMode(id); render(); break;
    case 'embed-model': case 'embed-example': case 'embed-reset': case 'embed-device':
      if (await embeddingPreview.handle(action, id)) render();
      break;
    case 'requirements': {
      const m = s.models.find(item => item.id === id);
      const offer = canUseFullGpu(m);
      const message = m.fit_reason || m.note || 'This model does not fit the available hardware.';
      if (await dialog(modelName(m), '<p>' + esc(message) + '</p>', offer ? 'Choose Full GPU' : null)) {
        selectMode('full_gpu');
        render();
      }
      break;
    }
    case 'expand':
      s.expanded = s.expanded === id ? null : id;
      for (const toggle of document.querySelectorAll('[data-action="expand"]')) {
        const expanded = toggle.dataset.id === s.expanded;
        toggle.setAttribute('aria-expanded', String(expanded));
        document.getElementById(toggle.getAttribute('aria-controls')).inert = !expanded;
      }
      break;
    case 'ablation':
    case 'start': {
      const current = s.active?.id === id && s.active.state === 'ready';
      const enabled = current && s.active.ablation;
      if (action === 'ablation' && current && s.active.live_ablation) {
        return send(modelPath(id) + '/ablation', {enabled:!enabled});
      }
      const vector = s.models.find(m => m.id === id)?.ablation_profile === 'qwen4-radiance';
      const overrides = {};
      if (action === 'ablation' && vector) overrides.RADIANCE_CONTROL_VECTOR = current && s.active.control_vector ? '0' : '1';
      else if (action === 'ablation') overrides.EXL3_ABLATION = enabled ? '0' : '1';
      const restart = action === 'ablation' && current;
      const mode = restart ? s.active.mode || s.mode : s.mode;
      return send(modelPath(id) + '/start', {mode, restart, overrides, confirm:[]});
    }
    case 'restart': return send(modelPath(id) + '/start', {restart:true, mode:s.active.mode || s.mode, confirm:[]});
    case 'download': return send(modelPath(id) + '/download');
    case 'stop': return send('models/stop', {confirm:[]});
    case 'pause': return send('models/pause');
    case 'pause-now': return send('models/pause', {when:'now'});
    case 'resume': return send('models/resume', {confirm:[]});
    case 'exl3-setting': return send('system/exl3-settings', {[id]:!s.system[id]});
    case 'exl3-reset': return send('system/exl3-settings', exl3Defaults);
    case 'stop-request':
      try { await post('requests/' + segment(id) + '/stop'); }
      catch (e) { if (e.status !== 404) throw e; }
      return feedback('Request stopped');
    case 'phone': return send('system/phone', {enabled:id === 'on'});
    case 'protection': {
      const draft = s.limitDraft;
      if (!draft) return;
      s.protection = await post('protection', Object.fromEntries(Object.entries(draft).map(([name, value]) => [name, Number(value)])));
      if (s.limitDraft === draft) s.limitDraft = null;  // it may have been edited since
      render();
      return feedback('Loop protection saved');
    }
    case 'protection-reset': s.limitDraft = null; render(); break;
    case 'cancel': return send(jobPath(id) + '/cancel');
    case 'dismiss': s.jobs.get(id).hidden = true; jobs(s); break;
    case 'logs': {
      const data = await get(jobPath(id) + '/logs');
      const lines = data.lines || data.logs || data.log || data || s.jobs.get(id).lastLog;
      return dialog('Job logs', '<pre tabindex="0">' + esc(Array.isArray(lines) ? lines.join('\n') : lines || 'No logs yet.') + '</pre>');
    }
    case 'folder': return chooseFolder();
    case 'move': return chooseFolder(true);
    case 'delete': return send(modelPath(id) + '/delete');
    case 'preference': return send('system/desktop', {name:id, enabled:!s.system.desktop[id]});
    case 'updates': return send('system/updates');
    case 'diagnostics': return send('diagnostics/run', {deep:id === 'deep'});
    case 'triage':
    case 'report': {
      const control = $('#triage [role="status"]');
      control.textContent = 'Preparing report…';
      try {
        const report = action === 'triage' ? await post('diagnostics/run', {deep:false}) : s.report;
        s.report = report;
        render();
        const text = await get('diagnostics/' + segment(report.report_id));
        if (await dialog('Triage report', '<p>Check for private details before sharing. Nothing has been sent.</p>' +
          '<pre class="triage-text" tabindex="0">' + esc(text) + '</pre>', 'Copy report', 'Close')) {
          await clipboard(text);
        }
      } finally {
        control.textContent = 'Run triage';
      }
      break;
    }
    case 'fix': {
      const item = [...s.system.blockers || [], ...s.report?.checks || []].find(row => (row.id || row.code) === id);
      const fix = item.fix || item.action;
      return dialog(fix.label || 'How to fix', '<pre>' + esc(fix.command) + '</pre>');
    }
    case 'discard': s.drafts.delete(id); render(); break;
    case 'configure': return configure(app);
    case 'open':
      if (demo) return dialog(appName(app), '<p>Opening local apps is disabled in demo mode.</p>');
      return openApp(app.url);
    case 'agent-search':
      if (!app.agent_search && !await dialog('Allow web search for local API clients?',
        '<p>Until you turn this off or quit RDNA4 Lab, clients that declare web search can send model-generated queries to ' +
        esc(app.url) + ' and its search engines. Queries can include private details from the conversation.</p>', 'Allow search')) return;
      return send(appPath(id) + '/agent_search', {enabled:!app.agent_search, url:app.url});
    case 'app-undo':
      if (await dialog('Restore previous settings?', '<p>Restore the last backup for ' + esc(appName(app)) + '.</p>', 'Restore')) {
        s.drafts.delete(id);
        await send(appPath(id) + '/undo');
      }
      break;
    case 'connect': return connect(app);
    case 'app-disconnect': {
      const kept = id === 'open-webui' ? ' Its chats and settings stay as they are, and EXL3 stays in its list of connections until you remove it there.'
        : ' Apps that already use it keep their settings.';
      if (!await dialog('Disconnect ' + appName(app) + '?', '<p>RDNA4 Lab forgets its address and any saved sign-in.' + kept + '</p>', 'Disconnect')) return;
      const sent = await send(appPath(id) + '/disconnect');
      if (sent && !sent.job_id) {
        linked(id);
        render();
      }
      break;
    }
    case 'app-install': case 'app-start': case 'app-stop': return send(appPath(id) + '/' + action.slice(4));
    case 'password': return clipboard(s.credentials.password);
    case 'saved':
      await post(appPath(id) + '/acknowledge');
      s.credentials = null;
      render();
      return refresh();
    case 'copy-command': return clipboard(id);
  }
}
document.addEventListener('click', e => {
  if (e.target.closest('#chart')) {
    if (!dock.matches) showMonitor(false);
    location.hash = 'activity';
    return;
  }
  if (e.target.closest('.skip')) { e.preventDefault(); $('#content').focus(); return; }
  const el = e.target.closest('button[data-action]');
  if (!el || el.disabled || el.closest('#modal, form[data-connect]') || (el.type === 'submit' && el.form)) return;
  act(el, el.hasAttribute('data-write'));
});
// The browser has checked the fields by now, and Enter works as well.
document.addEventListener('submit', e => {
  const save = e.target.querySelector('[data-action="connect"], [data-action="protection"]');
  if (!e.target.matches('[data-connect], [data-protection]')) return;
  e.preventDefault();
  if (save) act(save, true);
});
async function act(el, write) {
  const hadFocus = document.activeElement === el || !!el.form?.contains(document.activeElement);
  if (write) {
    if (s.sending || !canWrite()) return;
    s.sending = true;
    controls();
    $('#alerts').replaceChildren();
  }
  try { await handle(el.dataset.action, el.dataset.id); }
  catch (err) { errorMessage(err); }
  finally {
    if (write) {
      s.sending = false;
      controls();
      if (hadFocus && document.activeElement === document.body) {
        const same = [...document.querySelectorAll('[data-action]:enabled')].find(b =>
          b.dataset.action === el.dataset.action && b.dataset.id === el.dataset.id);
        (same || $('#content')).focus({preventScroll:true});
      }
    }
  }
}
// Kept without rendering, so a refresh in between doesn't lose what is being typed.
document.addEventListener('input', ({target}) => {
  if (target.closest('[data-protection]')) {
    s.limitDraft = {...(s.limitDraft || s.protection.limits), [target.name]: target.value};
    target.form.querySelector('.end').hidden = false;
    return;
  }
  const id = target.form?.dataset.connect;
  if (id) s.connecting.set(id, {...(s.connecting.get(id) || connecting(getApp(id))), [target.name]: target.value});
});
document.addEventListener('change', ({target}) => {
  if (target.dataset.action === 'exl3-setting') {
    return act(target, true).finally(() => { target.checked = s.system[target.dataset.id]; });
  }
  const id = target.closest('[data-config]')?.dataset.config;
  if (id) {
    const draft = s.drafts.get(id) || defaults(getApp(id));
    draft[target.name] = target.type === 'checkbox' ? target.checked : target.value;
    s.drafts.set(id, draft);
    render();
  }
});
// The launcher can reuse a read-only tab without reloading its modules.
async function launch() {
  try { return await consumeLaunchKey(); }
  catch (e) { errorMessage(e); return true; }
}
window.addEventListener('hashchange', async () => {
  if (!standalone && await launch()) await refresh();
  render(true);
});
if (standalone) render();
else {
  await launch();
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
  await refresh();
  // Reading and generating are activity changes within the same ready lifecycle.
  const lifecycle = state => ['idle', 'reading', 'generating'].includes(state) ? 'ready' : state;
  subscribe('stream', {
    update: update => {
      if (s.system?.desktop) {
        s.system.desktop.update = update;
        render();
      }
    },
    bar: bar => {
      if (!s.system) return;
      const changed = s.bar.model?.id !== bar.model?.id || lifecycle(s.bar.state) !== lifecycle(bar.state);
      s.bar = bar;
      usage(s);
      controls();
      if (changed) refresh();
    },
    open: () => { if (s.offline) refresh(); },
    error: () => offline(true)
  });
}

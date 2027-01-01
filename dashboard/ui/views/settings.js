import { modelName } from './models.js';
import { esc, plain, gb, number, button, mutate, dot, badge, icon } from '../elements.js';

const results = {
  pass: ['Ready', 'ok'], warn: ['Needs attention', 'warn'], fail: ['Blocked', 'bad'], skip: ['Skipped', '']
};
function check(item) {
  if (typeof item === 'string') item = {title:plain(item), status:'fail'};
  const fix = item.fix || item.action;
  const remedy = fix && /disk|storage|folder/.test(item.id || item.code) ? mutate('folder', 'Change folder')
    : fix?.command ? button('fix', fix.label || 'View fix', item.id || item.code) : '';
  const [label,tone] = results[item.status || 'fail'] || results.skip;
  return `<li class="line row"><div class="identity">${dot(tone, label)}
    <div>${esc(item.title || item.message || plain(item.id || item.code))}
      ${item.detail || (fix?.label && !remedy) ? `<small>${esc(item.detail)} ${!remedy ? esc(fix?.label) : ''}</small>` : ''}</div></div>
    <div class="actions">${remedy}<span>${esc(item.value || label)}</span></div></li>`;
}
function hardware({gpu,ram,cpu,engine}) {
  return [
    {title:'Graphics',value:gpu.name, status:gpu.supported ? 'pass' : 'fail'},
    {title:'Video memory',value:gpu.vram_free_mib == null ? 'Unavailable' : number(gpu.vram_free_mib / 1024) + ' GiB free',
      status:gpu.vram_free_mib == null ? 'skip' : 'pass'},
    {title:'Memory',value:gb(ram.class_gb || ram.total_gib), status:ram.total_gib ? 'pass' : 'fail'},
    {title:'Processor',value:cpu?.name, status:cpu?.name ? 'pass' : 'skip'},
    {title:'Container engine',value:engine.selected, status:engine.ready ? 'pass' : 'fail'}
  ];
}
const limits = {
  repeated_output: ['Repeated output', 'Stop a reply after the same block of text comes this many times in a row. Short blocks need more, long ones fewer.'],
  identical_tool_calls: ['Identical tool calls', 'Stop an agent after this many identical calls in a row that all got the same result.'],
  empty_replies: ['Empty replies', 'Stop an agent after this many replies in a row with no text and no tool call.']
};
function protection({limits: saved, ranges}, draft) {
  return `<form class="health protection" data-protection>
      <h2>Loop protection</h2>
      <p class="diagnostic-help">Ends only the request that is stuck. The model stays loaded. Set a limit to 0 to turn it off.</p>
      ${Object.entries(limits).map(([name,[title,help]]) => `<label class="line row"><span>${title}<small>${help} ${ranges[name].min}–${ranges[name].max}, or 0.</small></span>
        <input class="field" type="number" name="${name}" min="0" max="${ranges[name].max}" required value="${esc(draft?.[name] ?? saved[name])}"></label>`).join('')}
      <div class="actions end" ${draft ? '' : 'hidden'}>${button('protection-reset','Discard')}<button class="primary" data-action="protection" data-write disabled>Save</button></div>
    </form>`;
}
export const healthTools = () => `<div class="actions">${mutate('diagnostics', 'Check setup', 'basic')}${mutate('diagnostics', 'Deep check', 'deep')}</div>`;
export function updateNotice(update) {
  if (update?.status !== 'available') return '';
  const help = update.package === 'AppImage' ? 'Download the new AppImage, quit the app and replace the old file at the same path.'
    : update.package === 'release' ? 'Choose your Linux package on GitHub.'
    : 'Open the downloaded .' + update.package + ' in your software installer, then reopen RDNA4 Lab.';
  return `<div class="notice line"><div>RDNA4 Lab ${esc(update.version)} is available<small>${esc(help)}</small></div>
    <a class="button primary" target="_blank" rel="noopener noreferrer" href="${esc(update.url)}">Update ${icon('external')}</a></div>`;
}
function desktop(d) {
  if (!d) return '';
  const toggle = (name, text, help) => `<div class="line row"><div>${text}<small>${help}</small></div>
    <button type="button" data-write disabled data-action="preference" data-id="${name}"
      aria-label="${text}" aria-pressed="${!!d[name]}">${d[name] ? 'On' : 'Off'}</button></div>`;
  const status = {current:'Up to date', checking:'Checking for updates…', offline:'Couldn’t check for updates', manual:'Source checkout'};
  return `<section class="health desktop"><h2>Desktop</h2>
    ${toggle('idle', 'Free memory after 15 minutes of inactivity', 'The next request reloads the model. Stop and Pause keep it off.')}
    ${d.login_supported ? toggle('login', 'Start at login', 'Run RDNA4 Lab in the background without opening a browser.') : ''}
    ${d.login ? toggle('restore', 'Restore the last model at login', 'Only if you left it running and its files are still here.') : ''}
    <div class="line row"><div>RDNA4 Lab ${esc(d.installed)}<small>${status[d.update.status] || 'Update available'}</small></div>
      ${d.update.status === 'available' ? '' : mutate('updates', 'Check for updates')}</div></section>`;
}
function downloads(s, storage) {
  if (!storage.downloads?.length) return '';
  const stopped = ['stopped', 'failed'].includes(s.active?.state);
  const size = bytes => bytes >= 1e9 ? gb(bytes / 1e9) : bytes >= 1e6 ? number(bytes / 1e6) + ' MB' : number(bytes / 1e3) + ' KB';
  return `<ul class="report">${storage.downloads.map(item => `<li class="line row">
    <div>${esc(item.names[0])}${item.names.length > 1 ? `<small>Also used by ${esc(item.names.slice(1).join(', '))}</small>` : ''}</div>
    <div class="actions">${item.managed ? `<span>Frees about ${size(item.bytes)}</span>${stopped ? mutate('delete','Delete…',item.id) : ''}`
      : 'Unverified files · kept in place'}</div></li>`).join('')}</ul>
    <div class="line row storage"><small>${!stopped ? 'Stop the model first to move or delete downloads.'
      : !storage.move_bytes ? 'Moving requires verified downloads for every model.' : 'Shared files stay until the last model using them is deleted.'}</small>
    ${stopped && storage.move_bytes ? mutate('move','Move downloads…') : ''}</div>`;
}
export const exl3Defaults = {
  gpu_optimizations:true, hip_memory_caching:true, speculative_decoding:true, limit_context_64k:false
};
function exl3Settings(s) {
  if (!s.models.some(m => m.backend === 'tabby')) return '';
  const changed = Object.keys(exl3Defaults).some(key => s.system[key] !== exl3Defaults[key]);
  const active = s.active;
  const running = active?.state === 'ready' && active.exl3;
  const model = s.models.find(m => m.id === active?.id);
  const toggle = (key, title, help) => {
    const id = key.replaceAll('_', '-');
    return `<label class="line row" for="${id}">
      <span>${title}<small id="${id}-help">${help}</small></span>
      <input id="${id}" type="checkbox" role="switch" data-action="exl3-setting" data-id="${key}" data-write disabled
        aria-label="${title}" aria-describedby="${id}-help" ${s.system[key] ? 'checked' : ''}>
    </label>`;
  };
  const on = value => value ? 'on' : 'off';
  return `<section class="health exl3-settings">
    <div class="line"><h2>EXL3 troubleshooting</h2>
      ${changed ? mutate('exl3-reset','Restore defaults') : ''}</div>
    <p class="diagnostic-help">Change one setting at a time, restart and retry the same prompt. Resume keeps the paused settings.</p>
    ${toggle('gpu_optimizations','GPU optimizations for EXL3','Turn off optional GPU optimizations to check for freezes or wrong answers.')}
    ${toggle('speculative_decoding','Speculative decoding','Turn off to test without a drafter on Glimmer, Qwen4 256k and NemoChonk.')}
    ${toggle('limit_context_64k','Limit context to 64k','Reduces memory use on larger presets. Smaller contexts and Qwen4 1M stay unchanged.')}
    ${toggle('hip_memory_caching','HIP memory caching','Turning this off bypasses the Desktop VRAM limit and can slow replies considerably.')}
    <div class="line storage">
      <small role="status">${running ? `<strong>Running · ${esc(modelName(model))}</strong><br>${active.context ? Math.round(active.context / 1024) + 'k · ' : ''}Optimizations ${on(running.gpu_optimizations)} · Drafting ${on(running.speculative_decoding)} · HIP cache ${on(running.hip_memory_caching)}`
          : 'Saved settings apply on the next EXL3 start. Radiance is unaffected.'}</small>
      ${running && active.mode && !active.draining ? mutate('restart','Restart model',active.id) : ''}
    </div>
  </section>`;
}

export function settings(s) {
  const {storage, blockers = [], gpu, cpu} = s.system;
  const rows = s.report?.checks || [];
  const issues = blockers.filter(b => !rows.some(row => row.id === b.code));
  const overall = results[s.report?.overall];
  return `${exl3Settings(s)}
    <section class="health">
      <h2>Storage</h2>
      <div class="line row storage"><div class="identity">${icon('folder')}<code>${esc(storage.models_dir)}</code></div>
        <div class="actions"><span>${esc(storage.kind?.toUpperCase())} · ${gb(storage.free_gb)} free${storage.writable ? '' : ' · Read only'}</span>
        ${mutate('folder', 'Change…')}</div></div>
      ${downloads(s, storage)}
    </section>
    ${s.demo || !s.writable ? '' : `<section class="health">
      <h2>Phone access</h2>
      <p class="diagnostic-help">Devices signed in to your Tailscale account can see activity and control models until you turn this off or quit RDNA4 Lab.</p>
      <div class="line row storage">
        ${s.phoneURL ? `<code>${esc(s.phoneURL)}</code>
          <div class="actions">${button('copy-command','Copy link',s.phoneURL)}${mutate('phone','Turn off','off')}</div>`
          : `<span>Off</span>${mutate('phone','Turn on with Tailscale','on')}`}
      </div>
    </section>`}
    ${desktop(s.system.desktop)}
    ${protection(s.protection, s.limitDraft)}
    <section class="health">
      <div class="line"><h2>System health ${overall ? badge(overall[0]) : ''}</h2>
        ${s.report?.report_id ? mutate('report','View report') : button('refresh','Refresh hardware','','quiet')}</div>
      <p class="diagnostic-help">Deep check also sends a coding request and a tool call to the running model.</p>
      <ul class="report">${[...issues,...(rows.length ? rows : hardware(s.system))].map(check).join('')}</ul>
    </section>
    <details class="logs"><summary>${icon('chevron')}Logs</summary>
      <p>${esc(cpu?.name)} · ${esc(cpu?.simd)} · ${esc(gpu.name)} · ${esc(gpu.gfx)}</p>
      ${[...s.jobs.values()].reverse().map(j => `<div class="line row"><span>${esc([plain(j.kind),j.target,plain(j.state)].filter(Boolean).join(' · '))}</span>
        ${button('logs','View logs',j.id)}</div>`).join('') || '<p>No jobs yet.</p>'}
    </details>`;
}
export function folderList(data) {
  const entries = data.parent == null ? data.entries : [{path:data.parent,name:'↑ Parent folder'}, ...data.entries];
  return `<p>${esc(data.kind?.toUpperCase())} · ${gb(data.free_gb)} free · ${data.writable ? 'Writable' : 'Read only'}</p>
    <div class="folders">${entries.map(e => button('directory', e.name, e.path, 'quiet')).join('') || 'Empty folder'}</div>
    ${data.kind !== 'ssd' ? '<p>An SSD is recommended for faster loading.</p>' : ''}`;
}

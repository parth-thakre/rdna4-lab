// Loaded exclusively by ?demo=1. All changes live in memory until reload.
const system = {
  onboarding_complete: false,
  gpu_optimizations:true, hip_memory_caching:true, speculative_decoding:true, limit_context_64k:false,
  gpu: {found:true, supported:true, name:'Radeon RX 9070 XT', gfx:'gfx1201', vram_total_mib:16304, vram_free_mib:16247, held_mib:57},
  ram: {class_gb:32, total_gib:30.2}, cpu: {name:'Ryzen 7 9700X', simd:'avx512-vbmi'},
  storage: {models_dir:'/home/demo/Models', kind:'ssd', writable:true, free_gb:412},
  engine: {ready:true, selected:'Podman'}, blockers: [],
  recommendation: {profile_id:'glimmer-256k', mode:'desktop', fit:'tight', reasons:['Two slots share 128k. Leaves 2 GiB for desktop apps.']}
};
const default_mode = system.recommendation.mode;
function recipe(k, slots, fit, note, env = {CTX:k + 'k'}, speed = {}) {
  return {...speed, supported:fit !== 'none', context:k * 1024 - 256, slots, fit, note, env, fit_reason:fit === 'good' ? null : note};
}
// Demo metadata mirrors the catalog without requiring a running server.
const specs = {
  'qwen4-radiance-iq4r-256k': ['qwen4-35b-a3b', 32, 24, 24, 2048, 128],
  'qwen4-radiance-iq3r-256k': ['qwen4-35b-a3b', 32, 24, 24, 2048, 128],
  'glimmer-radiance-256k': ['glimmer-coder393', 32, 10, 10, 2048, 128],
  'breadchonk-radiance-256k': ['breadchonk-95b', 32, 24, 24, 2048, 128],
  'glimmer-radiance-wave3-512k': ['glimmer-coder393-wave3', 32, 10, 10, 2048, 128],
  'breadchonk-radiance-wave3-512k': ['breadchonk-95b-wave3', 32, 24, 24, 2048, 128],
  'qwen4-256k': ['Qwen4-35B-A3B-EXL3-3.65bpw', 32, 16, 16, 2048, 900],
  'qwen4-1m': ['Qwen4-35B-A3B-EXL3-3.65bpw', 32, 20, 20, null, 150],
  'glimmer-256k': ['Muse-Glimmer-1.5-30B-EXL3-3.0bpw', 16, 6, 6, 2048, 100],
  'glimmer-128k': ['Muse-Glimmer-1.5-30B-EXL3-3.5bpw', 16, 6, 6, 950, 100],
  'qwen38-96k': ['Qwen3.8-27B-EXL3-SC3.0bpw-H4', 16, 6, 6, 2048, 1000],
  'inkling-128k': ['Inkling-2-Mini-EXL3-3.6bpw', 16, 6, 6, 2048, 100],
  'nemochonk-256k': ['NemoChonk-Nano-95B-A7B-EXL3-SC2.60bpw', 32, 27, 27, 2048, 100],
};
const rates = {
  'qwen4-256k': {"desktop":{"direct_tps":134.5,"prefill_tps":2880},"full_gpu":{"direct_tps":160.5,"prefill_tps":3198}},
  'qwen4-1m': {"full_gpu":{"direct_tps":97.6,"prefill_tps":2318}},
  'glimmer-256k': {"desktop":{"direct_tps":118.5,"prefill_tps":1317},"full_gpu":{"direct_tps":112.5,"prefill_tps":1321}},
  'glimmer-128k': {"desktop":{"direct_tps":127.4,"prefill_tps":1318},"full_gpu":{"direct_tps":128.0,"prefill_tps":1314}},
  'qwen38-96k': {"desktop":{"direct_tps":139.1,"prefill_tps":1413},"full_gpu":{"direct_tps":140.1,"prefill_tps":1413}},
  'inkling-128k': {"desktop":{"direct_tps":154.0,"prefill_tps":3323},"full_gpu":{"direct_tps":214.2,"prefill_tps":3313}},
  'nemochonk-256k': {"desktop":{"direct_tps":126.4,"prefill_tps":2635},"full_gpu":{"direct_tps":143.7,"prefill_tps":3088}},
  'qwen4-radiance-iq4r-256k': {"desktop":{"speed_tps":191.4,"direct_tps":192.9,"prefill_tps":2655},"full_gpu":{"direct_tps":224.6,"prefill_tps":3012}},
  'qwen4-radiance-iq3r-256k': {"desktop":{"speed_tps":208.9,"direct_tps":250.5,"prefill_tps":3073},"full_gpu":{"direct_tps":250.8,"prefill_tps":3169}},
  'glimmer-radiance-256k': {"desktop":{"speed_tps":110.2,"direct_tps":198.1,"prefill_tps":1796},"full_gpu":{"direct_tps":202.8,"prefill_tps":2687}},
  'breadchonk-radiance-256k': {"desktop":{"speed_tps":95.5,"direct_tps":95.9,"prefill_tps":2473},"full_gpu":{"direct_tps":122.3,"prefill_tps":2658}},
  'glimmer-radiance-wave3-512k': {"desktop":{"speed_tps":148.2,"direct_tps":252.2,"prefill_tps":1680},"full_gpu":{"direct_tps":256.5,"prefill_tps":2280}},
  'breadchonk-radiance-wave3-512k': {"desktop":{"speed_tps":92.4,"direct_tps":95.1,"prefill_tps":1573},"full_gpu":{"direct_tps":116.9,"prefill_tps":1735}},
};
const models = [
  ['nemochonk-256k', 'NemoChonk 95B', 34.6, 101.0,
    recipe(256, 2, 'tight', 'Two slots share 256k. Leaves 2 GiB for desktop apps.', {CTX:'256k', SPLIT:'400', CHUNK:'4096', DRAFT:'dflash2-tlwu', EXL3_DESKTOP:'1'}, {speed_tps:106.3}),
    recipe(512, 2, 'tight', 'Two slots share 512k. Close other apps first.', {CTX:'512k', SPLIT:'400', CHUNK:'8192', DRAFT:'dflash2-tlwu'})],
  ['glimmer-256k', 'Muse-Glimmer 1.5', 16.3, 95.6,
    recipe(128, 2, 'tight', system.recommendation.reasons[0], {CTX:'128k', EXL3_DESKTOP:'1'}, {speed_tps:91.5}),
    recipe(256, 2, 'tight', 'Fills the card at full context.')],
  ['glimmer-128k', 'Muse-Glimmer 1.5 · 3.5bpw', 18.2, 101.0,
    recipe(64, 2, 'tight', 'For a light desktop using up to 950 MB.', undefined, {speed_tps:101.0}),
    recipe(128, 2, 'good', 'Full context with higher precision weights.')],
  ['qwen38-96k', 'Qwen3.8 27B', 14.3, 104.5,
    recipe(56, 3, 'good', 'Three slots share 56k. Leaves 2 GiB for desktop apps.', {CTX:'56k', EXL3_DESKTOP:'1'}),
    recipe(128, 3, 'good', 'Longer context on a free card.', {CTX:'128k'}, {speed_tps:117.2})],
  ['inkling-128k', 'Inkling 2 Mini', 13.3, 170.8,
    recipe(32, 1, 'tight', 'One 32k slot with MTP drafting. Leaves 2 GiB for desktop apps.', {CTX:'32k', BATCH:'1', DRAFT:'mtp', EXL3_DESKTOP:'1'}, {speed_tps:124.7}),
    recipe(128, 3, 'good', 'DFlash2 drafting with up to three requests at once.', {BATCH:'3', DRAFT:'dflash2'})],
  ['qwen4-256k', 'Qwen4 35B', 39.6, 115.2,
    recipe(256, 4, 'good', 'Four slots share 256k. Leaves 2 GiB for desktop apps.', {SPLIT:'160', EXL3_DESKTOP:'1'}, {speed_tps:78.4}),
    recipe(256, 4, 'good', '128 experts per layer in RAM on a free card.', {SPLIT:'128'})],
  ['qwen4-1m', 'Qwen4 35B · 1M', 39.6, 67.6,
    recipe(1024, 1, 'none', '1M context requires Full GPU and a free card.', {}),
    recipe(1024, 1, 'good', '1M context for a single request on a free card.', {CTX:'1m', SPLIT:'240'})],
  ...[
    ['qwen4-radiance-iq4r-256k', 'Qwen4 35B · Radiance IQ4R', 43.5, 200.4, 256, 1, 256],
    ['qwen4-radiance-iq3r-256k', 'Qwen4 35B · Radiance IQ3R', 40.7, 214.2, 256, 1, 256],
    ['glimmer-radiance-256k', 'Glimmer 1.5 · Radiance Coder393', 17.9, 136.9, 256, 1, 96],
    ['breadchonk-radiance-256k', 'Breadchonk 95B · Radiance v3', 39.9, 105.8, 256, 1, 128],
    ['glimmer-radiance-wave3-512k', 'Glimmer 1.5 · Radiance Wave 3', 17.9, 162.4, 512, 2, 128],
    ['breadchonk-radiance-wave3-512k', 'Breadchonk 95B · Radiance Wave 3', 39.9, 111.0, 512, 1, 256]
  ].map(([id, name, size, speed, k, slots, desktopK]) => [
    id, name, size, speed,
    {...recipe(desktopK, slots, 'tight', 'Leaves 2 GiB for desktop apps.', {RADIANCE_DESKTOP:'1'}), context:desktopK * 1024},
    {...recipe(k, slots, 'tight', k === 512 ? 'On-demand vision. Use a local NVMe SSD.' : 'Text only. Use a local NVMe SSD.', {}), context:k * 1024}, 'radiance'
  ])
].map(([id,name,download_gb,speed_tps,desktop,full_gpu,backend = "tabby"]) => {
  const [served_model, min_ram_gb, desktopRAM, fullRAM, desktopVRAM, fullVRAM] = specs[id];
  const draft = id.startsWith('nemochonk') || id.startsWith('breadchonk') ? 'mtp' : 'dflash2';
  const modes = {
    desktop:{speed_tps, ...rates[id].desktop, free_ram_gib:desktopRAM, max_held_mib:desktopVRAM, draft:desktop.env.DRAFT || draft, ...desktop},
    full_gpu:{speed_tps, ...rates[id].full_gpu, free_ram_gib:fullRAM, max_held_mib:fullVRAM, draft:full_gpu.env.DRAFT || draft, ...full_gpu}
  };
  return {id,name,backend,download_gb,served_model,min_ram_gb,vision:backend === 'radiance' ? id.includes('-wave3-') : id !== 'qwen4-1m',tools:true,downloaded:false,
    recommended:id === system.recommendation.profile_id, ...modes[default_mode], modes};
});
let active = {state:'stopped'};
const search = {id:'searxng', name:'SearXNG', state:'not_installed', owned:false, actions:['install','connect']};
const apps = [
  {id:'open-webui', name:'Open WebUI', state:'running', owned:true, share:'off',
    wired:{model:true, executor:false, search:'off'}, actions:['open','stop','configure'], url:'http://127.0.0.1:3080',
    credentials_once:{email:'demo@localhost.test', password:'demo-only-password'}},
  {id:'executor', name:'Executor.sh', state:'external', owned:false, actions:['open','connect'],
    notice:'You already have Executor. It won’t be changed.', url:'http://127.0.0.1:4312',
    commands:[{label:'Connect Claude Code', command:'claude mcp add --scope user executor -- /home/demo/.local/bin/executor mcp'}]},
  search,
  {id:'hermes', name:'Hermes Agent', state:'installed', owned:true, actions:['configure'],
    wired:{model:true, mode:'default', executor:false, search:'off'}},
  {id:'openclaw', name:'OpenClaw', state:'external', owned:false, actions:['configure'],
    wired:{model:true, mode:'add', executor:true, search:'off'}}
];
function runSearch() {
  Object.assign(search, {state:'running', owned:true, actions:['open','stop'], url:'http://127.0.0.1:8080', notice:null});
}
// What an app was like before the user connected their own.
const unlinked = new Map();
const tasks = [];
const report = {report_id:'demo',checks:[
  {title:'GPU and driver',status:'pass'}, {title:'Container engine',status:'pass'},
  {title:'Kernel logs',status:'skip',detail:'This account cannot read the kernel log.'}
]};
const protection = {limits:{repeated_output:7, identical_tool_calls:6, empty_replies:4},
  ranges:{repeated_output:{default:7,min:4,max:20}, identical_tool_calls:{default:6,min:3,max:100}, empty_replies:{default:4,min:2,max:100}}};
let tick = 0;
let stopped = -1;
function usage() {
  const paused = active.state === 'paused';
  const model = paused ? null : models.find(m => m.id === active.id);
  const state = paused ? 'paused' : active.state === 'draining' ? 'draining' : !model ? 'off' : tick % 18 < 10 ? 'generating' : tick % 18 < 15 ? 'idle' : 'reading';
  const base = model?.modes[active.mode]?.speed_tps || 126;
  const running = state === 'generating' && stopped !== Math.floor(tick / 18)
    ? [{id:'demo-' + Math.floor(tick / 18), client:'opencode', elapsed_s:tick % 18}] : [];
  return {model:model || (paused ? models.find(m => m.id === active.id) : null),state,running, speed:{now_tps:base + 2.4 * Math.sin(Math.max(0, tick - 3)), last_tps:model ? base - 2 : null, prefill_pct:42},
    hour:!model && !tasks.some(t => t.kind === 'start_model' && t.state === 'succeeded')
      ? {tokens:0,requests:0,generated:0,read:0,buckets:Array(12).fill(0)}
      : {tokens:48210,requests:23,generated:31200,read:17010,buckets:[1100,2800,1200,5400,3300,1800,8100,6900,4210,7700,2100,3600]},
    server:{on_s:model ? 15120 + tick : 0, active_pct:model ? 18.4 : 0, observed_pct:100},
    gpu:{vram_used_mib:!model ? 57 : active.mode === 'desktop' ? 14040 : 14790,vram_total_mib:16304,temp_c:model ? 71 : 41}};
}
const backups = new Map();
export async function request(path, body) {
  const [area,id,action] = path.split('?')[0].split('/');
  if (!body) {
    if (area === 'system' && id === 'folders') {
      const folder = new URLSearchParams(path.split("?")[1]).get("path") || "/";
      return {path:folder,parent:folder === '/' ? null : folder.slice(0,folder.lastIndexOf('/')) || '/', free_gb:412,kind:'ssd',writable:folder !== '/',
        entries:['Models','Downloads'].map(name => ({name,path:folder.replace(/\/$/,'') + '/' + name}))};
    }
    if (area === 'diagnostics') {
      const flags = flags => ['gpu_optimizations','hip_memory_caching','speculative_decoding']
        .map(key => key.replaceAll('_',' ') + (flags[key] ? ' on' : ' off')).join(', ');
      return 'EXL3 demo · GPU ready · Container engine ready · Kernel logs skipped\n' +
        'Next start: ' + flags(system) + ', context limit ' + (system.limit_context_64k ? '64k' : 'preset') +
        (active.exl3 ? '\n' + active.state + ': ' + flags(active.exl3) + ', context ' + Math.round(active.context/1024) + 'k' : '');
    }
    if (action === 'logs') return {lines:['Checking requirements','Running in demo mode']};
    return structuredClone({'system/auth':{writable:true}, 'system/detect':system, models:{active,models,default_mode}, apps:{apps},
      jobs:{jobs:tasks}, 'usage/bar':usage(), protection}[path.split('?')[0]]);
  }
  if (area === 'system') {
    if (id === 'storage') system.storage.models_dir = body.models_dir;
    else if (id === 'exl3-settings') Object.assign(system, body);
    else system.onboarding_complete = true;
  }
  if (area === 'diagnostics') return report;
  if (area === 'protection') {
    Object.assign(protection.limits, body);
    return structuredClone(protection);
  }
  if (area === 'requests') stopped = Number(id.split('-')[1]);
  if (area === 'jobs') {
    const task = tasks.find(t => t.id === id);
    task.state = 'cancelled';
    if (task.kind === 'pause_model') active.state = 'ready';
  }
  if (area === 'apps') {
    const app = apps.find(a => a.id === id);
    const web = id === 'open-webui';
    if (action === 'connect') {
      if (!/^https?:\/\/[^/@\s]+(\/[^?#\s]*)?$/.test(body.url || '')) {
        throw Object.assign(new Error('Enter the app’s address, such as http://127.0.0.1:3000'), {status:400,code:'bad_request'});
      }
      unlinked.set(id, structuredClone(app));
      delete app.commands;
      Object.assign(app, {state:'running', owned:false, connected:true, url:body.url.replace(/\/$/, ''), notice:null,
        actions:web ? ['open','configure','disconnect'] : ['open','disconnect']});
    } else if (action === 'disconnect') {
      for (const key of Object.keys(app)) delete app[key];
      Object.assign(app, unlinked.get(id));
    } else if (action === 'acknowledge') delete app.credentials_once;
    else if (action === 'configure') {
      const before = {...app.wired, share:app.share};
      const {confirm, share, ...settings} = body;
      if (settings.search === 'unchanged') delete settings.search;
      const after = {...settings, share};
      const changes = Object.keys(after).filter(key => before[key] !== after[key])
        .map(key => ({target:app.name,key,from:before[key],to:after[key]}));
      const startSearch = settings.search === 'searxng' && search.state !== 'running';
      if (startSearch) changes.unshift({target:'SearXNG',key:'Companion copy',from:search.owned ? 'Stopped' : 'Not installed',to:'Running'});
      if (web && app.notice && !changes.length) changes.push({target:app.name,key:'Connection',from:'Needs attention',to:'Check again'});
      if (path.includes('dry_run')) return {backup:!web, changes};
      if (share === 'lan' && app.share !== 'lan' && !confirm.includes('lan_http_warning')) {
        throw Object.assign(new Error('Anyone on your network can reach the sign-in page. HTTP is unencrypted, so others could read passwords and chats. You may need to open port 3080 in your firewall. Tailscale is safer.'),
          {status:409,code:'needs_confirm',confirm_code:'lan_http_warning',action:{label:'Share anyway'}});
      }
      if (startSearch) runSearch();
      if (web) {
        app.share = share;
        app.share_url = {lan:'http://192.168.1.20:3080', tailscale:'https://demo.example.test'}[share];
        app.state = 'running';
        app.notice = null;
      } else {
        backups.set(id, structuredClone(app.wired));
        app.actions = ['configure','undo'];
      }
      Object.assign(app.wired, settings);
    } else if (action === 'undo') {
      app.wired = backups.get(id);
      app.actions = ['configure'];
    } else if (id === 'searxng' && action !== 'stop') runSearch();
    else {
      app.state = action === 'stop' ? 'stopped' : 'running';
      app.actions = action === 'stop' ? ['start'] : web ? ['open','stop','configure'] : ['open','stop'];
    }
  }
  if (area === 'models') {
    if (id === 'stop') active = {state:'stopped'};
    else if (id === 'pause') {
      const waiting = tasks.find(t => t.kind === 'pause_model' && ['queued','running'].includes(t.state));
      if (waiting) return Object.assign(waiting, {step:9}), {job_id:waiting.id};
      if (usage().state !== 'idle' && !body.when) {
        throw Object.assign(new Error('2 requests are still running.'), {status:409,code:'needs_confirm',choices:['finish','now'],requests:2});
      }
      const job_id = String(tasks.length + 1);
      tasks.push({id:job_id,target:active.id,kind:'pause_model',state:'queued',phase:'draining',step:body.when === 'finish' ? 0 : 9});
      active.state = 'draining';
      return {job_id};
    } else if (id === 'resume') {
      const job_id = String(tasks.length + 1);
      tasks.push({id:job_id,target:active.id,kind:'start_model',mode:active.mode,state:'queued',resume:true});
      return {job_id};
    }
    else {
      const m = models.find(m => m.id === id);
      if (action === 'start' && !system.hip_memory_caching && m.modes[body.mode].env.EXL3_DESKTOP === '1' && !body.confirm.includes('uncached_hip')) {
        throw Object.assign(new Error('PyTorch cannot reserve 2 GiB for your desktop with HIP memory caching off.'),
          {status:409,code:'needs_confirm',confirm_code:'uncached_hip',action:{label:'Start without caching'}});
      }
      const confirmation = !m.downloaded ? 'large_download' : active.state === 'ready' ? 'replace_running' : null;
      if (action === 'start' && confirmation && !body.confirm.includes(confirmation)) {
        const current = models.find(item => item.id === active.id);
        throw Object.assign(new Error(m.downloaded ? current.name + ' will stop first.' : 'Download ' + m.download_gb + ' GB to ' + system.storage.models_dir + '?'),
          {status:409,code:'needs_confirm',confirm_code:confirmation});
      }
      const job_id = String(tasks.length + 1);
      tasks.push({id:job_id,target:id,kind:action + '_model',mode:body.mode,state:'queued'});
      return {job_id};
    }
  }
  return {};
}
export function subscribe(path, handlers) {
  if (path === 'stream') {
    const timer = setInterval(() => { tick++; handlers.bar(usage()); }, 1000);
    return () => clearInterval(timer);
  }
  const job = tasks.find(t => t.id === path.split('/')[1]);
  const m = models.find(item => item.id === job.target);
  if (job.kind === 'pause_model') {
    const timer = setInterval(() => {
      if (job.state === 'cancelled') return handlers.done({...job});
      job.state = 'running';
      const left = job.step < 5 ? 2 : 1;
      if (++job.step < 9) return handlers.progress(Object.assign(job, {message:`Waiting for ${left} request${left === 1 ? '' : 's'} to finish`}));
      if (job.step < 12) {
        active.state = 'pausing';
        return handlers.progress(Object.assign(job, {phase:'pausing',cancellable:false,message:'Freeing the graphics card'}));
      }
      job.state = 'succeeded';
      job.message = m.name + ' is paused';
      active = {...active, state:'paused', summary:`${active.mode === 'desktop' ? 'Desktop headroom' : 'Full GPU'} · ${Math.round(active.context / 1024)}k context · ${active.slots} slot${active.slots === 1 ? '' : 's'}`};
      handlers.done({...job});
    }, 600);
    return () => clearInterval(timer);
  }
  let step = m.downloaded ? 9 : 0;
  const timer = setInterval(() => {
    if (job.state === 'cancelled') return handlers.done(job);
    job.state = 'running';
    job.phase = step < 2 ? 'pulling_image' : step < 9 ? 'downloading_model' : 'loading_model';
    job.total_bytes = job.phase === 'downloading_model' ? m.download_gb * 1e9 : null;
    job.done_bytes = job.total_bytes ? job.total_bytes * (step-2) / 6 : null;
    job.bytes_per_s = 85000000;
    job.eta_s = (job.total_bytes - job.done_bytes) / job.bytes_per_s;
    if (++step <= (job.kind === 'start_model' ? 11 : 9)) return handlers.progress({...job});
    job.state = 'succeeded';
    m.downloaded = true;
    const shared = [['qwen4-256k', 'qwen4-1m'], ['glimmer-radiance-256k', 'glimmer-radiance-wave3-512k'],
      ['breadchonk-radiance-256k', 'breadchonk-radiance-wave3-512k']].find(group => group.includes(m.id));
    if (shared) models.filter(item => shared.includes(item.id)).forEach(item => item.downloaded = true);
    if (job.kind === 'start_model') {
      if (job.resume) active.state = 'ready';
      else {
        const recipe = m.modes[job.mode];
        active = {state:'ready',id:m.id,mode:job.mode,context:recipe.context,slots:recipe.slots};
        if (m.backend === 'tabby') {
          active.exl3 = {gpu_optimizations:system.gpu_optimizations,hip_memory_caching:system.hip_memory_caching,
            desktop_limit_requested:recipe.env.EXL3_DESKTOP === '1',
            speculative_decoding:system.speculative_decoding || ['inkling-128k','qwen38-96k','qwen4-1m'].includes(m.id)};
          if (system.limit_context_64k && m.id !== 'qwen4-1m') active.context = Math.min(active.context, 64*1024-256);
        }
      }
      tick = 0;
    }
    handlers.done({...job});
  }, 600);
  return () => clearInterval(timer);
}

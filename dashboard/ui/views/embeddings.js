import { $, badge, button, commandBlock, dialog, esc, feedback, icon } from '../elements.js';
import { modelLogo } from './models.js';

const catalog = [
  {id:'embeddinggemma2-bf16', name:'EmbeddingGemma 2', size:'1.50 GB', dimensions:'768', format:'BF16',
    inputs:'Text, images, audio and video', note:'Search across different types of files with one model.'},
  {id:'qwen3-embedding-0.6b-iq8r', name:'Qwen3-Embedding 0.6B', size:'936 MB', dimensions:'1,024', format:'IQ8R',
    inputs:'Text and code', note:'The smallest download for searching documents and source code.'},
  {id:'qwen3-embedding-4b-iq8r', name:'Qwen3-Embedding 4B', size:'5.40 GB', dimensions:'2,560', format:'IQ8R',
    inputs:'Text and code', note:'The larger Qwen model uses more memory and produces longer vectors.'}
];

// Curated examples, independent of the preview model. No similarity scores or inference.
const examples = [
  {label:'Gaming', query:'How can I make room for a game?', title:'Pause for gaming',
    passage:'Pause the model to free its VRAM and RAM. RDNA4 Lab keeps the API address available until you resume.'},
  {label:'Phone access', query:'Can I switch models from the couch?', title:'Open the dashboard on your phone',
    passage:'Turn on phone access in Health, then open the private link on your phone with Tailscale connected.'},
  {label:'Coding tools', query:'How do I use the model in my editor?', title:'Connect your apps',
    passage:'Copy the base URL and model ID from Local API. The same ID works when you switch chat models.'}
];

function row(model, downloaded, active, featured) {
  const running = model === active;
  const label = running ? 'Stop' : !downloaded ? 'Download' : active ? 'Switch' : 'Start';
  const logo = model.id.startsWith('qwen') ? modelLogo(model.id) :
    '<svg aria-hidden="true" viewBox="0 0 24 24"><path fill="#4285f4" d="M12 1 23 8 12 15 1 8Z"/><path fill="#75baff" d="M1 11 12 18 23 11v5L12 23 1 16Z"/></svg>';
  return `<div class="model${running ? ' running' : ''}">
    <details id="embed-${model.id}">
      <summary><span class="family">${logo}</span>
        <span class="description">
          <span class="identity"><strong>${model.name}</strong>${icon('chevron')}</span>
          <span class="spec"><span>${model.dimensions} dimensions</span> · ${model.format} · ${model.size}</span>
        </span>
      </summary>
      <div class="recipe">
        <strong>${model.inputs}</strong>
        <p>${model.note}</p>
        <div class="line"><code>${model.id}</code>${button('copy-command','Copy ID',model.id,'mini')}</div>
      </div>
    </details>
    <div class="actions" role="group" aria-label="${model.name}">
      ${button('embed-model',label,model.id,model === featured ? 'primary' : '')}
    </div>
  </div>`;
}

function searchExample(example, active, baseURL) {
  const request = active && JSON.stringify({model:active.id, input:example.query, prompt_name:'query'}, null, 2);
  return `<section class="embedding-example" aria-label="Example search">
    <div class="line"><h2>Example search</h2><small>RDNA4 Lab docs</small></div>
    <div class="actions" role="group" aria-label="Example questions">
      ${examples.map((item,i) => `<button type="button" class="mini" data-action="embed-example" data-id="${i}"
        aria-pressed="${example === item}">${item.label}</button>`).join('')}
    </div>
    <div>
      <p class="embedding-query">${icon('search')}${example.query}</p>
      <div class="embedding-result"><small>Matching section</small><strong>${example.title}</strong>
        <p>${example.passage}</p></div>
    </div>
    ${active ? `<details id="embedding-request"><summary>${icon('chevron')}Example API request</summary>
      ${commandBlock({label:'POST ' + baseURL + '/embeddings', command:request})}
      <p class="hint">Preview only. This endpoint isn’t available yet. A search app would compare the returned vector with indexed documents.</p>
    </details>` : ''}
  </section>`;
}

// Keep the whole preview in this tab, separate from real model jobs and application settings.
export function createEmbeddingPreview(baseURL) {
  const downloaded = new Set();
  let active = null;
  let example = examples[0];
  let preferred = 'CPU';

  // The Library preset is only a preview. Follow the actual chat model's mode.
  const fullGPU = s => s.active?.mode === 'full_gpu' && ['starting', 'ready'].includes(s.active.state);
  const device = s => fullGPU(s) ? 'CPU' : preferred;

  function tools(s) {
    return `<div class="segments" role="group" aria-label="Embedding device" aria-describedby="embedding-device-note">
      ${['CPU', 'GPU'].map(name => `<button type="button" data-action="embed-device" data-id="${name}"
        aria-pressed="${device(s) === name}" ${fullGPU(s) ? 'disabled' : ''}>
        ${icon(name === 'CPU' ? 'chip' : 'gpu')}${name}</button>`).join('')}
    </div>`;
  }

  function view(s) {
    const changed = downloaded.size || preferred !== 'CPU' || example !== examples[0];
    const featured = active ? null : catalog.find(m => downloaded.has(m)) || catalog[0];
    const group = (title, models) => models.length ? `<section class="library">
      <h2>${title}</h2>${models.map(m => row(m, downloaded.has(m), active, featured)).join('')}
    </section>` : '';
    return `<div class="embeddings">
      <div class="embedding-intro">
        <div class="line"><h2 class="identity">Embedding models ${badge('Preview')}</h2>
          ${changed ? button('embed-reset','Reset preview','','quiet mini') : ''}</div>
        <p class="spec">Search by meaning. Downloads, model hosting and search results are simulated.</p>
        <p class="spec" id="embedding-device-note">${fullGPU(s)
          ? 'Embeddings use the CPU while chat is in Full GPU mode.' + (preferred === 'GPU' ? ' GPU will resume automatically.' : '')
          : 'Embeddings switch to CPU automatically when chat uses Full GPU.'}</p>
      </div>
      ${group('Running on ' + device(s), active ? [active] : [])}
      ${group('Downloaded', catalog.filter(m => downloaded.has(m) && active !== m))}
      ${group('Available to download', catalog.filter(m => !downloaded.has(m)))}
      ${searchExample(example, active, baseURL)}
    </div>`;
  }

  async function handle(action, id) {
    if (action === 'embed-reset') {
      downloaded.clear();
      active = null;
      preferred = 'CPU';
      example = examples[0];
    } else if (action === 'embed-device') {
      preferred = id;
    } else if (action === 'embed-example') {
      const next = examples[Number(id)];
      if (!next || next === example) return false;
      example = next;
      $('#announcement').textContent = example.title + '. ' + example.passage;
    } else {
      const model = catalog.find(m => m.id === id);
      if (!model) return false;
      if (!downloaded.has(model)) {
        downloaded.add(model);
        feedback('Preview download complete. Select ' + (active ? 'Switch' : 'Start') + ' to use ' + model.name + '.');
      } else if (model === active) {
        active = null;
        feedback('Preview stopped');
      } else {
        if (active && !await dialog('Switch to ' + model.name + '?',
          `<p>Documents indexed with ${esc(active.name)} need to be indexed again with the new model.</p>
          <p>This preview leaves your documents and chat model untouched.</p>`, 'Switch')) return false;
        active = model;
        feedback(model.name + ' is running in preview');
      }
    }
    return true;
  }

  return {view, tools, handle};
}

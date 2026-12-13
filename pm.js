// PM phone screen: ask for a machine, answer yes/no, see what's happening.
const TYPE_LABEL = {excavator: 'Excavator', dozer: 'Dozer', 'wheel loader': 'Wheel loader', 'skid steer': 'Skid steer', roller: 'Roller'};
const SIZES = [['', 'Any size'], ['10', '10 t+'], ['20', '20 t+'], ['30', '30 t+'], ['40', '40 t+']];
const STATUS_PILL = {open: ['Finding a machine', 'info'], asking: ['Confirming', 'info'], holding: ['Lined up', 'warn'],
                     dispatched: ['On the way', 'ok'], waiting: ['Waiting', 'warn'], done: ['Delivered', 'ok'], cancelled: ['Cancelled', '']};
const STEP = {open: 1, asking: 1, waiting: 1, holding: 2, dispatched: 3, done: 4};
let form = {};

function render(s) {
  const prompts = s.prompts.map(p => `
    <div class="card hot"><div class="big" style="font-size:18px">${esc(p.question)}</div>
      <div class="row" style="margin-top:12px"><button class="btn yes huge" style="flex:1" data-ans="${p.id}" data-yes="1">Yes</button>
      <button class="btn no huge" style="flex:1" data-ans="${p.id}" data-yes="0">No</button></div></div>`).join('');
  const reqs = s.requests.map(r => {
    const [label, kind] = STATUS_PILL[r.status] || [r.status, ''];
    const n = STEP[r.status] || 0;
    const driver = r.driver ? `<div class="row" style="margin-top:10px"><span class="small muted">Driver ${esc(r.driver.name)}</span>
        <a class="btn sm" href="${telHref(r.driver.phone)}">Call</a><a class="btn sm" href="${smsHref(r.driver.phone)}">Text</a></div>` : '';
    return `<div class="card"><div class="row sp"><b>${esc(r.title)} · ${esc(r.site)}</b>${pill(label, kind)}</div>
      <div class="small muted">Needed ${esc(r.needed_label)}</div>
      <div class="steps">${[1,2,3,4].map(i => `<b class="${i <= n ? 'on' : ''}"></b>`).join('')}</div>
      <div style="margin-top:6px">${esc(r.text)}</div>${driver}
      ${r.can_cancel ? `<div style="margin-top:6px"><button class="link small" data-cancel="${r.id}">Cancel this request</button></div>` : ''}</div>`;
  }).join('') || '<div class="empty">No requests yet. Tap the button above when you need something.</div>';
  const machines = s.machines.map(m => `<div class="card row sp"><div><b>${esc(m.code)}</b> ${esc(m.name)}<div class="small muted">${esc(m.site || '')}</div></div>
      ${m.status === 'working' ? `<button class="btn sm" data-free="${m.id}">I'm done with it</button>` :
        `<span class="row">${pill('Available', 'ok')}<button class="link small" data-work="${m.id}">Still using</button></span>`}</div>`).join('');
  const inbox = s.inbox.length ? `<details style="margin-top:6px"><summary class="muted small" style="cursor:pointer">Recent messages (${s.inbox.length})</summary>${
    s.inbox.map(m => `<div class="msg out"><div class="small muted">${esc(m.ts)}</div>${esc(m.body)}</div>`).join('')}</details>` : '';
  $('#app').innerHTML = installBanner() + `
    <button class="btn pri block huge" id="new" style="margin-top:14px">+ Request equipment</button>
    ${prompts ? '<h2>Needs your answer</h2>' + prompts : ''}
    <h2>My requests</h2>${reqs}
    ${machines ? '<h2>My machines</h2>' + machines : ''}
    ${inbox}`;
  $('#new').onclick = openForm;
  $$('[data-ans]').forEach(b => b.onclick = () => act(b, `/api/prompts/${b.dataset.ans}/answer`, {yes: b.dataset.yes === '1'}));
  $$('[data-cancel]').forEach(b => b.onclick = () => { if (confirm('Cancel this request?')) act(b, `/api/requests/${b.dataset.cancel}/cancel`); });
  $$('[data-free]').forEach(b => b.onclick = () => act(b, `/api/equipment/${b.dataset.free}/status`, {status: 'available'}));
  $$('[data-work]').forEach(b => b.onclick = () => act(b, `/api/equipment/${b.dataset.work}/status`, {status: 'working'}));
}

function pad(n) { return String(n).padStart(2, '0'); }
function localValue(d) { return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; }
function atHour(daysAhead, h) { const d = new Date(); d.setDate(d.getDate() + daysAhead); d.setHours(h, 0, 0, 0); return localValue(d); }

function openForm() {
  const s = STATE;
  form = {category: form.category || '', size: form.size || '', site: form.site || s.me.site_id || (s.sites[0] && s.sites[0].id), when: atHour(1, 7), note: ''};
  const bg = sheet(`<h3>Request equipment</h3><div class="muted small">Dispatch finds the closest machine that fits.</div>
    <label>What do you need?</label><div class="chips" id="cat">${s.categories.map(c => `<button type="button" class="chip" data-v="${esc(c)}">${esc(TYPE_LABEL[c] || c)}</button>`).join('')}</div>
    <label>How big?</label><div class="chips" id="size">${SIZES.map(([v, l]) => `<button type="button" class="chip" data-v="${v}">${l}</button>`).join('')}</div>
    <label for="site">Where?</label><select id="site">${s.sites.map(x => `<option value="${x.id}">${esc(x.name)}</option>`).join('')}</select>
    <label>When do you need it?</label><div class="chips" id="quick"><button type="button" class="chip" data-d="1" data-h="7">Tomorrow 7 AM</button><button type="button" class="chip" data-d="1" data-h="12">Tomorrow noon</button><button type="button" class="chip" data-d="2" data-h="7">In 2 days 7 AM</button></div>
    <input type="datetime-local" id="when" style="margin-top:8px">
    <label for="note">Anything dispatch should know? (optional)</label><textarea id="note" maxlength="300" placeholder="Needs a hammer. Gate code 4411."></textarea>
    <div class="err" id="ferr" role="alert"></div>
    <button class="btn pri block huge" id="send">Send request</button>
    <button class="link" id="x" style="margin-top:6px;width:100%">Cancel</button>`);
  const mark = (id, v) => $$('#' + id + ' .chip', bg).forEach(c => c.classList.toggle('on', c.dataset.v === v));
  mark('cat', form.category); mark('size', form.size);
  $('#site', bg).value = form.site; $('#when', bg).value = form.when;
  $('#cat', bg).onclick = e => { const c = e.target.closest('.chip'); if (c) { form.category = c.dataset.v; mark('cat', form.category); } };
  $('#size', bg).onclick = e => { const c = e.target.closest('.chip'); if (c) { form.size = c.dataset.v; mark('size', form.size); } };
  $('#quick', bg).onclick = e => { const c = e.target.closest('.chip'); if (c) $('#when', bg).value = atHour(+c.dataset.d, +c.dataset.h); };
  $('#x', bg).onclick = closeSheet;
  $('#send', bg).onclick = async e => {
    if (!form.category) { $('#ferr', bg).textContent = 'Pick what you need.'; return; }
    e.target.disabled = true;
    const r = await api('/api/requests', {category: form.category, min_size: form.size, site_id: $('#site', bg).value,
                                           needed_by: $('#when', bg).value, note: $('#note', bg).value});
    if (r.ok) { form.category = ''; form.size = ''; closeSheet(); toast('Request sent. Dispatch is on it.'); refresh(true); }
    else { $('#ferr', bg).textContent = r.error || 'Could not send.'; e.target.disabled = false; }
  };
}
start(render);

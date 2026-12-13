// Dispatcher console: queue of requests, fleet, runs, texts, setup.
const TABS = [['today', 'Today'], ['fleet', 'Fleet'], ['runs', 'Runs'], ['texts', 'Texts'], ['setup', 'Setup']];
const STATUS_KIND = {available: 'ok', working: '', reserved: 'warn', in_transit: 'info', down: 'bad'};
const STATUS_TXT = {available: 'Available', working: 'Working', reserved: 'Held', in_transit: 'In transit', down: 'Down'};
const REQ_PILL = {open: ['Needs a machine', 'bad'], waiting: ['Waiting', 'warn'], asking: ['Asking holder', 'info'],
                  holding: ['Ready to dispatch', 'warn'], dispatched: ['Dispatched', 'ok'], done: ['Delivered', 'ok']};
let tab = (location.hash || '#today').slice(1);
if (!TABS.some(t => t[0] === tab)) tab = 'today';
let textFrom = '';

function needsYou(s) { return s.requests.filter(r => ['open', 'waiting', 'holding'].includes(r.status)).length; }

function render(s) {
  $('#tabs').innerHTML = TABS.map(([k, l]) => {
    const n = k === 'today' ? needsYou(s) : k === 'texts' ? s.review.length : 0;
    return `<button class="${tab === k ? 'on' : ''}" data-tab="${k}">${l}${n ? `<span class="badge">${n}</span>` : ''}</button>`;
  }).join('');
  const view = {today, fleet, runs, texts, setup}[tab];
  $('#app').innerHTML = view(s);
}

// ---------------------------------------------------------------- Today
function candHtml(r) {
  if (!r.candidates || !r.candidates.length) {
    return `<div class="banner" style="background:var(--warnbg);color:var(--warn)">Nothing that fits is free by then. You can tell the PM to wait, add a rental in Fleet, or cancel.</div>`;
  }
  return r.candidates.map(c => `<div class="cand"><div><b>${esc(c.code)}</b> ${esc(c.name)} ${c.rental ? pill('Rental' + (c.rate ? ' $' + c.rate + '/day' : ''), 'warn') : ''}
      <div class="small muted">${esc(c.why)}</div>
      <div class="small muted">${c.miles != null ? c.miles + ' mi · about ' + c.drive_min + ' min' : 'distance unknown (add site coordinates)'}</div></div>
      <button class="btn sm ${c.kind === 'hold' ? 'pri' : ''}" data-do="hold" data-id="${r.id}" data-eq="${c.id}">${c.kind === 'hold' ? 'Hold' : 'Ask ' + esc(c.holder || 'holder')}</button></div>`).join('');
}

function reqCard(r) {
  const [label, kind] = REQ_PILL[r.status] || [r.status, ''];
  let body = '';
  if (r.status === 'open' || r.status === 'waiting') {
    body = (r.last_no ? `<div class="small" style="color:var(--bad);margin:6px 0">${esc(r.last_no)}</div>` : '') + candHtml(r) +
      `<div class="row" style="margin-top:8px"><button class="btn sm" data-do="wait" data-id="${r.id}">${r.status === 'waiting' ? 'Waiting (PM told)' : 'Tell ' + esc(r.requester) + ' to wait'}</button>
       <button class="link small" data-do="cancel" data-id="${r.id}">Cancel request</button></div>`;
  } else if (r.status === 'asking') {
    body = `<div class="banner">Asked <b>${esc(r.asking || 'the holder')}</b> whether ${esc(r.code)} is free. Their answer shows up here.</div>
      <button class="link small" data-do="release" data-id="${r.id}">Never mind, release</button>`;
  } else if (r.status === 'holding') {
    const ds = r.drivers || [];
    body = `<div class="kv"><span>Machine</span><span><b>${esc(r.code)}</b> ${esc(r.ename)}</span><span>From</span><span>${esc(r.plan.from || '')}</span>
        <span>Leave by</span><span>${esc(r.plan.depart)}</span><span>Arrive</span><span>${esc(r.plan.eta)}${r.plan.miles != null ? ' · ' + r.plan.miles + ' mi' : ''}</span></div>
      ${r.plan.late ? `<div class="banner" style="background:var(--warnbg);color:var(--warn)">It can't arrive by ${esc(r.needed_label)}. It will be late.</div>` : ''}
      <label>Driver</label><select data-driver="${r.id}">${ds.map(d => `<option value="${d.id}" data-rig="${esc(d.rig || '')}">${esc(d.name)}${d.clash ? ' (busy then)' : ''}${d.runs_that_day ? ` · ${d.runs_that_day} run${d.runs_that_day > 1 ? 's' : ''} that day` : ''}</option>`).join('')}</select>
      <label>Truck / trailer</label><input data-rig-for="${r.id}" value="${esc((ds[0] && ds[0].rig) || '')}" placeholder="T-22 + lowboy">
      <div class="row" style="margin-top:12px"><button class="btn pri" data-do="dispatch" data-id="${r.id}">Approve and dispatch</button>
      <button class="btn" data-do="release" data-id="${r.id}">Release hold</button></div>`;
  } else if (r.status === 'dispatched' && r.run) {
    body = `<div class="small">${esc(r.code)} · driver <b>${esc(r.run.driver)}</b> · ${r.run.status === 'on_the_way' ? 'on the way, arriving about ' + esc(r.run.eta) : 'leaves ' + esc(r.run.depart) + ', arrives about ' + esc(r.run.eta)}</div>
      ${r.run.status === 'scheduled' ? `<button class="link small" data-do="undo" data-id="${r.run.id}">Undo dispatch</button>` : ''}`;
  } else if (r.status === 'done') {
    body = `<div class="small muted">${esc(r.code)} is on site.</div>`;
  }
  return `<div class="card ${['open', 'holding'].includes(r.status) ? 'hot' : ''}">
    <div class="row sp"><b>${esc(r.title)} · ${esc(r.site)}</b>${pill(label, kind)}</div>
    <div class="small muted">${esc(r.requester)} · needed ${esc(r.needed_label)}${r.source === 'sms' ? ' · by text' : ''}
      ${r.requester_phone ? ` · <a href="${telHref(r.requester_phone)}">${esc(fmtPhone(r.requester_phone))}</a>` : ''}</div>
    ${r.note ? `<div class="small" style="margin-top:4px">“${esc(r.note)}”</div>` : ''}${body}</div>`;
}

function today(s) {
  const grp = (title, list) => list.length ? `<h2>${title}</h2>` + list.map(reqCard).join('') : '';
  const need = s.requests.filter(r => ['open', 'waiting'].includes(r.status));
  const ready = s.requests.filter(r => r.status === 'holding');
  const asking = s.requests.filter(r => r.status === 'asking');
  const moving = s.requests.filter(r => r.status === 'dispatched');
  const done = s.requests.filter(r => r.status === 'done');
  const n = needsYou(s);
  const rev = s.review.length ? `<div class="banner" style="background:var(--warnbg);color:var(--warn)">${s.review.length} text${s.review.length > 1 ? 's' : ''} the app couldn't understand. <button class="link" data-tab="texts">Review</button></div>` : '';
  return `<div class="row sp" style="margin-top:14px"><div><div class="big">${n ? n + ' thing' + (n > 1 ? 's' : '') + ' need' + (n > 1 ? '' : 's') + ' you' : "You're all caught up"}</div>
      <div class="small muted">${s.counts.available} machines available · ${s.counts.in_transit} moving · ${s.server_time}</div></div>
      <button class="btn pri" data-do="newreq">+ New request</button></div>${rev}
    ${grp('Needs a machine', need)}${grp('Ready to dispatch', ready)}${grp('Waiting on an answer', asking)}${grp('On the road', moving)}
    ${done.length ? `<details style="margin-top:14px"><summary class="muted small" style="cursor:pointer">Delivered in the last day (${done.length})</summary>${done.map(reqCard).join('')}</details>` : ''}
    ${s.requests.length ? '' : '<div class="empty">No requests yet. When a PM asks, it shows up here.</div>'}`;
}

// ---------------------------------------------------------------- Fleet
function fleet(s) {
  const rows = s.equipment.map(e => `<tr><td><b>${esc(e.code)}</b></td><td>${esc(e.name)}${e.ownership === 'rental' ? ' ' + pill('Rental', 'warn') : ''}<div class="small muted">${esc(e.category)}${e.size ? ' · ' + e.size + ' t' : ''}</div></td>
      <td><select data-estatus="${e.id}" style="min-height:36px;padding:6px">${['available', 'working', 'reserved', 'in_transit', 'down'].map(k => `<option value="${k}" ${e.status === k ? 'selected' : ''} ${['reserved', 'in_transit'].includes(k) ? 'disabled' : ''}>${STATUS_TXT[k]}</option>`).join('')}</select></td>
      <td>${esc(e.site_name || '—')}</td><td>${esc(e.holder_name || '—')}</td><td class="small">${esc(e.free_label || '')}</td>
      <td class="row" style="flex-wrap:nowrap">${e.holder_name && e.status === 'working' ? `<button class="btn sm" data-do="askavail" data-id="${e.id}">Is it free?</button>` : ''}<button class="btn sm" data-do="editeq" data-id="${e.id}">Edit</button></td></tr>`).join('');
  const c = s.counts;
  return `<div class="row sp" style="margin-top:14px"><div class="row">${['available', 'working', 'reserved', 'in_transit', 'down'].map(k => pill(c[k] + ' ' + STATUS_TXT[k].toLowerCase(), STATUS_KIND[k])).join('')}</div>
      <button class="btn pri" data-do="neweq">+ Add machine</button></div>
    ${s.stale.length ? `<div class="banner" style="background:var(--warnbg);color:var(--warn)">${s.stale.length} machine${s.stale.length > 1 ? 's haven\'t' : ' hasn\'t'} been updated in a day: ${s.stale.slice(0, 5).map(x => esc(x.code)).join(', ')}</div>` : ''}
    <div class="card scroll" style="padding:4px"><table><thead><tr><th>Code</th><th>Machine</th><th>Status</th><th>Where</th><th>Holder</th><th>Free</th><th></th></tr></thead><tbody>${rows || '<tr><td colspan="7" class="empty">No machines yet. Add one or import a spreadsheet in Setup.</td></tr>'}</tbody></table></div>`;
}

// ---------------------------------------------------------------- Runs
function runs(s) {
  const k = {scheduled: ['Scheduled', 'warn'], on_the_way: ['On the way', 'info'], arrived: ['Dropped off', 'ok']};
  return '<h2>Runs</h2>' + (s.runs.map(r => `<div class="card row sp"><div><b>${esc(r.code)}</b> to ${esc(r.to)}<div class="small muted">${esc(r.driver)} · leaves ${esc(r.depart)} · arrives ${esc(r.eta)}</div></div>
      <div class="row">${pill(k[r.status][0], k[r.status][1])}${r.status === 'scheduled' ? `<button class="link small" data-do="undo" data-id="${r.id}">Undo</button>` : ''}</div></div>`).join('') || '<div class="empty">No runs right now.</div>');
}

// ---------------------------------------------------------------- Texts
function texts(s) {
  const test = s.sms_provider === 'mock';
  const sim = test ? `<div class="card"><b>Try a text</b><div class="small muted">Texting is in test mode, so nothing is sent to phones. Type what a PM would text and see the reply.</div>
      <select id="tfrom" style="margin-top:8px">${s.users.filter(u => u.active).map(u => `<option value="${esc(u.phone)}" ${textFrom === u.phone ? 'selected' : ''}>${esc(u.name)} (${u.role})</option>`).join('')}</select>
      <div class="row" style="margin-top:8px;flex-wrap:nowrap"><input id="tbody" placeholder="excavator 30t at Naperville tomorrow 7am"><button class="btn pri" data-do="simtext">Send</button></div>
      <div id="treply" class="small" style="margin-top:8px"></div></div>` : `<div class="banner">Texting is live through Twilio.</div>`;
  const log = s.messages.map(m => `<div class="msg ${m.dir} ${m.review ? 'rv' : ''}"><div class="small muted">${esc(m.ts)} · ${m.dir === 'in' ? 'from' : 'to'} ${esc(m.who)}${m.delivery === 'mock' ? ' · test only' : m.delivery && !['sent', 'received', 'reply'].includes(m.delivery) ? ' · ' + esc(m.delivery) : ''}</div>${esc(m.body)}
      ${m.review ? '<div class="small" style="color:var(--warn)">Needs a look</div>' : ''}</div>`).join('') || '<div class="empty">No texts yet.</div>';
  const rv = s.review.length ? `<h2>Needs a look</h2>` + s.review.map(m => `<div class="card row sp"><div><div class="small muted">${esc(m.ts)} · ${esc(m.who)}</div>${esc(m.body)}</div><button class="btn sm" data-do="clearmsg" data-id="${m.id}">Handled</button></div>`).join('') : '';
  return `<div style="margin-top:14px">${sim}</div>${rv}<h2>Recent texts</h2>${log}`;
}

// ---------------------------------------------------------------- Setup
function setup(s) {
  const people = s.users.map(u => `<tr><td><b>${esc(u.name)}</b>${u.active ? '' : ' ' + pill('Inactive', 'bad')}</td><td>${esc(u.role)}</td><td>${esc(fmtPhone(u.phone))}</td><td>${esc(u.rig || (s.sites.find(x => x.id === u.site_id) || {}).name || '')}</td>
      <td class="row" style="flex-wrap:nowrap"><button class="btn sm" data-do="edituser" data-id="${u.id}">Edit</button><button class="btn sm" data-do="resetpin" data-id="${u.id}">New PIN</button></td></tr>`).join('');
  const sites = s.sites.map(x => `<tr><td><b>${esc(x.name)}</b></td><td>${x.kind}</td><td class="small">${esc(x.address || '')}</td><td>${x.lat != null ? pill('Located', 'ok') : pill('No location', 'warn')}</td><td><button class="btn sm" data-do="editsite" data-id="${x.id}">Edit</button></td></tr>`).join('');
  return `<div class="row sp" style="margin-top:14px"><h2 style="margin:0">People</h2><button class="btn pri sm" data-do="newuser">+ Add person</button></div>
    <div class="card scroll" style="padding:4px;margin-top:8px"><table><thead><tr><th>Name</th><th>Role</th><th>Phone</th><th>Truck / usual site</th><th></th></tr></thead><tbody>${people}</tbody></table></div>
    <div class="row sp"><h2 style="margin:22px 0 0">Job sites and yards</h2><button class="btn pri sm" data-do="newsite">+ Add site</button></div>
    <div class="card scroll" style="padding:4px;margin-top:8px"><table><thead><tr><th>Name</th><th>Type</th><th>Address</th><th>Map</th><th></th></tr></thead><tbody>${sites}</tbody></table></div>
    <h2>Import from a spreadsheet</h2>
    <div class="card"><div class="small muted">Save the sheet as CSV. Sites: <code>name,address,kind,lat,lng</code>. Machines: <code>code,name,category,size,make_model,site,status,attachments,ownership,holder_phone</code>.</div>
      <div class="row" style="margin-top:10px"><select id="imp" style="width:auto"><option value="sites">Sites</option><option value="equipment">Machines</option></select><input type="file" id="impfile" accept=".csv,text/csv" style="flex:1"></div><div id="impout" class="small" style="margin-top:8px"></div></div>
    <p class="muted small">Texting: ${s.sms_provider === 'mock' ? 'test mode (nothing is sent to phones)' : 'live'}.</p>`;
}

// ---------------------------------------------------------------- forms
function siteOptions(s, kinds, sel) { return s.sites.filter(x => x.active && kinds.includes(x.kind)).map(x => `<option value="${x.id}" ${sel == x.id ? 'selected' : ''}>${esc(x.name)}</option>`).join(''); }
function pad(n) { return String(n).padStart(2, '0'); }
function tomorrow7() { const d = new Date(); d.setDate(d.getDate() + 1); d.setHours(7, 0, 0, 0); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T07:00`; }

function newRequestForm() {
  const s = STATE, pms = s.users.filter(u => u.role === 'pm' && u.active);
  const bg = sheet(`<h3>New request</h3><div class="muted small">For a PM who called you.</div>
    <label>PM</label><select id="rq">${pms.map(u => `<option value="${u.id}" data-site="${u.site_id || ''}">${esc(u.name)}</option>`).join('')}</select>
    <label>Type</label><select id="rc">${s.categories.map(c => `<option>${esc(c)}</option>`).join('')}</select>
    <label>Minimum size (tons, optional)</label><input id="rs" type="number" min="0" step="1" inputmode="numeric">
    <label>Job site</label><select id="rj">${siteOptions(s, ['job'])}</select>
    <label>Needed by</label><input id="rw" type="datetime-local" value="${tomorrow7()}">
    <label>Note</label><textarea id="rn" maxlength="300"></textarea><div class="err" id="ferr"></div>
    <button class="btn pri block huge" id="go">Create request</button>`);
  const sync = () => { const o = $('#rq', bg).selectedOptions[0]; if (o && o.dataset.site) $('#rj', bg).value = o.dataset.site; };
  $('#rq', bg).onchange = sync; sync();
  $('#go', bg).onclick = async e => {
    e.target.disabled = true;
    const r = await api('/api/requests', {requester_id: $('#rq', bg).value, category: $('#rc', bg).value, min_size: $('#rs', bg).value,
                                           site_id: $('#rj', bg).value, needed_by: $('#rw', bg).value, note: $('#rn', bg).value});
    if (r.ok) { closeSheet(); toast('Request created.'); refresh(true); } else { $('#ferr', bg).textContent = r.error; e.target.disabled = false; }
  };
}

function equipForm(id) {
  const s = STATE, e = id ? s.equipment.find(x => x.id == id) : {ownership: 'owned', status: 'available'};
  const sites = s.sites.filter(x => x.active);
  const bg = sheet(`<h3>${id ? 'Edit' : 'Add'} machine</h3>
    <label>Code</label><input id="ec" value="${esc(e.code || '')}" placeholder="EX-128">
    <label>Name</label><input id="en" value="${esc(e.name || '')}" placeholder="Liebherr R 936">
    <label>Type</label><select id="et">${s.categories.map(c => `<option ${e.category === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select>
    <label>Size (tons)</label><input id="es" type="number" value="${e.size ?? ''}" inputmode="numeric">
    <label>Where it is</label><select id="ew"><option value="">Unknown</option>${sites.map(x => `<option value="${x.id}" ${x.name === e.site_name ? 'selected' : ''}>${esc(x.name)}</option>`).join('')}</select>
    <label>Who has it (PM)</label><select id="eh"><option value="">Nobody</option>${s.users.filter(u => u.role === 'pm' && u.active).map(u => `<option value="${u.id}" ${u.name === e.holder_name ? 'selected' : ''}>${esc(u.name)}</option>`).join('')}</select>
    <label>Owned or rental</label><select id="eo"><option value="owned" ${e.ownership === 'owned' ? 'selected' : ''}>Owned</option><option value="rental" ${e.ownership === 'rental' ? 'selected' : ''}>Rental</option></select>
    ${id ? '' : `<label>Status</label><select id="est"><option value="available">Available</option><option value="working">Working</option><option value="down">Down</option></select>`}
    <label>Rental vendor / rate per day (if rental)</label><div class="row" style="flex-wrap:nowrap"><input id="ev" value="${esc(e.rental_vendor || '')}" placeholder="Vendor"><input id="er" type="number" value="${e.rental_rate_day ?? ''}" placeholder="$/day"></div>
    <div class="err" id="ferr"></div><button class="btn pri block huge" id="go">Save</button>`);
  $('#go', bg).onclick = async ev => {
    ev.target.disabled = true;
    const r = await api('/api/equipment', {id: id || undefined, code: $('#ec', bg).value, name: $('#en', bg).value, category: $('#et', bg).value,
      size: $('#es', bg).value, site_id: $('#ew', bg).value, holder_id: $('#eh', bg).value, ownership: $('#eo', bg).value,
      status: $('#est', bg) ? $('#est', bg).value : undefined, rental_vendor: $('#ev', bg).value, rental_rate_day: $('#er', bg).value});
    if (r.ok) { closeSheet(); toast('Saved.'); refresh(true); } else { $('#ferr', bg).textContent = r.error; ev.target.disabled = false; }
  };
}

function userForm(id) {
  const s = STATE, u = id ? s.users.find(x => x.id == id) : {role: 'pm', active: 1};
  const bg = sheet(`<h3>${id ? 'Edit' : 'Add'} person</h3>
    <label>Name</label><input id="un" value="${esc(u.name || '')}">
    <label>Mobile number</label><input id="up" type="tel" value="${esc(u.phone || '')}" placeholder="(312) 555-0142">
    <label>Role</label><select id="ur"><option value="pm" ${u.role === 'pm' ? 'selected' : ''}>PM / field</option><option value="driver" ${u.role === 'driver' ? 'selected' : ''}>Driver</option><option value="dispatcher" ${u.role === 'dispatcher' ? 'selected' : ''}>Dispatcher</option></select>
    <label>Usual job site (PMs)</label><select id="us"><option value="">None</option>${siteOptions(s, ['job'], u.site_id)}</select>
    <label>Truck / trailer (drivers)</label><input id="ug" value="${esc(u.rig || '')}" placeholder="T-22 + lowboy">
    ${id ? `<label>Active</label><select id="ua"><option value="1" ${u.active ? 'selected' : ''}>Yes</option><option value="0" ${u.active ? '' : 'selected'}>No (can't sign in)</option></select>` : ''}
    <div class="err" id="ferr"></div><button class="btn pri block huge" id="go">Save</button>`);
  $('#go', bg).onclick = async ev => {
    ev.target.disabled = true;
    const r = await api('/api/users', {id: id || undefined, name: $('#un', bg).value, phone: $('#up', bg).value, role: $('#ur', bg).value,
      site_id: $('#us', bg).value, rig: $('#ug', bg).value, active: $('#ua', bg) ? $('#ua', bg).value === '1' : true});
    if (!r.ok) { $('#ferr', bg).textContent = r.error; ev.target.disabled = false; return; }
    if (r.pin) showPin($('#un', bg).value, r.pin); else { closeSheet(); toast('Saved.'); }
    refresh(true);
  };
}
function showPin(name, pin) {
  sheet(`<h3>Sign-in for ${esc(name)}</h3><p>Give them this PIN. It is only shown once.</p>
    <div class="card big" style="text-align:center;font-size:34px;letter-spacing:.2em">${esc(pin)}</div>
    <p class="muted small">They sign in at this site with their mobile number and PIN, then add it to their home screen.</p>
    <button class="btn pri block" onclick="closeSheet()">Done</button>`);
}
function siteForm(id) {
  const s = STATE, x = id ? s.sites.find(v => v.id == id) : {kind: 'job'};
  const bg = sheet(`<h3>${id ? 'Edit' : 'Add'} site</h3>
    <label>Name</label><input id="sn" value="${esc(x.name || '')}">
    <label>Type</label><select id="sk"><option value="job" ${x.kind === 'job' ? 'selected' : ''}>Job site</option><option value="yard" ${x.kind === 'yard' ? 'selected' : ''}>Yard</option></select>
    <label>Address (shown to drivers)</label><input id="sa" value="${esc(x.address || '')}">
    <label>Latitude / longitude</label><div class="row" style="flex-wrap:nowrap"><input id="sla" value="${x.lat ?? ''}" placeholder="41.91"><input id="sln" value="${x.lng ?? ''}" placeholder="-88.13"></div>
    <div class="small muted">Needed to rank the closest machine. In Google Maps, right-click the spot and click the numbers to copy them.</div>
    <div class="err" id="ferr"></div><button class="btn pri block huge" id="go">Save</button>`);
  $('#go', bg).onclick = async ev => {
    ev.target.disabled = true;
    const r = await api('/api/sites', {id: id || undefined, name: $('#sn', bg).value, kind: $('#sk', bg).value, address: $('#sa', bg).value, lat: $('#sla', bg).value, lng: $('#sln', bg).value});
    if (r.ok) { closeSheet(); toast('Saved.'); refresh(true); } else { $('#ferr', bg).textContent = r.error; ev.target.disabled = false; }
  };
}

// ---------------------------------------------------------------- events
document.addEventListener('click', async e => {
  const t = e.target.closest('[data-tab]');
  if (t) { tab = t.dataset.tab; location.hash = tab; lastJson = ''; refresh(true); return; }
  const b = e.target.closest('[data-do]');
  if (!b) return;
  const id = b.dataset.id, d = b.dataset.do;
  if (d === 'hold') return act(b, `/api/requests/${id}/hold`, {equipment_id: +b.dataset.eq});
  if (d === 'release') return act(b, `/api/requests/${id}/release`);
  if (d === 'wait') return act(b, `/api/requests/${id}/wait`);
  if (d === 'cancel') { if (confirm('Cancel this request?')) act(b, `/api/requests/${id}/cancel`); return; }
  if (d === 'undo') { if (confirm('Undo this dispatch? The driver will be told.')) act(b, `/api/runs/${id}/cancel`); return; }
  if (d === 'dispatch') {
    const card = b.closest('.card');
    return act(b, `/api/requests/${id}/dispatch`, {driver_id: +$(`[data-driver="${id}"]`, card).value, rig: $(`[data-rig-for="${id}"]`, card).value});
  }
  if (d === 'askavail') return act(b, `/api/equipment/${id}/ask`);
  if (d === 'clearmsg') return act(b, `/api/messages/${id}/clear`);
  if (d === 'newreq') return newRequestForm();
  if (d === 'neweq') return equipForm();
  if (d === 'editeq') return equipForm(id);
  if (d === 'newuser') return userForm();
  if (d === 'edituser') return userForm(id);
  if (d === 'newsite') return siteForm();
  if (d === 'editsite') return siteForm(id);
  if (d === 'resetpin') { if (confirm('Make a new PIN for this person? The old one stops working.')) { const r = await api(`/api/users/${id}/reset_pin`, {}); if (r.ok) showPin(STATE.users.find(u => u.id == id).name, r.pin); } return; }
  if (d === 'simtext') {
    const from = $('#tfrom').value; textFrom = from;
    const r = await api('/api/dev/sms', {from, body: $('#tbody').value});
    if (r.ok) { $('#treply').innerHTML = '<b>Reply:</b> ' + esc(r.reply); $('#tbody').value = ''; await refresh(true); $('#treply').innerHTML = '<b>Reply:</b> ' + esc(r.reply); }
    else toast(r.error, true);
  }
});
document.addEventListener('change', e => {
  const sel = e.target.closest('[data-driver]');
  if (sel) { const card = sel.closest('.card'); $(`[data-rig-for="${sel.dataset.driver}"]`, card).value = sel.selectedOptions[0].dataset.rig || ''; return; }
  const st = e.target.closest('[data-estatus]');
  if (st) act(null, `/api/equipment/${st.dataset.estatus}/status`, {status: st.value});
  const f = e.target.closest('#impfile');
  if (f && f.files[0]) {
    const rd = new FileReader();
    rd.onload = async () => {
      const r = await api('/api/import/' + $('#imp').value, {csv: String(rd.result)});
      $('#impout').innerHTML = r.ok ? `Imported ${r.count} row${r.count === 1 ? '' : 's'}.` + (r.problems && r.problems.length ? '<br>' + r.problems.map(esc).join('<br>') : '') : esc(r.error);
      f.value = ''; refresh(true);
    };
    rd.readAsText(f.files[0]);
  }
});
start(render);

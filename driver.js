// Driver phone screen: today's runs, call/text the PM, two big buttons.
const RUN_PILL = {scheduled: ['Scheduled', 'warn'], on_the_way: ['On the way', 'info'], arrived: ['Dropped off', 'ok']};

function mapsHref(addr, name) { return 'https://www.google.com/maps/dir/?api=1&destination=' + encodeURIComponent(addr || name); }

function render(s) {
  const runs = s.runs.map(r => {
    const [label, kind] = RUN_PILL[r.status] || [r.status, ''];
    const pm = r.pm_phone ? `<div class="card" style="background:var(--bg);margin:10px 0 0">
        <div class="small muted">Job contact</div><div class="row sp"><b>${esc(r.pm_name)}</b><span class="muted small">${esc(fmtPhone(r.pm_phone))}</span></div>
        <div class="row" style="margin-top:8px"><a class="btn" style="flex:1" href="${telHref(r.pm_phone)}">Call</a><a class="btn" style="flex:1" href="${smsHref(r.pm_phone)}">Text</a></div>
        <div class="small muted" style="margin-top:6px">Call when you're close to ask where on the site to drop it.</div></div>` : '';
    const btn = r.status === 'scheduled' ? `<button class="btn pri block huge" data-run="${r.id}" data-a="depart" style="margin-top:12px">Leaving now</button>`
              : r.status === 'on_the_way' ? `<button class="btn yes block huge" data-run="${r.id}" data-a="arrive" style="margin-top:12px">I dropped it off</button>` : '';
    return `<div class="card ${r.status === 'arrived' ? '' : 'hot'}">
      <div class="row sp"><div class="big">${esc(r.code)} <span style="font-weight:500">${esc(r.name)}</span></div>${pill(label, kind)}</div>
      <div class="kv"><span>From</span><span>${esc(r.from || 'Yard')}</span><span>To</span><span><b>${esc(r.to)}</b></span>
        <span>Leave by</span><span>${esc(r.depart)}</span><span>Arrive</span><span>${esc(r.eta)}${r.miles ? ` · ${r.miles} mi` : ''}</span>
        ${r.rig ? `<span>Rig</span><span>${esc(r.rig)}</span>` : ''}</div>
      ${r.note ? `<div class="banner">${esc(r.note)}</div>` : ''}
      <a class="btn block" href="${mapsHref(r.to_address, r.to)}" target="_blank" rel="noopener">Open drop-off in Maps</a>
      ${pm}${btn}</div>`;
  }).join('') || '<div class="empty big">No runs right now.<div class="small" style="margin-top:6px">New runs show up here and arrive by text.</div></div>';
  $('#app').innerHTML = installBanner() + '<h2>My runs</h2>' + runs;
  $$('[data-run]').forEach(b => b.onclick = () => {
    if (b.dataset.a === 'arrive' && !confirm('Confirm the machine is dropped off?')) return;
    act(b, `/api/runs/${b.dataset.run}/${b.dataset.a}`);
  });
}
start(render);

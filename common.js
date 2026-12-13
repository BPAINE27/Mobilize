const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function api(path, body) {
  const opt = {method: body === undefined ? 'GET' : 'POST', headers: {'X-Mobilize': '1'}, credentials: 'same-origin'};
  if (body !== undefined) { opt.headers['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
  let r;
  try { r = await fetch(path, opt); } catch (e) { return {ok: false, error: "No connection. Check your signal and try again.", offline: true}; }
  if (r.status === 401 && path !== '/api/login') { location.href = '/login'; return {ok: false, error: 'Signed out'}; }
  try { return await r.json(); } catch (e) { return {ok: false, error: 'Something went wrong. Try again.'}; }
}

let toastTimer;
function toast(msg, bad) {
  $$('.toast').forEach(t => t.remove());
  const t = document.createElement('div');
  t.className = 'toast' + (bad ? ' bad' : '');
  t.textContent = msg;
  document.body.appendChild(t);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.remove(), bad ? 5000 : 3000);
}

// Run an action from a button: disable it, call the API, show the result, then refresh the screen.
async function act(btn, path, body, after) {
  if (btn) btn.disabled = true;
  const r = await api(path, body === undefined ? {} : body);
  if (r.ok) { if (r.message) toast(r.message); if (after) await after(r); await refresh(true); }
  else { toast(r.error || 'That did not work.', true); if (btn) btn.disabled = false; }
  return r;
}

let lastJson = '', pollTimer = null, renderFn = null, stateUrl = '/api/state';
function formBusy() {
  const a = document.activeElement;
  return !!$('.sheet-bg') || (a && /^(INPUT|SELECT|TEXTAREA)$/.test(a.tagName) && !a.closest('.top'));
}
async function refresh(force) {
  const s = await api(stateUrl);
  if (s.error) return;
  const j = JSON.stringify(s);
  if (!force && (j === lastJson || formBusy())) return;
  lastJson = j;
  window.STATE = s;
  renderFn(s);
}
function start(fn, url) {
  renderFn = fn; if (url) stateUrl = url;
  refresh(true);
  pollTimer = setInterval(() => { if (!document.hidden) refresh(); }, 8000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
}
async function logout() { await api('/api/logout', {}); location.href = '/login'; }

function sheet(html) {
  closeSheet();
  const bg = document.createElement('div');
  bg.className = 'sheet-bg';
  bg.innerHTML = '<div class="sheet" role="dialog" aria-modal="true">' + html + '</div>';
  bg.addEventListener('click', e => { if (e.target === bg) closeSheet(); });
  document.body.appendChild(bg);
  return bg;
}
function closeSheet() { $$('.sheet-bg').forEach(b => b.remove()); }

// Home-screen install: Android prompt, iPhone instructions.
let deferredInstall = null;
window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferredInstall = e; const b = $('#install'); if (b) b.classList.remove('hidden'); });
function isStandalone() { return window.matchMedia('(display-mode: standalone)').matches || navigator.standalone; }
function installBanner() {
  if (isStandalone()) return '';
  const ios = /iphone|ipad/i.test(navigator.userAgent);
  const msg = ios ? 'Install Mobilize: tap <b>Share</b>, then <b>Add to Home Screen</b>.'
                  : 'Install Mobilize on your home screen for one-tap access.';
  return `<div class="banner row sp${(!ios && !deferredInstall) ? ' hidden' : ''}" id="install"><span>${msg}</span>` +
         (ios ? '' : '<button class="btn sm" onclick="doInstall()">Install</button>') + '</div>';
}
async function doInstall() { if (deferredInstall) { deferredInstall.prompt(); deferredInstall = null; const b = $('#install'); if (b) b.remove(); } }

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {});

function telHref(p) { return 'tel:' + String(p || '').replace(/[^+\d]/g, ''); }
function smsHref(p) { return 'sms:' + String(p || '').replace(/[^+\d]/g, ''); }
function fmtPhone(p) { const d = String(p || '').replace(/\D/g, '').slice(-10); return d.length === 10 ? `(${d.slice(0,3)}) ${d.slice(3,6)}-${d.slice(6)}` : (p || ''); }
function pill(text, kind) { return `<span class="pill ${kind || ''}">${esc(text)}</span>`; }

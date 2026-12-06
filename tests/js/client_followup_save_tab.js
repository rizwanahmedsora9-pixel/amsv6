// Browser-behaviour check for the Client Follow Up "Save in tab" chooser.
//
//   node tests/js/client_followup_save_tab.js <rendered-page.html>
//
// tests/test_client_followup.py renders /client-follow-up with Flask and
// runs this script; it is skipped when node or jsdom is not installed.
//
// The page JS is driven against an in-memory fake of the follow-up API and
// verifies the behaviour users asked for after the isolated-tabs PR:
//   * the New Note modal ASKS which tab to save in (a select, defaulting to
//     the active board tab);
//   * that select AUTO-UPDATES when tabs are made / renamed / deleted and
//     shows live pending counts — no page reload;
//   * choosing "+ New tab…" inside the modal creates the tab and returns to
//     the half-written note with the new tab pre-selected (typed text kept);
//   * saving into a different tab than the one being viewed switches the
//     board to the saved tab so the note is visible immediately.
const fs = require('fs');
const path = require('path');

let JSDOM, VirtualConsole;
try {
  ({ JSDOM, VirtualConsole } = require('jsdom'));
} catch (e) {
  console.log('SKIP: jsdom is not installed (npm install jsdom)');
  process.exit(0);
}

const pagePath = process.argv[2];
if (!pagePath) { console.log('FAIL: rendered page path argument missing'); process.exit(1); }
const html = fs.readFileSync(pagePath, 'utf8');
const followupJs = fs.readFileSync(
  path.join(__dirname, '..', '..', 'static', 'client_followup.js'), 'utf8');

// ------------------------------------------------------- fake follow-up API
let nextTabId = 4;
let nextNoteId = 1;
let tabs = [
  { id: 1, name: 'Clients', slug: 'clients', entry_mode: 'list', sort_order: 0, is_default: true },
  { id: 2, name: 'Contractors', slug: 'contractors', entry_mode: 'free', sort_order: 1, is_default: true },
  { id: 3, name: 'New Clients', slug: 'new-clients', entry_mode: 'free', sort_order: 2, is_default: true },
];
let notes = [];

function slugify(name) {
  const s = String(name || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '');
  return s || 'tab';
}
function countsFor(tid) {
  const mine = notes.filter((n) => n.tab_id === tid);
  const pending = mine.filter((n) => n.status === 'OPEN').length;
  return { pending, done: mine.length - pending, overdue: 0, total: mine.length };
}
function tabsWithCounts() {
  return tabs.map((t) => Object.assign({}, t, { counts: countsFor(t.id) }));
}
function noteDict(n) {
  const t = tabs.find((x) => x.id === n.tab_id);
  return Object.assign({}, n, {
    tab_name: t ? t.name : '', overdue: false, alarm_on: false,
    snooze_count: 0, done_at: null, events: [],
  });
}
function boardFor(tid) {
  const t = tabs.find((x) => x.id === tid);
  const mine = notes.filter((n) => n.tab_id === tid);
  const pending = mine.filter((n) => n.status === 'OPEN');
  return {
    now: '2026-12-05T10:00:00',
    active_tab: Object.assign({}, t, { counts: countsFor(t.id) }),
    tabs: tabsWithCounts(),
    pending: pending.map(noteDict),
    done: mine.filter((n) => n.status === 'DONE').map(noteDict),
    overdue: [],
    missed_analysis: notes.filter(n => n.missed_at).map(n => ({tab_id: n.tab_id, missed_at: n.missed_at, reason: n.missed_reason})),
    counts: { pending: pending.length, done: mine.length - pending.length, overdue: 0, total: mine.length },
  };
}
function resp(data, status) {
  const s = status || 200;
  return Promise.resolve({ ok: s < 400, status: s, json: () => Promise.resolve(data) });
}
function fakeFetch(url, opts) {
  opts = opts || {};
  const u = String(url);
  let body = {};
  try { body = opts.body ? JSON.parse(opts.body) : {}; } catch (e) { body = {}; }
  const method = (opts.method || 'GET').toUpperCase();

  if (u.indexOf('/api/board') !== -1) {
    const m = u.match(/tab_id=(\d+)/);
    const tid = m ? parseInt(m[1], 10) : (tabs[0] && tabs[0].id);
    if (!tabs.some((t) => t.id === tid)) return resp({ success: false, error: 'Tab not found.' }, 404);
    return resp(boardFor(tid));
  }
  if (u.indexOf('/api/clients/search') !== -1) {
    return resp({ clients: [{ id: 10, name: 'Bilal Traders', code: 'C-10' }] });
  }
  let m = u.match(/\/api\/tabs\/(\d+)\/delete/);
  if (m && method === 'POST') {
    const id = parseInt(m[1], 10);
    const idx = tabs.findIndex((t) => t.id === id);
    const deleted = tabs[idx];
    tabs.splice(idx, 1);
    notes = notes.filter((n) => n.tab_id !== id);
    const fb = tabs[Math.min(idx, tabs.length - 1)];
    return resp({
      success: true,
      deleted: { id, name: deleted.name, deleted_notes: 0 },
      fallback_tab_id: fb.id,
      tabs: tabsWithCounts(),
    });
  }
  m = u.match(/\/api\/tabs\/(\d+)\/update/);
  if (m && method === 'POST') {
    const t = tabs.find((x) => x.id === parseInt(m[1], 10));
    if (body.name) { t.name = body.name; t.slug = slugify(body.name); }
    if (body.entry_mode) t.entry_mode = body.entry_mode;
    return resp({ success: true, tab: Object.assign({}, t, { counts: countsFor(t.id) }), tabs: tabsWithCounts() });
  }
  if (u.indexOf('/api/tabs') !== -1 && method === 'POST') {
    const t = {
      id: nextTabId++, name: body.name, slug: slugify(body.name),
      entry_mode: body.entry_mode || 'free', sort_order: tabs.length, is_default: false,
    };
    tabs.push(t);
    return resp({ success: true, tab: Object.assign({}, t, { counts: countsFor(t.id) }), tabs: tabsWithCounts() }, 201);
  }
  m = u.match(/\/api\/notes\/(\d+)\/missed/);
  if (m && method === 'POST') {
    const n = notes.find(n => n.id === parseInt(m[1], 10));
    if (body.clear) { n.missed_at = null; n.missed_reason = ''; }
    else { n.missed_at = n.missed_at || '2026-12-05T10:00:00'; n.missed_reason = body.reason; }
    return resp({success: true, note: noteDict(n)});
  }
  if (u.indexOf('/api/notes') !== -1 && method === 'POST') {
    const t = tabs.find((x) => x.id === body.tab_id);
    if (!t) return resp({ success: false, error: 'Tab not found.' }, 404);
    const n = {
      id: nextNoteId, tab_id: t.id,
      note_no: 'FU-' + String(nextNoteId).padStart(4, '0'),
      client_name: body.client_name || '', subject: body.subject || '',
      details: body.details || '', follow_up_at: body.follow_up_at || '', status: 'OPEN',
    };
    nextNoteId += 1;
    notes.push(n);
    return resp({ success: true, note: noteDict(n) }, 201);
  }
  return resp({ success: true });
}

// --------------------------------------------------------------------- DOM
const vc = new VirtualConsole();
vc.on('jsdomError', (e) => console.log('JSDOM ERROR:', (e && e.message) || '').slice(0, 300));
vc.on('error', (...a) => console.log('CONSOLE ERROR:', String(a[0]).slice(0, 300)));

let windowRef = null;
const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  pretendToBeVisual: true,
  virtualConsole: vc,
  url: 'https://example.com/client-follow-up',
  beforeParse(window) {
    windowRef = window;
    class Modal {
      constructor(el) { this.el = el; this._shown = false; }
      show() {
        if (this._shown) return;
        this._shown = true;
        this.el.classList.add('show');
        this.el.style.display = 'block';
        this.el.dispatchEvent(new window.CustomEvent('shown.bs.modal', { bubbles: true }));
      }
      hide() {
        if (!this._shown) return;
        this._shown = false;
        this.el.classList.remove('show');
        this.el.style.display = '';
        const el = this.el;
        setTimeout(() => el.dispatchEvent(new window.CustomEvent('hidden.bs.modal', { bubbles: true })), 0);
      }
      static getOrCreateInstance(el) { if (!el._modal) el._modal = new Modal(el); return el._modal; }
      static getInstance(el) { return el._modal || null; }
    }
    window.bootstrap = { Modal, Tooltip: class {}, Dropdown: class {} };
    window.Chart = function () { return { destroy() {} }; };
    window.fetch = fakeFetch;
    window.alert = () => {};
    window.confirm = () => true;
  },
});

const { window } = dom;
const doc = window.document;
function $(id) { return doc.getElementById(id); }
function tick(ms) { return new Promise((r) => setTimeout(r, ms)); }
async function waitFor(fn, label, timeout) {
  const limit = timeout || 5000;
  const start = Date.now();
  for (;;) {
    let ok = false;
    try { ok = fn(); } catch (e) { ok = false; }
    if (ok) return;
    if (Date.now() - start > limit) throw new Error('timeout waiting for: ' + label);
    await tick(25);
  }
}
function setSelect(el, value) {
  el.value = value;
  el.dispatchEvent(new window.Event('change', { bubbles: true }));
}
function modalShown(id) { return $(id).classList.contains('show'); }
function selectValues() {
  return Array.from($('fuSaveTabSelect').options).map((o) => o.value);
}
function selectTexts() {
  return Array.from($('fuSaveTabSelect').options).map((o) => o.textContent);
}

let passed = 0;
let total = 0;
function check(name, cond) {
  total += 1;
  if (cond) { passed += 1; console.log('ok -', name); }
  else console.log('FAIL -', name);
}

async function main() {
  // Boot the real follow-up JS against the fake API.
  window.fetch = fakeFetch;
  window.eval(followupJs);

  await waitFor(() => doc.querySelectorAll('.fu-tab').length === 3, 'initial tabs render');
  check('board renders the 3 seeded tabs', doc.querySelectorAll('.fu-tab').length === 3);

  // 1) New Note asks which tab — select defaults to the active tab.
  $('fuNewBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'new note modal opens');
  check('save-in-tab select lists seeded tabs + "+ New tab…"',
    JSON.stringify(selectValues()) === JSON.stringify(['1', '2', '3', '__new__']));
  check('save-in-tab defaults to the active tab (Clients)', $('fuSaveTabSelect').value === '1');

  // 2) Picking another tab updates badge, save button and entry mode.
  setSelect($('fuSaveTabSelect'), '2');
  check('badge follows the chosen tab', $('fuNewTabBadge').textContent === 'Contractors');
  check('save button names the chosen tab', $('fuSaveBtn').textContent.indexOf('Contractors') !== -1);
  check('entry mode follows Contractors default (free text)',
    $('fuModeFreeBtn').classList.contains('active'));

  // Close and make a brand-new tab from the board ("+ New Tab").
  window.bootstrap.Modal.getOrCreateInstance($('fuNewModal')).hide();
  await tick(50);
  $('fuNewTabBtn').click();
  await waitFor(() => modalShown('fuTabModal'), 'tab modal opens');
  $('fuTabName').value = 'Architects';
  $('fuTabSaveBtn').click();
  await waitFor(() => tabs.length === 4 && doc.querySelectorAll('.fu-tab').length === 4,
    'Architects tab created and rendered');

  // 3) The chooser auto-updated with the new tab (no reload).
  $('fuNewBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'new note modal reopens');
  check('chooser auto-includes the newly made tab',
    selectValues().indexOf('4') !== -1 && selectTexts().some((t) => t.indexOf('Architects') !== -1));
  check('chooser defaults to the now-active Architects tab', $('fuSaveTabSelect').value === '4');
  window.bootstrap.Modal.getOrCreateInstance($('fuNewModal')).hide();
  await tick(50);

  // Back to Clients, then use "+ New tab…" from inside a half-written note.
  const clientsTabBtn = doc.querySelector('.fu-tab[data-tab-id="1"]');
  clientsTabBtn.click();
  await waitFor(() => $('fuActiveTabLabel').textContent.indexOf('Clients') !== -1, 'back on Clients');
  $('fuNewBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'new note modal opens on Clients');
  $('fuClientInput').value = 'Studio Architect';
  $('fuSubject').value = 'Need 300 bags rate';
  setSelect($('fuSaveTabSelect'), '__new__');
  await waitFor(() => modalShown('fuTabModal') && !modalShown('fuNewModal'),
    'tab creator opens from inside the note');
  check('typed subject survives opening the tab creator', $('fuSubject').value === 'Need 300 bags rate');
  $('fuTabName').value = 'Designers';
  $('fuTabSaveBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'returns to the half-written note');
  check('new tab is pre-selected after creation', $('fuSaveTabSelect').value === '5');
  check('typed subject still there on return', $('fuSubject').value === 'Need 300 bags rate');
  check('typed client name still there on return', $('fuClientInput').value === 'Studio Architect');
  check('badge shows the new tab', $('fuNewTabBadge').textContent === 'Designers');

  // 4) Save — note lands in Designers and the board switches to it.
  $('fuFollowUpAt').value = '2026-12-06T09:00';
  $('fuSaveBtn').click();
  await waitFor(() => notes.length === 1, 'note saved via API');
  check('note saved into the chosen (new) tab', notes[0].tab_id === 5);
  await waitFor(() => $('fuPendingBody').textContent.indexOf('Studio Architect') !== -1,
    'board switched to Designers showing the note');
  check('board switched to the saved tab', $('fuActiveTabLabel').textContent.indexOf('Designers') !== -1);
  check('pending list shows the saved note subject',
    $('fuPendingBody').textContent.indexOf('Need 300 bags rate') !== -1);

  // Flagging keeps the entry pending; filter and date analysis use the flag date.
  doc.querySelector('.fu-act-missed').click();
  await waitFor(() => modalShown('fuMissedModal'), 'flag modal opens');
  $('fuMissedReason').value = 'Price too high';
  $('fuMissedSave').click();
  await waitFor(() => $('fuPendingBody').textContent.indexOf('Price too high') !== -1, 'flag shown');
  check('flag keeps note pending and displays reason', notes[0].status === 'OPEN' && notes[0].missed_reason === 'Price too high');
  check('analysis shows current and overall counts', $('fuMissedAnalysis').textContent.indexOf('Current tab: 1') !== -1 && $('fuMissedAnalysis').textContent.indexOf('All tabs: 1') !== -1);
  $('fuMissedFrom').value = '2026-12-06'; $('fuMissedFrom').dispatchEvent(new window.Event('change'));
  check('date filter hides earlier flag', $('fuPendingBody').textContent.indexOf('Studio Architect') === -1 && $('fuMissedAnalysis').textContent.indexOf('All tabs: 0') !== -1);
  $('fuMissedReset').click();
  check('reset restores flagged note', $('fuPendingBody').textContent.indexOf('Studio Architect') !== -1);

  // 5) Rename auto-updates the chooser (and live pending counts show).
  $('fuEditTabBtn').click();
  await waitFor(() => modalShown('fuTabModal'), 'rename modal opens');
  $('fuTabName').value = 'Designers Hub';
  $('fuTabSaveBtn').click();
  await waitFor(() => tabs.some((t) => t.name === 'Designers Hub'), 'tab renamed');
  await waitFor(() => Array.from(doc.querySelectorAll('.fu-tab-label'))
    .some((e) => e.textContent === 'Designers Hub'), 'tab bar shows renamed tab');
  $('fuNewBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'new note modal after rename');
  check('chooser shows the renamed tab', selectTexts().some((t) => t.indexOf('Designers Hub') !== -1));
  check('chooser shows live pending count for the tab',
    selectTexts().some((t) => t.indexOf('Designers Hub') !== -1 && t.indexOf('1 pending') !== -1));
  window.bootstrap.Modal.getOrCreateInstance($('fuNewModal')).hide();
  await tick(50);

  // 6) Deleting a tab removes it from the chooser.
  $('fuDeleteTabBtn').click();
  await waitFor(() => modalShown('fuDeleteTabModal'), 'delete modal opens');
  $('fuDeleteTabConfirmBtn').click();
  await waitFor(() => !tabs.some((t) => t.id === 5), 'Designers Hub deleted');
  await waitFor(() => !Array.from(doc.querySelectorAll('.fu-tab-label'))
    .some((e) => e.textContent === 'Designers Hub'), 'tab bar no longer shows deleted tab');
  $('fuNewBtn').click();
  await waitFor(() => modalShown('fuNewModal'), 'new note modal after delete');
  check('chooser no longer offers the deleted tab',
    !selectTexts().some((t) => t.indexOf('Designers Hub') !== -1));

  console.log(passed + '/' + total + ' checks passed');
  window.close();
  process.exit(passed === total ? 0 : 1);
}

main().catch((e) => {
  console.log('FAIL - harness error:', e && e.message);
  try { window.close(); } catch (err) { /* ignore */ }
  process.exit(1);
});

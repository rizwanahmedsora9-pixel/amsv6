// Browser-behaviour check for the full-DB snapshot import dialog.
//
//   node tests/js/full_db_import_dialog.js <rendered-page.html>
//
// tests/test_full_db_import_dialog.py renders the import page with Flask and
// runs this script; the test is skipped when node or the jsdom package is not
// installed.  It guards two regressions that are invisible to Python tests:
//
//   1. the layout's generic POST handler must NOT also submit this form
//      (that fired a second, invisible import alongside the real one);
//   2. the progress dialog must show measured bytes, must not run the fake
//      3%/250ms ticker, and must not be auto-closed by the 45s watchdog while
//      the upload is still running.
const fs = require('fs');

let JSDOM, VirtualConsole;
try {
  ({JSDOM, VirtualConsole} = require('jsdom'));
} catch (e) {
  console.log('SKIP: jsdom is not installed (npm install jsdom)');
  process.exit(0);
}

const pagePath = process.argv[2];
if (!pagePath) {
  console.log('SKIP: no rendered page path given');
  process.exit(0);
}
const html = fs.readFileSync(pagePath, 'utf8');
const requests = [];

const vc = new VirtualConsole();
vc.on('jsdomError', e => console.log('JSDOM ERROR:', (e && e.message || '').slice(0, 300)));
vc.on('error', (...a) => console.log('CONSOLE ERROR:', String(a[0]).slice(0, 300)));

const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  pretendToBeVisual: true,
  virtualConsole: vc,
  url: 'https://example.com/import_export/',
  beforeParse(window) {
    class Modal {
      constructor(el) { this.el = el; }
      show() { this.el.classList.add('show'); this.el.style.display = 'block'; }
      hide() { this.el.classList.remove('show'); this.el.style.display = 'none'; }
      static getInstance() { return null; }
    }
    window.bootstrap = { Modal, Tooltip: class { constructor(){} }, Dropdown: class { constructor(){} } };
    window.Chart = function () { return { destroy(){} }; };
    window.fetch = () => Promise.resolve({ok: true, headers: {get: () => 'application/json'}, json: () => Promise.resolve({ok: true, running: false, latest_report: null})});
    window.alert = (m) => { console.log('ALERT:', m); };
    window.confirm = () => true;
    const realSetTimeout = window.setTimeout.bind(window);
    window.__timeouts = [];
    window.setTimeout = function (fn, ms) { window.__timeouts.push(ms); return realSetTimeout(fn, ms); };
    const realSetInterval = window.setInterval.bind(window);
    window.__intervals = [];
    window.setInterval = function (fn, ms) { window.__intervals.push(ms); return realSetInterval(fn, ms); };
    window.XMLHttpRequest = class {
      constructor() {
        this.upload = {};
        this.readyState = 0;
        this.headers = {};
        requests.push(this);
      }
      open(method, url) { this.method = method; this.url = url; this.readyState = 1; }
      setRequestHeader(k, v) { this.headers[k] = v; }
      send(body) { this.sent = body; this.readyState = 1; }
      abort() { this.aborted = true; this.readyState = 4; if (this.onabort) this.onabort(); }
      getResponseHeader() { return null; }
    };
  }
});

const {window} = dom;
const doc = window.document;

function tick(ms) { return new Promise(r => setTimeout(r, ms)); }

function ready(w) {
  return new Promise(res => {
    if (w.document.readyState === 'complete') return res();
    w.addEventListener('load', () => res());
  });
}

(async () => {
  await ready(window);
  const results = [];
  const check = (name, cond, extra) => {
    results.push({name, ok: !!cond, extra});
    console.log((cond ? 'PASS  ' : 'FAIL  ') + name + (extra && !cond ? ' -> ' + extra : ''));
  };

  // Layout must expose the real-progress API and the dialog must exist.
  check('amsTaskProgress API exposed', !!window.amsTaskProgress && typeof window.amsTaskProgress.start === 'function');
  const form = doc.getElementById('fullDbImportForm');
  check('form present', !!form);
  check('form opts out of global loading', form.hasAttribute('data-no-global-loading'));

  // Fake the chosen file.
  const fileInput = doc.getElementById('fullDbFile');
  const file = new window.File([new Uint8Array(1024)], 'AMS_FULL_test.amsdb', {type: 'application/octet-stream'});
  Object.defineProperty(fileInput, 'files', {value: [file], configurable: true});

  // Let the page finish its load-time work (pageshow etc.) first.
  await tick(200);
  window.__timeouts.length = 0;
  window.__intervals.length = 0;

  // Submit exactly like a click.
  form.dispatchEvent(new window.Event('submit', {bubbles: true, cancelable: true}));

  check('exactly one upload request started', requests.length === 1, 'requests=' + requests.length);
  const xhr = requests[0];
  check('request is POST to import route', xhr && xhr.method === 'POST' && /full_db_import$/.test(xhr.url || ''), xhr && xhr.url);
  check('asks for JSON', xhr && xhr.headers['Accept'] === 'application/json');

  const modal = doc.getElementById('taskProgressModal');
  check('dialog opened', modal.classList.contains('show'));
  const bar = doc.getElementById('taskProgressBar');
  const pct = doc.getElementById('taskProgressPercent');
  const detail = doc.getElementById('taskProgressDetail');
  const text = doc.getElementById('taskProgressText');
  check('detail line exists inside dialog', !!detail);
  check('initial percent 0 (no fake 10%)', pct.textContent === '0%', pct.textContent);

  // Measured upload progress: 5 of 10 MB.
  xhr.upload.onprogress({lengthComputable: true, loaded: 5 * 1024 * 1024, total: 10 * 1024 * 1024});
  check('percent follows real bytes', pct.textContent === '50%', pct.textContent);
  check('bar width follows real bytes', bar.style.width === '50%', bar.style.width);
  check('MB detail shown inside dialog', /5\.00 MB/.test(detail.textContent) && /10\.00 MB/.test(detail.textContent), detail.textContent);
  check('detail not on the page body instead', !doc.getElementById('fullDbUploadBar'));

  xhr.upload.onprogress({lengthComputable: true, loaded: 10 * 1024 * 1024, total: 10 * 1024 * 1024});
  check('100% at completion', pct.textContent === '100%', pct.textContent);
  check('server phase announced', /server importing/i.test(text.textContent), text.textContent);
  check('cancel button visible during transfer', !doc.getElementById('taskProgressCancel').classList.contains('d-none'));

  // The old watchdog closed the dialog after 45s; this flow must not schedule it.
  await tick(300);
  check('dialog still open while server works', modal.classList.contains('show'));
  check('no 45s watchdog scheduled', !window.__timeouts.includes(45000), JSON.stringify(window.__timeouts));
  check('no fake 3%/250ms ticker', !window.__intervals.includes(250), JSON.stringify(window.__intervals));

  const body = JSON.stringify({ok: true, inserted: 1066, tables: 81, reported: 0, report_name: 'full_db_import_report_test.json'});
  xhr.readyState = 4; xhr.status = 200; xhr.responseText = body;
  xhr.onload();

  check('success shown in the dialog', /succeeded/i.test(text.textContent), text.textContent);
  check('verified summary in dialog', /Verified import complete/.test(detail.textContent), detail.textContent);
  check('inserted rows reported', /1066/.test(detail.textContent), detail.textContent);

  // --- failure path: server reports the import did not pass verification ---
  await tick(50);
  requests.length = 0;
  form.dispatchEvent(new window.Event('submit', {bubbles: true, cancelable: true}));
  check('second run starts one request', requests.length === 1, 'requests=' + requests.length);
  const xhr2 = requests[0];
  xhr2.upload.onprogress({lengthComputable: true, loaded: 1024 * 1024, total: 1024 * 1024});
  xhr2.readyState = 4; xhr2.status = 400; xhr2.responseText = JSON.stringify({
    ok: false, headline: 'Full database import FAILED — nothing was imported',
    error_details: ['3 FK violations']
  });
  xhr2.onload();
  check('failure shown in dialog', /not completed/i.test(text.textContent), text.textContent);
  check('failure reason shown', /FK violations/.test(detail.textContent), detail.textContent);
  check('bar turned red', bar.classList.contains('bg-danger'), bar.className);
  check('retry button re-enabled', doc.getElementById('fullDbImportBtn').disabled === false);
  check('close & reload offered', !doc.getElementById('taskProgressClose').classList.contains('d-none'));

  // --- cancel path -------------------------------------------------------
  requests.length = 0;
  form.dispatchEvent(new window.Event('submit', {bubbles: true, cancelable: true}));
  const xhr3 = requests[0];
  doc.getElementById('taskProgressCancel').click();
  check('cancel aborts the upload', xhr3.aborted === true);
  check('cancel reported in dialog', /cancelled/i.test(detail.textContent), detail.textContent);

  const failed = results.filter(r => !r.ok);
  console.log('\n' + (results.length - failed.length) + '/' + results.length + ' checks passed');
  process.exit(failed.length ? 1 : 0);
})();

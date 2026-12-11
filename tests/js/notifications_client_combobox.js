// Browser-behaviour check for the Notifications client search combobox.
//
//   node tests/js/notifications_client_combobox.js <rendered-page.html>
//
// tests/test_notifications_client_search.py renders /notifications with Flask
// and runs this script; it is skipped when node or jsdom is not installed.
//
// The page's own inline handlers plus the global combobox code from
// layout.html are executed against the rendered markup, verifying:
//   * focusing/opening the field shows every active client as a suggestion;
//   * typing a word live-filters the suggestion list (code or name);
//   * a term that matches no client leaves the typed text untouched;
//   * clicking a suggestion fills the search box with the client name, closes
//     the list and shows the "Name: …" hint;
//   * clearing the box brings the full list back;
//   * ArrowDown + Enter picks the highlighted client (keyboard support).
const fs = require('fs');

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

const virtualConsole = new VirtualConsole();
let scriptErrors = [];
virtualConsole.on('jsdomError', (e) => scriptErrors.push(e.message));

const dom = new JSDOM(html, {
  runScripts: 'dangerously',
  virtualConsole,
  url: 'http://127.0.0.1:5000/notifications',
});
const { window } = dom;
const doc = window.document;

// jsdom has no innerText; the app's filter compares innerText.toLowerCase().
Object.defineProperty(window.HTMLElement.prototype, 'innerText', {
  get() { return this.textContent; },
  set(v) { this.textContent = v; },
  configurable: true,
});
// jsdom has no layout, so scrollIntoView is missing for the keyboard handler.
window.HTMLElement.prototype.scrollIntoView = function () {};

function fail(msg) {
  console.log('FAIL: ' + msg);
  process.exit(1);
}

function visibleNames(list) {
  return Array.from(list.querySelectorAll('.combobox-item'))
    .filter((i) => i.style.display !== 'none')
    .map((i) => i.getAttribute('data-combo-name'));
}

setTimeout(() => {
  const input = doc.getElementById('notifClientSearch');
  const list = doc.getElementById('notifClientCombobox');
  const hint = doc.getElementById('notifClientDisplay');
  if (!input || !list) fail('search input / suggestion list missing from the page');
  if (typeof window.filterCombobox !== 'function' ||
      typeof window.showCombobox !== 'function' ||
      typeof window.toggleCombobox !== 'function') {
    fail('global combobox functions are not defined by layout.html');
  }

  const total = list.querySelectorAll('.combobox-item').length;
  if (total < 2) fail('expected client suggestions, got ' + total);
  if (list.style.display !== 'none') fail('list should start closed');

  // 1. Open with the chevron toggle -> every client visible.
  window.toggleCombobox('notifClientSearch', 'notifClientCombobox');
  if (list.style.display !== 'block') fail('toggle did not open the list');
  const all = visibleNames(list);
  if (all.length !== total) fail('open list should show all clients, got ' + all.length);
  console.log('1. open -> ' + all.length + ' clients suggested');

  // Use whatever client the page rendered (the live DB and the test DB differ).
  const names = Array.from(list.querySelectorAll('.combobox-item'))
    .map((i) => i.getAttribute('data-combo-name'));
  const pickName = names.find((n) => n && n !== 'OPEN KHATA') || names[0];
  const pickCodeItem = list.querySelector('.combobox-item .code-span');
  const pickCode = pickCodeItem ? pickCodeItem.textContent.trim() : '';
  console.log('0. using client ' + JSON.stringify(pickName) + ' / ' + JSON.stringify(pickCode));

  // 2. Typing a word narrows the list (name fragment).
  const fragment = pickName.slice(0, 3).toLowerCase();
  input.value = fragment;
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  const narrowed = visibleNames(list);
  if (!narrowed.length) {
    fail('typing ' + JSON.stringify(fragment) + ' should keep matching clients, got none');
  }
  if (narrowed.length >= total) {
    fail('typing ' + JSON.stringify(fragment) + ' did not narrow the list (' + narrowed.length + '/' + total + ')');
  }
  if (narrowed.indexOf(pickName) === -1) {
    fail('typed fragment should keep ' + pickName + ', got ' + JSON.stringify(narrowed));
  }
  console.log('2. type ' + JSON.stringify(fragment) + ' -> ' + JSON.stringify(narrowed));

  // 3. A code fragment also matches (each row carries its client code).
  if (pickCode) {
    const codeFragment = pickCode.slice(0, 4);
    input.value = codeFragment;
    input.dispatchEvent(new window.Event('input', { bubbles: true }));
    const coded = visibleNames(list);
    if (coded.indexOf(pickName) === -1) {
      fail('code fragment ' + JSON.stringify(codeFragment) + ' should keep ' + pickName +
           ', got ' + JSON.stringify(coded));
    }
    console.log('3. type code ' + JSON.stringify(codeFragment) + ' -> ' + coded.length + ' clients');
  }

  // 4. A non-client term (bill/reason search) is left untouched in the box.
  input.value = 'BILL-NO-MATCH-999';
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  if (visibleNames(list).length !== 0) fail('bill term should match no client suggestions');
  if (input.value !== 'BILL-NO-MATCH-999') fail('free-text search must not be rewritten');
  console.log('4. type "BILL-NO-MATCH-999" -> 0 suggestions, text kept');

  // 5. Click a suggestion -> fills the box, closes the list, shows the hint.
  input.value = pickName;
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  const target = Array.from(list.querySelectorAll('.combobox-item'))
    .find((i) => i.getAttribute('data-combo-name') === pickName);
  if (!target) fail(pickName + ' suggestion not found while filtering');
  target.click();
  if (input.value !== pickName) {
    fail('clicking a suggestion should fill the search box, got ' + JSON.stringify(input.value));
  }
  if (list.style.display !== 'none') fail('list should close after picking');
  if ((hint.textContent || '').indexOf(pickName) === -1) {
    fail('picked-client hint not shown, got ' + JSON.stringify(hint.textContent));
  }
  console.log('5. click -> box = ' + JSON.stringify(pickName));

  // 6. Clearing brings the full list back.
  input.value = '';
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  if (visibleNames(list).length !== total) fail('clearing should restore the full list');
  console.log('6. clear -> ' + total + ' clients again');

  // 7. Keyboard: ArrowDown highlights, Enter picks.
  window.showCombobox('notifClientSearch', 'notifClientCombobox');
  input.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
  const active = list.querySelector('.combobox-item.active');
  if (!active) fail('ArrowDown did not highlight a suggestion');
  input.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
  if (input.value !== active.getAttribute('data-combo-name')) {
    fail('Enter did not pick the highlighted client, box = ' + JSON.stringify(input.value));
  }
  console.log('7. keyboard ArrowDown+Enter -> box = ' + JSON.stringify(input.value));

  // Only ignore the expected jsdom layout complaints (scrollIntoView is stubbed).
  const fatal = scriptErrors.filter((m) => !/Not implemented|css/i.test(m));
  if (fatal.length) fail('page scripts raised errors: ' + fatal.join(' | '));

  console.log('ALL CHECKS PASSED');
  process.exit(0);
}, 400);

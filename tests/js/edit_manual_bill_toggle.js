// Runtime behaviour of the Edit sheet's Manual Bill No field.
//
//   node tests/js/edit_manual_bill_toggle.js <direct-sales-page.html> <edit-modal.html> <sale-id>
//
// tests/test_edit_manual_bill_field.py renders both documents with Flask and
// runs this script; it is skipped when node or jsdom is not installed.
//
// The edit modal used here belongs to a sale saved WITHOUT a manual bill —
// the case that used to open with a readOnly, dead field (the reported
// "manual bill no field seems uneditible after first save"). Verifies
// against the page's own inline code:
//   * the field starts editable even though the sale has no bill;
//   * typing a number ticks "This transaction has a Bill No";
//   * unticking clears the field and typing again still works (the old
//     lock made this impossible);
//   * applyEditSaleDraft re-syncs the toggle with a restored draft value.
const fs = require('fs');

let JSDOM, VirtualConsole;
try {
  ({ JSDOM, VirtualConsole } = require('jsdom'));
} catch (e) {
  console.log('SKIP: jsdom is not installed (npm install jsdom)');
  process.exit(0);
}

const pagePath = process.argv[2];
const modalPath = process.argv[3];
const saleId = process.argv[4];
if (!pagePath || !modalPath || !saleId) {
  console.log('FAIL: usage: node edit_manual_bill_toggle.js <page.html> <modal.html> <sale-id>');
  process.exit(1);
}

const pageHtml = fs.readFileSync(pagePath, 'utf8');
const modalHtml = fs.readFileSync(modalPath, 'utf8');

const virtualConsole = new VirtualConsole();
let scriptErrors = [];
virtualConsole.on('jsdomError', (e) => scriptErrors.push(e.message));

const dom = new JSDOM(pageHtml, {
  runScripts: 'dangerously',
  virtualConsole,
  url: 'http://127.0.0.1:5000/direct_sales',
});
const { window } = dom;
const doc = window.document;

function fail(msg) {
  console.log('FAIL: ' + msg);
  process.exit(1);
}

setTimeout(() => {
  // Insert the fetched edit modal into the lazy host exactly like
  // AMSLazyModal would, then run the page's own initializer.
  const host = doc.getElementById('lazyEditSaleModalHost') || doc.body;
  host.innerHTML = modalHtml;
  const modalEl = doc.querySelector('[id^="editSaleModal"]');
  if (!modalEl) fail('edit modal missing after insert');
  if (typeof window.initializeLazyEditSaleModal !== 'function') {
    fail('initializeLazyEditSaleModal is not defined by the page');
  }
  try {
    window.initializeLazyEditSaleModal(modalEl);
  } catch (e) {
    fail('initializeLazyEditSaleModal threw: ' + e.message);
  }

  const input = modalEl.querySelector('input[name="manual_bill_no"]');
  const box = modalEl.querySelector('.edit-has-bill-checkbox');
  if (!input || !box) fail('manual bill input / checkbox missing from the modal');

  // 1. The sale was saved WITHOUT a bill -> field must still be editable.
  if (input.readOnly) fail('manual bill input is readOnly after modal init (the old lock)');
  if (input.disabled) fail('manual bill input is disabled');
  if (box.checked) fail('checkbox should be unticked for a sale without a bill');
  if ((input.value || '').trim() !== '') fail('field should start empty');
  console.log('1. bill-less sale opens with an editable, empty manual bill field');

  // 2. Typing ticks the box.
  input.value = '4521';
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  if (!box.checked) fail('typing a bill number must tick the has-bill checkbox');
  if (input.classList.contains('text-muted')) fail('typed value must not stay muted');
  console.log('2. type "4521" -> checkbox ticks');

  // 3. Unticking clears the field...
  box.checked = false;
  box.dispatchEvent(new window.Event('change', { bubbles: true }));
  if (input.value !== '') fail('unticking must clear the manual bill field');
  console.log('3. untick -> field cleared');

  // 4. ...and typing again still works (the old lock trapped operators here).
  if (input.readOnly) fail('field became readOnly after unticking (old lock behaviour)');
  input.value = '4522';
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  if (!box.checked) fail('re-typing must tick the checkbox again');
  console.log('4. re-type "4522" -> editable and ticked again');

  // 5. A restored draft re-syncs the toggle (value set programmatically).
  if (typeof window.applyEditSaleDraft !== 'function') {
    fail('applyEditSaleDraft is not defined by the page');
  }
  try {
    window.applyEditSaleDraft({
      sale_id: saleId,
      category: 'Cash',
      manual_bill_no: 'MB NO.DRAFT-9',
    });
  } catch (e) {
    fail('applyEditSaleDraft threw: ' + e.message);
  }
  if (input.value !== 'MB NO.DRAFT-9') {
    fail('draft bill not restored, got ' + JSON.stringify(input.value));
  }
  if (!box.checked) fail('checkbox must re-sync after a draft restore');
  if (input.readOnly) fail('field must stay editable after a draft restore');
  console.log('5. draft restore -> value shown, checkbox synced, still editable');

  // Ignore the expected jsdom layout/resource complaints only.
  const fatal = scriptErrors.filter(
    (m) => !/Not implemented|css|Could not load/i.test(m));
  if (fatal.length) fail('page scripts raised errors: ' + fatal.join(' | '));

  console.log('ALL CHECKS PASSED');
  process.exit(0);
}, 400);

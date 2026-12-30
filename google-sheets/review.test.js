const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');

function sheet(values, formulas = values.map(row => row.map(() => ''))) {
  const calls = [];
  const range = {
    getNumRows: () => values.length, getNumColumns: () => values[0].length,
    getValues: () => values, getFormulas: () => formulas,
    getSheet: () => ({ getSheetId: () => 123 }), getA1Notation: () => 'Selected',
    getCell: (row, column) => ({ getA1Notation: () => String.fromCharCode(64 + column) + row }),
  };
  const context = {
    SpreadsheetApp: { getActiveRangeList: () => ({ getRanges: () => [range] }) },
    UrlFetchApp: {
      fetch(url, options) {
        calls.push({ url, options });
        const response = context.responses.shift();
        return {
          getResponseCode: () => response.status || 200,
          getContentText: () => JSON.stringify(response),
        };
      },
    },
    responses: [], calls, range,
  };
  vm.runInNewContext(readFileSync(join(__dirname, 'Code.gs'), 'utf8'), context);
  return context;
}

test('sends only previewed text, skips formulas and numbers, and leaves the sheet unchanged', () => {
  const values = [['A typo.', 12, false], ['secret', '  ', '🙂']];
  const h = sheet(values, [['', '', ''], ['=B1', '', '']]);
  const preview = h.getSelectionPreview();
  assert.equal(h.calls.length, 0);
  assert.equal(preview.cells.map(c => c.address).join(), 'A1,C2');
  h.responses.push({ applied_text: 'A fix.' }, { applied_text: '🙂' });
  const { results } = h.reviewSelection('private', preview);
  assert.equal(results[0].suggestion, 'A fix.');
  assert.equal(h.calls.length, 2);
  assert.equal(h.calls[0].url, 'https://api.sapling.ai/api/v1/edits');
  assert.equal(h.calls[0].options.headers.Authorization, 'Bearer private');
  assert.deepEqual(JSON.parse(h.calls[0].options.payload), { text: 'A typo.', auto_apply: true, lang: 'auto' });
  assert.equal(values[0][0], 'A typo.');
});

test('no requests after stale selection, changed values, or missing key', () => {
  const values = [['before']];
  const h = sheet(values);
  const preview = h.getSelectionPreview();
  assert.ok(h.reviewSelection('', preview).error);
  assert.ok(h.reviewSelection('key', { ...preview, sheet: 456 }).error);
  values[0][0] = 'after';
  assert.ok(h.reviewSelection('key', preview).error);
  assert.equal(h.calls.length, 0);
});

test('rejects oversized and empty inputs before sending', () => {
  for (const grid of [[Array(21).fill('x')], [['x'.repeat(4001)]], [['  ', 1]]]) {
    const h = sheet(grid);
    assert.ok(h.getSelectionPreview().error);
    assert.equal(h.calls.length, 0);
  }
});

test('withholds partial results and stops at the first failed request', () => {
  const h = sheet([['one', 'two', 'three', 'four']]);
  h.responses.push({ degraded: {}, applied_text: 'unsafe' },
    { 'ignored-sentences': [{}] }, { status: 402, msg: 'private error' });
  const { results } = h.reviewSelection('key', h.getSelectionPreview());
  assert.equal(h.calls.length, 3);
  assert.ok(results[0].partial && results[1].partial);
  assert.match(results[2].error, /402/);
  assert.doesNotMatch(JSON.stringify(results), /unsafe|private/);
});

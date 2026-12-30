const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { join } = require('node:path');

// Stub just the UI and transport for commands that need a credential.
function harness() {
  const calls = [], errors = [], commands = new Map();
  const document = { version: 1, getText: () => ' quick ' };
  const editor = {
    document, selections: [{}], selection: { isEqual: other => editor.selection === other },
    edit: cb => { cb({ replace: (_, text) => { editor.replacement = text; } }); return true; },
  };
  const window = {
    activeTextEditor: editor,
    showErrorMessage: message => errors.push(message),
    showWarningMessage: () => 'Add',
    showQuickPick: options => options[0],
    showInformationMessage: () => {},
  };
  const vscode = {
    window, CodeActionKind: {},
    workspace: { onDidChangeTextDocument() {}, onDidCloseTextDocument() {} },
    languages: { createDiagnosticCollection: () => ({ delete() {} }), registerCodeActionsProvider() {} },
    commands: { registerCommand: (id, run) => commands.set(id, run) },
  };
  const state = {
    window, editor, calls, errors,
    run: name => commands.get('saplingReview.' + name)(),
    reply: { ok: true, json: () => ({ entry: 'quick' }) },
  };
  const module = {};
  vm.runInNewContext(fs.readFileSync(join(__dirname, 'extension.js'), 'utf8'), {
    module, AbortSignal, require: id => id === 'vscode' ? vscode : require(id),
    fetch: async (url, options) => {
      calls.push({ url, options });
      return state.reply;
    },
  });
  module.exports.activate({ subscriptions: [], secrets: { get: async () => 'test-token' } });
  return state;
}

test('dictionary confirms scope, handles cancellation and keeps keys out of URLs and bodies', async () => {
  const h = harness();
  h.window.showWarningMessage = () => undefined;
  await h.run('dictionary');
  assert.equal(h.calls.length, 0);
  h.window.showWarningMessage = () => 'Add';
  await h.run('dictionary');
  const [{ url, options }] = h.calls;
  assert.equal(url, 'https://api.sapling.ai/api/v1/dictionary');
  assert.equal(options.headers.Authorization, 'Bearer test-token');
  assert.deepEqual(JSON.parse(options.body), { entry: 'quick', case_sensitive: true });
  assert.deepEqual(h.errors, []);
});

test('team writes require team ID and confirmation and report access errors safely', async () => {
  const h = harness();
  const id = 'b80bd9c6-8b20-4bde-b312-2afcc7ae921c';
  h.window.showQuickPick = options => options[1];
  h.window.showInputBox = () => '';
  await h.run('dictionary');
  assert.equal(h.calls.length, 0);
  h.window.showInputBox = () => id;
  h.reply = { ok: false, status: 403 };
  await h.run('dictionary');
  assert.equal(h.calls[0].url, 'https://api.sapling.ai/api/v1/team/' + id + '/dictionary');
  assert.match(h.errors[0], /admin/);
});

test('synonym replaces only the selected term and refuses a stale choice', async () => {
  const h = harness();
  h.reply = { ok: true, json: () => ({ synonyms: ['fast'], neighbors: [] }) };
  await h.run('synonyms');
  assert.equal(h.editor.replacement, ' fast ');
  assert.deepEqual(JSON.parse(h.calls[0].options.body), { query: 'quick' });
  h.editor.replacement = null;
  h.window.showQuickPick = choices => { h.editor.document.version++; return choices[0]; };
  await h.run('synonyms');
  assert.equal(h.editor.replacement, null);
  assert.deepEqual(h.errors, []);
});

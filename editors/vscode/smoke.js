// Runs inside VS Code's extension host with --extensionTestsPath.
const assert = require('node:assert/strict');
const { commands, languages, window, workspace } = require('vscode');

exports.run = async () => {
  await commands.executeCommand('saplingReview.demo');
  const { document } = window.activeTextEditor;
  const suggestions = () => languages.getDiagnostics(document.uri).filter(d => d.source === 'Sapling');
  const [diagnostic] = suggestions();
  assert.equal(document.getText(diagnostic.range), 'likes');
  assert.match(diagnostic.message, /subject/);
  const actions = await commands.executeCommand('vscode.executeCodeActionProvider', document.uri, diagnostic.range);
  const fix = actions.find(action => action.title === 'Use “like”');
  assert.ok(fix?.edit);
  assert.ok(await workspace.applyEdit(fix.edit));
  assert.equal(document.getText(), 'Review this example. 💡 We like this idea.');
  assert.equal(suggestions().length, 0);
  console.log('Offline diagnostic and quick fix passed.');
};

const vscode = require('vscode');
const { review, alternatives, dictionaryPath } = require('./review');

const { commands, languages, window, workspace } = vscode;
const secret = 'sapling.apiKey';

class RequestError extends Error {}

async function post(key, path, data) {
  const response = await fetch('https://api.sapling.ai/api/v1/' + path, {
    method: 'POST',
    redirect: 'error',
    signal: AbortSignal.timeout(30000),
    headers: { Authorization: 'Bearer ' + key, 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!response.ok) {
    const help = {
      400: 'Check the selection or whether the entry already exists.',
      401: 'Set your Sapling API key again.',
      402: 'Check API billing before retrying.',
      403: 'Check the key’s permissions. Team changes require admin access.',
      429: 'Wait before trying again.',
    };
    throw new RequestError('Sapling returned HTTP ' + response.status + '. ' + (help[response.status] || ''));
  }
  return response.json();
}

function activate(context) {
  const diagnostics = languages.createDiagnosticCollection('Sapling');
  // Keep only the latest manual check per document. Discard responses that
  // arrive after a second check, an edit or a document close.
  const checks = new Map();
  function clear(document) {
    checks.delete(document);
    diagnostics.delete(document.uri);
  }
  context.subscriptions.push(diagnostics,
    workspace.onDidChangeTextDocument(e => clear(e.document)),
    workspace.onDidCloseTextDocument(clear));

  function register(name, run) {
    context.subscriptions.push(commands.registerCommand('saplingReview.' + name, async (...args) => {
      try {
        await run(...args);
      } catch (error) {
        // Avoid displaying request content or backend error bodies.
        window.showErrorMessage(error instanceof RequestError ? error.message :
          'Sapling could not complete this request. Check the connection or selection.');
      }
    }));
  }

  register('setKey', async () => {
    const key = await window.showInputBox({ password: true, prompt: 'Enter your Sapling API key' });
    if (key?.trim()) await context.secrets.store(secret, key.trim());
  });
  register('clearKey', async () => {
    await context.secrets.delete(secret);
    checks.clear();
    diagnostics.clear();
  });

  const changed = () => void window.showWarningMessage('The document changed. Select the text again.');
  function withSelection(name, limit, run) {
    register(name, async () => {
      const editor = window.activeTextEditor;
      if (!editor || editor.selections.length !== 1 || editor.selection.isEmpty) {
        return void window.showInformationMessage('Select one passage of text first.');
      }
      const { document, selection } = editor;
      const { version } = document;
      const text = document.getText(selection);
      if (!text.trim() || text.length > limit || (name !== 'check' && /[\r\n]/.test(text))) {
        return void window.showWarningMessage('Select ' + (name === 'check' ? 'text' : 'a term') +
          ' of up to ' + limit + ' characters.');
      }
      const current = () => !document.isClosed && document.version === version;
      const key = await context.secrets.get(secret);
      if (!key) return void window.showInformationMessage('Run “Sapling: Set API Key” first.');
      if (!current()) return changed();
      await run({ editor, document, selection, text, current, key });
    });
  }

  function display(document, base, text, response) {
    const items = [];
    const result = review(text, response);
    checks.set(document, items);
    for (const item of result.items) {
      const range = new vscode.Range(document.positionAt(base + item.from), document.positionAt(base + item.to));
      const diagnostic = new vscode.Diagnostic(range, item.message, vscode.DiagnosticSeverity.Information);
      diagnostic.source = 'Sapling';
      items.push({ diagnostic, replacement: item.replacement });
    }
    diagnostics.set(document.uri, items.map(item => item.diagnostic));
    if (result.partial) window.showWarningMessage('Sapling skipped part of this selection. Review it manually.');
    else if (!items.length) window.showInformationMessage('No suggestions for this selection.');
  }

  register('demo', async () => {
    const sentence = 'We likes this idea.';
    const prefix = 'Review this example. 💡 ';
    const document = await workspace.openTextDocument({ content: prefix + sentence, language: 'plaintext' });
    await window.showTextDocument(document);
    display(document, prefix.length, sentence, { edits: [{
      sentence_start: 0, sentence, start: 3, end: 8, replacement: 'like', error_type: 'R:VERB:SVA',
    }] });
  });

  withSelection('check', 10000, async ({ document, selection, text, current, key }) => {
    clear(document);
    const pending = [];
    checks.set(document, pending);
    const response = await post(key, 'edits', { text, lang: 'auto', include_banned_phrases: true });
    if (checks.get(document) !== pending || !current()) return;
    display(document, document.offsetAt(selection.start), text, response);
  });

  context.subscriptions.push(languages.registerCodeActionsProvider('*', {
    provideCodeActions(document, range) {
      return (checks.get(document) || []).flatMap(({ diagnostic, replacement }) => {
        if (replacement === null || !range.intersection(diagnostic.range)) return [];
        const title = replacement === '' ? 'Remove highlighted text' :
          replacement.trim() ? 'Use “' + replacement + '”' : 'Replace with whitespace';
        const action = new vscode.CodeAction(title, vscode.CodeActionKind.QuickFix);
        action.diagnostics = [diagnostic];
        action.edit = new vscode.WorkspaceEdit();
        action.edit.replace(document.uri, diagnostic.range, replacement);
        return [action];
      });
    },
  }, { providedCodeActionKinds: [vscode.CodeActionKind.QuickFix] }));

  withSelection('synonyms', 100, async ({ editor, selection, text, current, key }) => {
    const query = text.trim();
    const choices = alternatives(query, await post(key, 'thesaurus', { query }));
    if (!choices.length) return void window.showInformationMessage('No alternatives found.');
    const choice = await window.showQuickPick(choices, { placeHolder: 'Choose a replacement for “' + query + '”' });
    if (!choice) return;
    if (!current() || window.activeTextEditor !== editor || !editor.selection.isEqual(selection)) return changed();
    const applied = await editor.edit(builder => builder.replace(selection, text.replace(query, () => choice.label)));
    if (!applied) changed();
  });

  withSelection('dictionary', 100, async ({ text, current, key }) => {
    const entry = text.trim();
    const target = await window.showQuickPick(['Personal dictionary', 'Team dictionary'], {
      placeHolder: 'Where should “' + entry + '” be recognized?',
    });
    if (!target) return;
    let team;
    if (target === 'Team dictionary') {
      team = (await window.showInputBox({ prompt: 'Team UUID (admin access required)' }))?.trim();
      if (!team) return;
      try { dictionaryPath(team); } catch { throw new RequestError('Enter a valid team UUID.'); }
    }
    const scope = team ? 'everyone on team ' + team : 'your API key’s account';
    const confirmed = await window.showWarningMessage(
      'Add “' + entry + '” as a case-sensitive entry for ' + scope + '?', { modal: true }, 'Add');
    if (confirmed !== 'Add') return;
    if (!current()) return changed();
    const saved = await post(key, dictionaryPath(team), { entry, case_sensitive: true });
    if (saved.entry !== entry) throw new RequestError('Check the dictionary to confirm this entry.');
    window.showInformationMessage('Entry saved. Run the selection check again to refresh suggestions.');
  });
}

module.exports = { activate };

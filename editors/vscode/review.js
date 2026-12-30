const reasons = {
  'R:VERB:SVA': 'The verb should agree with its subject in number.',
  'M:DET:ART': 'A singular count noun often needs an article such as “a” or “the”.',
  'R:DET:ART': 'Check the article before this noun, including the sound that follows it.',
  'R:SPACE': 'Use one space between words.',
  'R:SPELL': 'Check the spelling of this word.',
  'R:VERB:TENSE': 'Check whether the verb tense matches the time of the action.',
  'M:PUNCT': 'A punctuation mark may be missing here.',
};

function explain(edit) {
  const reason = edit.description?.trim() || reasons[edit.error_type]
    || edit.general_error_type || 'Review this wording.';
  if (edit.replacement === null) return reason;
  if (edit.replacement === '') return reason + ' Remove the highlighted text.';
  if (!edit.replacement.trim()) return reason + ' Replace with whitespace.';
  return reason + ' Suggestion: ' + edit.replacement;
}

// The API counts Unicode code points. VS Code uses UTF-16 document offsets.
function review(text, result) {
  if (!Array.isArray(result.edits)) throw new Error('Missing edits');
  const offsets = [0];
  for (const point of text) offsets.push(offsets.at(-1) + point.length);
  const items = result.edits.map(edit => {
    const { sentence_start: base, start, end, sentence, replacement } = edit;
    if (![base, start, end].every(Number.isSafeInteger) || base < 0 || start < 0 ||
        end < start || base + end >= offsets.length || typeof sentence !== 'string' ||
        end > Array.from(sentence).length || !text.startsWith(sentence, offsets[base]) ||
        !(replacement === null || typeof replacement === 'string')) {
      throw new Error('Edit does not match the selection');
    }
    return { from: offsets[base + start], to: offsets[base + end], replacement, message: explain(edit) };
  });
  return { items, partial: Boolean(result.degraded || result['ignored-sentences']?.length) };
}

function alternatives(query, result) {
  if (!Array.isArray(result.synonyms) || !Array.isArray(result.neighbors)) {
    throw new Error('Missing thesaurus results');
  }
  const seen = new Set([query.trim().toLowerCase()]);
  const choices = [];
  function add(term, description) {
    if (typeof term !== 'string' || /[\r\n]/.test(term)) return;
    const label = term.trim().replaceAll('_', ' ');
    if (!label || seen.has(label.toLowerCase())) return;
    seen.add(label.toLowerCase());
    choices.push({ label, description });
  }
  for (const term of result.synonyms) add(term, 'Synonym');
  for (const [, term] of result.neighbors) add(term, 'Related term');
  return choices;
}

function dictionaryPath(team) {
  if (team === undefined) return 'dictionary';
  if (!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/i.test(team)) {
    throw new Error('Invalid team ID');
  }
  return 'team/' + team + '/dictionary';
}

module.exports = { review, alternatives, dictionaryPath };

const test = require('node:test');
const assert = require('node:assert/strict');
const { review, alternatives, dictionaryPath } = require('./review');

const edits = [{ sentence: '🙂 He go.', sentence_start: 3, start: 5, end: 7,
  replacement: 'goes', error_type: 'R:VERB:SVA' }];

test('maps both pre-sentence and in-sentence emoji to UTF-16', () => {
  const text = '💡. 🙂 He go.';
  const { items: [item], partial } = review(text, { edits });
  assert.equal(text.slice(item.from, item.to), 'go');
  assert.match(item.message, /agree with its subject/);
  assert.equal(partial, false);
});

test('described bans are distinct from deletions and insertions', () => {
  const edit = { sentence: 'This', sentence_start: 0, start: 0, end: 4 };
  const { items, partial } = review('This', { degraded: {}, edits: [
    { ...edit, replacement: null, description: 'Banned by your style rule.' },
    { ...edit, replacement: '' },
    { ...edit, end: 0, replacement: 'Try ' },
  ] });
  assert.equal(items[0].message, 'Banned by your style rule.');
  assert.equal(items[0].replacement, null);
  assert.match(items[1].message, /Remove/);
  assert.equal(items[2].from, items[2].to);
  assert.equal(partial, true);
  assert.ok(review('x', { edits: [], 'ignored-sentences': [{}] }).partial);
});

test('refuses mismatched text, inverted spans and offsets outside the sentence', () => {
  assert.throws(() => review('different', { edits }));
  for (const end of [-1, 1, 5.5, 9, undefined]) {
    assert.throws(() => review('💡. 🙂 He go. More.', { edits: [{ ...edits[0], end }] }));
  }
});

test('keeps related terms separate and prefers unique synonyms', () => {
  assert.deepEqual(alternatives('Quick', {
    synonyms: ['quick', 'fast', 'lightning_fast'], neighbors: [[0.9, 'Fast'], [0.8, 'speed']],
  }), [
    { label: 'fast', description: 'Synonym' },
    { label: 'lightning fast', description: 'Synonym' },
    { label: 'speed', description: 'Related term' },
  ]);
});

test('team dictionary writes require an explicit valid team ID', () => {
  const id = 'b80bd9c6-8b20-4bde-b312-2afcc7ae921c';
  assert.equal(dictionaryPath(), 'dictionary');
  assert.equal(dictionaryPath(id), 'team/' + id + '/dictionary');
  for (const value of ['', '../dictionary', id + '?q=x']) assert.throws(() => dictionaryPath(value));
});

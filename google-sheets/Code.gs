/** @OnlyCurrentDoc */
function onOpen() {
  SpreadsheetApp.getUi().createMenu('Sapling')
    .addItem('Review selected cells', 'openReview')
    .addToUi();
}

function openReview() {
  const dialog = HtmlService.createHtmlOutputFromFile('Review').setWidth(520).setHeight(540);
  SpreadsheetApp.getUi().showModalDialog(dialog, 'Review selected cells');
}

// Return plain strings and numbers. Dates cannot cross google.script.run.
function getSelectionPreview() {
  const list = SpreadsheetApp.getActiveRangeList();
  const ranges = list && list.getRanges();
  if (!ranges || ranges.length !== 1) return { error: 'Select one rectangle of cells.' };
  const range = ranges[0];
  if (range.getNumRows() * range.getNumColumns() > 20) {
    return { error: 'Select at most 20 cells, including blanks.' };
  }
  const formulas = range.getFormulas();
  const values = range.getValues();
  const cells = [];
  for (let row = 0; row < values.length; row++) {
    for (let col = 0; col < values[row].length; col++) {
      const text = values[row][col];
      if (formulas[row][col] || typeof text !== 'string' || !text.trim()) continue;
      const address = range.getCell(row + 1, col + 1).getA1Notation();
      if (text.length > 4000) return { error: address + ' exceeds the 4,000 character sample limit.' };
      cells.push({ address, text });
    }
  }
  if (!cells.length) return { error: 'Select at least one non-empty text cell without a formula.' };
  return { sheet: range.getSheet().getSheetId(), range: range.getA1Notation(), cells };
}

function reviewSelection(key, preview) {
  if (typeof key !== 'string' || !key.trim()) return { error: 'Enter your key.' };
  const current = getSelectionPreview();
  // Re-read server-side. Only send the exact text that was previewed.
  if (current.error || !preview || preview.sheet !== current.sheet || preview.range !== current.range ||
      !Array.isArray(preview.cells) || current.cells.length !== preview.cells.length ||
      current.cells.some(({ address, text }, i) => !preview.cells[i] ||
        address !== preview.cells[i].address || text !== preview.cells[i].text)) {
    return { error: 'Selection changed. Reopen the review to preview it again.' };
  }
  const results = [];
  for (const cell of current.cells) {
    const result = checkCell_(key.trim(), cell.text);
    results.push({ address: cell.address, ...result });
    // Keep completed results and stop incurring charges on failure.
    if (result.error) break;
  }
  return { results };
}

function checkCell_(key, text) {
  try {
    const response = UrlFetchApp.fetch('https://api.sapling.ai/api/v1/edits', {
      method: 'post',
      headers: { Authorization: 'Bearer ' + key },
      contentType: 'application/json',
      payload: JSON.stringify({ text, auto_apply: true, lang: 'auto' }),
      followRedirects: false,
      muteHttpExceptions: true,
    });
    const status = response.getResponseCode();
    if (status !== 200) {
      const guidance = {
        401: 'Check your key.', 402: 'Check API billing.', 429: 'Wait before trying again.',
      };
      return { error: 'HTTP ' + status + '. ' + (guidance[status] || 'Check this cell manually.') };
    }
    const data = JSON.parse(response.getContentText());
    if (data.degraded || (data['ignored-sentences'] || []).length) {
      return { partial: true };
    }
    if (typeof data.applied_text !== 'string') return { error: 'Missing corrected text.' };
    return { suggestion: data.applied_text };
  } catch (error) {
    return { error: 'Could not confirm the result. Check usage before retrying.' };
  }
}

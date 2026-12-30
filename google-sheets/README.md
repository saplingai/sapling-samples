# Review selected cells in Google Sheets

A bound Apps Script adds **Sapling → Review selected cells**. Preview text,
send it for a grammar check, and compare the suggestions with the original
cells in a dialog. The script never writes to the sheet.

## Try a preview

1. Create a private spreadsheet. Only use a script you control. Anyone who can
   edit a bound script could change how it handles a key or your text.
2. Open **Extensions → Apps Script**. Replace the contents of `Code.gs` with
   [Code.gs](Code.gs). Add an HTML file named `Review` and paste
   [Review.html](Review.html) into it. Save and reload the spreadsheet.
3. Type `We likes this idea.` in A1, `=A1` in A2 and a number in A3.
   Select A1:A3 and open the Sapling menu. Review Google's authorization
   prompt for access to the current spreadsheet and external requests.
4. Only A1 should appear. Close the dialog to stop here for free.

## Run a live check

Use a [development API key](https://sapling.ai/api_settings). Review the
[pricing](https://sapling.ai/docs/api/pricing/) and the preview before choosing
**Send to Sapling**. Each previewed cell makes a separate
[grammar request](https://sapling.ai/docs/api/edits-overview/) with automatic
corrections enabled. The key is passed to the bound script for that check.
The script does not save it. Never put a private key in a cell or the source.

- Select one rectangle of up to 20 cells, including blanks. Each text cell can
  contain at most 4,000 UTF-16 units. These are sample limits.
- The preview skips cells that have formulas, numbers, dates, booleans and blank
  text. Check the list for hidden rows or text produced by a spilled array.
  Anything in the preview will be sent, including text in hidden rows.
- A changed selection or changed preview text cancels the check. An incomplete
  response is flagged for manual review. A request error stops the run. Check
  usage before retrying and select only the remaining cells to avoid repeats.
- Copy only suggestions you have reviewed. Paste as plain text and watch for
  leading formula characters such as `=`.

The dialog uses [Apps Script HTML service](https://developers.google.com/apps-script/guides/html/communication)
and [the active range list](https://developers.google.com/apps-script/reference/spreadsheet/spreadsheet-app#getActiveRangeList()).
To test the script offline with simulated Sheets and HTTP responses, run
`node --test review.test.js` in this directory using Node 20 or newer.

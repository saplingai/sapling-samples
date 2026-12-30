# sapling-samples

Examples of how you can use Sapling's JavaScript and Python libraries, including grammar checking and AI detection.

## Preview detector results offline

From the repository root, run either command to try two synthetic results.
One shows a signal for human review. The other shows when to withhold the score.
Both run locally without a key or dependencies.

```sh
python3 python/scripts/get_ai_detection.py
node javascript/script/get_ai_detection.mjs
```

You can also [compare two score thresholds offline](python/scripts/#compare-two-thresholds-offline).
See which rows change and how many false positives and misses each cutoff produces.

For a public model lookup or a paid check, follow the [Python](python/scripts/#ai-detection)
or [Node.js](javascript/script/#ai-detection) instructions. The free API trial excludes
AI detection. [Review pricing](https://sapling.ai/docs/api/pricing/) before using
`--live`. Keep private keys on your server. If a check returns HTTP 402,
[review detector billing](https://sapling.ai/api_settings?tool=detector&input=text&tab=billing#billing)
before retrying.

## Review documents offline

[Open the document review sample](python/document_review/) to try a synthetic
editorial queue in your browser. Inspect flagged passages, see when scores
are withheld and export your own review decisions. A separate Python command
validates your intake CSV offline. Only `--live` sends files for paid scoring.
Already have a finished text job? [Read it into the review queue](python/document_review/#review-a-finished-bulk-text-job)
without submitting the text again. For [jobs from a saved plan](python/document_review/#match-a-job-to-the-original-jsonl),
check the returned IDs and retain the original row numbers across jobs.

## All examples

For examples that call the API, [register](https://sapling.ai/user/register)
and get the appropriate key from [API settings](https://sapling.ai/api_settings).

| Sample | Description |
|--------|-------------|
| [`html/`](html/) | Minimal HTML pages using the Sapling browser SDK, for grammar checking and AI detection |
| [`editors/`](editors/) | Sapling SDK integrated with rich-text editors: CKEditor, Froala, Lexical, Quill, TinyMCE and Tiptap |
| [Google Sheets](google-sheets/) | Preview selected cells and review grammar suggestions without changing the sheet. |
| [VS Code](editors/vscode/) | Review selected text, see explanations, choose synonyms and save dictionary entries. Includes an offline example. |
| [`javascript/script/`](javascript/script/) | Node.js scripts using `@saplingai/sapling-js` for grammar checking and AI detection (ES module and CommonJS) |
| [`javascript/react-app/`](javascript/react-app/) | React app built with Vite, with a Check AI button |
| [`javascript/vue-app/`](javascript/vue-app/) | Vue 3 app built with Vite, with a Check AI button |
| [`javascript/angular-app/`](javascript/angular-app/) | Angular app with a Check AI button |
| [`javascript/express-app/`](javascript/express-app/) | Express backend that proxies Sapling API calls so the API key stays private, with a React frontend and a Check AI button |
| [`python/scripts/`](python/scripts/) | Python scripts using the `sapling-py` client, for grammar checking, AI detection and text analysis |
| [`python/document_review/`](python/document_review/) | Check multiple files, resume interrupted uploads and review results in an offline browser |
| [`dart/`](dart/) | Dart script that calls the HTTP API and applies edits to text |

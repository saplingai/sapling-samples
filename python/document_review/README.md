# Review a batch of documents with the AI Detector API

An editor receives several submissions, checks each against the original and
records a next step. This example joins those decisions to an intake CSV by
document ID. It keeps the private API key on the server and the review page offline.

## Try the review queue offline

Download [review.html](review.html) and open the saved file in a modern browser.
The built-in synthetic queue needs no account, packages or network connection.

1. Open **D0001** and expand **View offsets** to inspect three flagged passages.
2. Choose **Request context** and **Draft history**, then **Record and continue**.
   Compare the next few documents with the first. A partial document, low
   confidence or missing coverage withholds the score.
3. **Export decisions** downloads a JSON file. Reopen the same queue and choose
   **Restore decisions** to carry on. Changes stay in the tab until you export.
   Restoring replaces the decisions in the tab. Keep one reviewer per copy.

![Synthetic review queue with a mixed signal, passage locations and human decision controls](screenshots/review.png)

## Prepare a real intake offline

From the repository root, use Python 3.9+ and a trusted local directory
**outside the checkout**. Put the originals and a UTF-8 `intake.csv` in that
directory. The two column names and their order matter.

```csv
id,file
D0001,submissions/article.pdf
D0002,submissions/draft.docx
D0003,submissions/translation.txt
```

```sh
python3 python/document_review/check_documents.py /path/to/intake.csv
```

This command makes no requests, even if a key is set. The sample checks all rows
before any paid run. It accepts up to 500 files, each at most 30,000,000 bytes.

- Assign each file a stable ID of `D` and 4–10 digits. Keep names out of IDs.
  Repeated IDs and duplicate file contents fail validation.
- Use relative paths within the CSV directory. The sample accepts PDF, DOCX,
  PPTX, ODT and UTF-8 TXT, Markdown (`.md`) or HTML (`.html`, `.htm`).
- Preflight checks readability, size, extension and basic file signatures.
  It cannot tell if an encrypted PDF, a scan or an Office archive will yield text.

## Send files only when ready to pay

**AI detection requires paid API access, including testing.** Review
[pricing](https://sapling.ai/docs/api/pricing/) and
[set up file access](https://sapling.ai/start/api/detector?input=file).
Only upload files you have permission to process. A request can incur a
charge even if you withhold the score or lose the response.

On your server, install [Requests](https://pypi.org/project/requests/)
in a virtual environment. Set `SAPLING_API_KEY` through your secret manager
or read it without displaying it in Bash.

```bash
python3 -m pip install requests
read -rsp "Private API key (hidden) " SAPLING_API_KEY && export SAPLING_API_KEY
python3 python/document_review/check_documents.py /path/to/intake.csv --live
```

Each pending file goes to [POST /api/v1/file-aidetect](https://sapling.ai/docs/api/detector/#checking-files)
once, in CSV order, with `zero_retention: true`. The upload uses a generic
filename. The file itself can still include identifying content and metadata.
The example waits at least a second between request starts. Other clients
on the account share the rate limit. Run one worker per intake.

Open **review.html** and choose **Open queue** to load `intake.review.json`
from beside the CSV. Use the CSV privately to find the original for each ID.

## Resume safely

Keep the CSV, its row order, input files and sibling `intake.review.sqlite3`
ledger together. The uploader rechecks the file fingerprints before sending.
It commits a claim to the ledger **before** each upload. An interrupted request
can therefore be marked unconfirmed even if it never reached the API.

| What happened | What to do |
| --- | --- |
| Interrupted, timeout, unexpected response or service error | Check usage and reconcile the unconfirmed request. Both resume commands skip it. A new submission could charge again. |
| More rows are waiting | Run the same `--live` command. It sends only pending rows. |
| HTTP 401, 402, 403 or 429 | Check access, [billing and credits](https://sapling.ai/api_settings?tool=detector&input=file&tab=billing#billing) or rate limits first. Add `--retry-denied` to `--live` to include these rows **and** pending rows. |
| Unreadable document | Obtain a readable copy. Submit just the replacement in a separate intake if appropriate. |
| Queue missing or stale | Use `--export` instead of `--live` to rebuild it offline from the ledger, then restore decisions from the same batch. |

A paid run exits with `0` when every row has a result, `2` when it reaches
the end with unresolved rows, and `1` on a pause or local failure.
An inconclusive result still needs a human decision. Check the queue by ID
before routing work. A new CSV name, a copied or stale ledger, or deleting
local state can defeat duplicate protection. This sample cannot guarantee
exactly-once billing across machines or recover a lost API response.

## Interpret and protect the output

The workbench shows the reported model, language support and number of
normalized characters scored. Older responses can lack coverage information.
A scoring cap of 200,000 characters may cut the extracted text. Even without
truncation, extraction can miss images, slides or other content.

- The document score ranges from 0 to 1. Higher scores suggest more AI-like
  writing. The flagged share is the fraction of text in flagged sentences.
  The strip shows up to the first 20 reported spans. Offsets are zero-based,
  end-exclusive Unicode character positions in normalized extracted text.
  They do not locate text on the original page.
- Insufficient text, unsupported or unknown language, low confidence,
  incomplete results and unknown or partial coverage withhold the signal.
  A detector can make mistakes. Use original sources and revision history.
  Never use the output alone to determine authorship or take adverse action.
- **Export decisions** writes only the schema, batch ID and recorded rows
  with `id`, `action`, `basis` and `recorded_at` (UTC). Join on batch and ID.
  This page does not contact authors, publish decisions or upload files.

The API's [zero-retention option](https://sapling.ai/docs/api/detector/#data-retention)
does not delete local files. The SQLite ledger contains file fingerprints,
IDs and result metadata. The queue omits file paths, fingerprints, text and
keys. Treat the CSV, ledger, queues, decision exports, browser downloads
and any backups as sensitive. Keep them in access-controlled storage,
protect against tampering and remove them according to your retention policy
once the intake is closed. Only open trusted local files.

## Run the tests

```sh
cd python/document_review
python3 -m unittest -v
```

The Python tests use Requests with an offline HTTP adapter. For the optional
browser tests, install `playwright` and its Chromium browser first. Set
`CHROME_PATH` to use an existing Chromium executable.

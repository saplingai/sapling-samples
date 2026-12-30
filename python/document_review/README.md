# Review a batch of documents with the AI Detector API

An editor receives several submissions, checks each against the original and
records a next step. This example joins those decisions to an intake CSV by
document ID or to a [finished text job](#review-a-finished-bulk-text-job) by
input position. It keeps the private API key on the server and the review page offline.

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

## Review a finished bulk text job

If you already submitted an [asynchronous text job](https://sapling.ai/docs/api/detector/#asynchronous-bulk-ai-detection),
use the reader before the results expire. It makes **GET requests only**.
It never submits text, creates a report or retries failed work.

From the repository root, use Python 3.9+ on your server with Requests installed
and `SAPLING_API_KEY` set to the private key for that job. Set `BULK_ID` to the
original job UUID. Choose a new file in a private directory.

```sh
python3 -m pip install requests
python3 python/document_review/review_bulk.py "$BULK_ID" --output /path/to/articles.review.json
```

For a pinned run, append `--expected-version 20261210`, substituting your model
version. The reader checks every successful row against the requested version
and honors a strict job pin when reported. Without a pin, different rows can
use different models. The page shows each reported version.

The command checks status once. If the job is queued or running, try again
when processing finishes. It validates all pages and row counts before
writing anything. A successful export can contain failed rows, even if
all rows failed. Keep the count in the command output with the queue.

1. Open the latest **review.html**, choose **Open queue** and select the JSON.
2. Match `D0001` to the first item in this job (index 0). For up to 1,000 items,
   each local ID is the job index plus one, padded to four digits. **Failed rows**
   keeps the gaps visible. Filtering never renumbers later items.
3. Export decisions as usual. Downloading the same job again to a new filename
   preserves the batch label, so those decisions can be restored. The label is
   derived from the job UUID. The queue omits the UUID, submitted IDs, original
   text, callback details and raw errors.

Bulk text may be absent from the API response. The reader does not require it,
calculate extraction coverage or create a file-upload ledger. The original
job's retention and expiry rules still apply. Protect local downloads separately.

### Match a job to the original JSONL

If you split the input with `sapling bulk-detect plan` in `sapling-py` 4.20+,
keep the original file, saved plan and job receipts together. Use a unique,
opaque `id` for every row across the full input. Keep all files unchanged.
From the same server, set `BULK_ID` to the receipt for job 2 and run

```sh
python3 python/document_review/review_bulk.py "$BULK_ID" \
  --plan ./intake/manifest.json --job-number 2 \
  --output /path/to/articles-2.review.json
```

Job numbers start at 1. The two flags go together. Before any GET, the reader
checks the manifest's filenames, offsets and totals, then reads only the selected
job file (`job-000002.jsonl`). It checks unique, nonblank IDs within that job.
The planner checks duplicates across jobs. Use ordinary files on POSIX without
symlinks or `..` in the path. This sample accepts up to 10,000 jobs, a 4 MB
manifest and an 8 MB job file.

The reader matches the item count, combined Unicode character count and every
returned ID in order, including failures. These checks cannot verify text identity.
If a check fails, compare the saved receipt and original files before continuing.
The single-job command without these flags only verifies positions within the job.

For example, when job 1 held 166 rows, job 2 starts at zero-based index 166.
In job 2, `D0001` has index 0 and maps to **original row 167** in the full JSONL.
The queue and decisions include a `plan` object with only `job_number` and
`start_index`. Each recorded decision adds its one-based `original_row` equal
to `start_index + index + 1`. Restoring requires the same batch and positions.
The browser never needs the manifest, source files, submitted IDs or retry keys.

[View the second job](screenshots/planned-review.png) or
[a failed row on mobile](screenshots/planned-failure-mobile.png) with synthetic data.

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

## Resume file uploads safely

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

The workbench shows the reported model and language support. For uploads it
shows the number of normalized characters scored when available. Older file
responses can lack coverage information.
A scoring cap of 200,000 characters may cut the extracted text. Even without
truncation, extraction can miss images, slides or other content.

- The document score ranges from 0 to 1. Higher scores suggest more AI-like
  writing. The flagged share is the fraction of text in flagged sentences.
  The strip shows up to the first 20 reported spans. Offsets are zero-based,
  end-exclusive Unicode character positions in normalized extracted text.
  They do not locate text on the original page.
- Insufficient text, unsupported or unknown language, low confidence,
  incomplete results, truncation and unknown file coverage withhold the signal.
  A detector can make mistakes. Use original sources and revision history.
  Never use the output alone to determine authorship or take adverse action.
- **Export decisions** writes the schema, batch ID and recorded rows with
  `id`, `action`, `basis` and `recorded_at` (UTC). Planned jobs also include
  the position fields above. Join on batch and local ID.
  This page does not contact authors, publish decisions or upload files.

The uploader's [zero-retention option](https://sapling.ai/docs/api/detector/#data-retention)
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

The Python tests use Requests with an offline HTTP adapter. Install
`sapling-py>=4.20` to run the optional planner integration test. For the
browser tests, install `playwright` and its Chromium browser first. Set
`CHROME_PATH` to use an existing Chromium executable.

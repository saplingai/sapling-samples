"""Check a CSV locally. Only --live sends documents to the paid file API."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import time

ENDPOINT = 'https://api.sapling.ai/api/v1/file-aidetect'
BILLING = 'https://sapling.ai/api_settings?tool=detector&input=file&tab=billing#billing'
FORMATS = {'pdf', 'docx', 'pptx', 'odt', 'txt', 'md', 'html', 'htm'}
MAX_BYTES = 30_000_000
MAX_DOCUMENTS = 500
MODEL = re.compile('(?:ml)?[0-9]{8}')
DENIED = {401: 'auth', 402: 'billing', 403: 'auth', 429: 'rate_limit'}
GUIDANCE = {
    'auth': 'Check SAPLING_API_KEY and API access.',
    'billing': 'HTTP 402. Check payment, credits and monthly limits at ' + BILLING,
    'rate_limit': 'HTTP 429. Wait for the account limit to reset.',
    'unknown': 'An upload may have been billed. Reconcile usage before submitting it again.',
}


class Stopped(Exception):
    """Only raise this with a message safe to print."""


def read_document(path, row):
    def reject():
        raise Stopped(f'Row {row} needs a readable, nonempty file of a supported type and size.')

    try:
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            reject()
        with path.open('rb') as stream:
            content = stream.read(MAX_BYTES + 1)
        kind = path.suffix[1:].lower()
        if not content or len(content) > MAX_BYTES or kind not in FORMATS:
            reject()
        # Catch obvious mismatches without parsing untrusted archives or rendering HTML.
        if kind == 'pdf':
            if not content.startswith(b'%PDF-'):
                reject()
        elif kind in ('pptx', 'docx', 'odt'):
            if not content.startswith(b'PK\x03\x04'):
                reject()
        elif b'\0' in content or not content.decode('utf-8-sig').strip():
            reject()
    except (OSError, UnicodeError):
        reject()
    return content


def preflight(manifest):
    """Validate every row before making the first paid request."""
    documents = {}
    seen = set()
    root = manifest.parent.resolve(strict=True)
    with manifest.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != ['id', 'file']:
            raise Stopped('Use the CSV header id,file.')
        for row, fields in enumerate(reader, 2):
            if len(documents) >= MAX_DOCUMENTS:
                raise Stopped(f'Use at most {MAX_DOCUMENTS} documents per intake.')
            if len(fields) != 2 or not re.fullmatch(r'D[0-9]{4,10}', fields[0]):
                raise Stopped(f'Row {row} needs an opaque ID like D0001 and a relative file path.')
            doc_id, name = fields
            if doc_id in documents:
                raise Stopped(f'Row {row} repeats a document ID.')
            path = Path(name)
            if path.is_absolute() or '..' in path.parts:
                raise Stopped(f'Row {row} must stay inside the CSV directory.')
            try:
                path = (root / path).resolve(strict=True)
                path.relative_to(root)
            except (OSError, RuntimeError, ValueError):
                raise Stopped(f'Row {row} must point to a file inside the CSV directory.')
            digest = hashlib.sha256(read_document(path, row)).hexdigest()
            if digest in seen:
                raise Stopped(f'Row {row} repeats the contents of another file.')
            seen.add(digest)
            documents[doc_id] = (path, digest)
    if not documents:
        raise Stopped('Add at least one document to the CSV.')
    return documents


def probability(value):
    return type(value) in (int, float) and 0 <= value <= 1


def ranges(segments, characters):
    """Keep only bounded, ordered offsets into the scored text. Never keep excerpts."""
    if not isinstance(segments, list):
        return None
    spans = []
    for item in segments:
        if not isinstance(item, dict):
            return None
        start, end = item.get('start'), item.get('end')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= characters:
            return None
        if spans and start < spans[-1][1]:
            return None
        spans.append([start, end])
    return {'count': len(spans), 'offsets': spans[:20]}


def summarize(data, *, submitted_text=False):
    """Only file uploads need extraction coverage. Bulk text may omit its original."""
    if not isinstance(data, dict) or not ('score' in data or 'verdict' in data):
        return 'unknown', None
    source = data.get('source')
    source = source if isinstance(source, dict) else {}
    count, cut = source.get('characters'), source.get('truncated')
    valid = type(count) is int and 0 <= count <= 200_000 and type(cut) is bool
    truncated = cut is True or data.get('truncated') is True
    language = data.get('language')
    code = language.get('code') if isinstance(language, dict) else None
    version = data.get('version')
    supported, low = data.get('language_supported'), data.get('low_confidence')
    evidence = {
        'source': {'characters': count, 'truncated': truncated} if valid and not submitted_text else None,
        'language': code if isinstance(code, str) and re.fullmatch('[a-z]{2,3}', code) else None,
        'language_supported': supported if type(supported) is bool else None,
        'low_confidence': low if type(low) is bool else None,
        'version': version if isinstance(version, str) and MODEL.fullmatch(version) else None,
        'signal': None,
    }
    verdict, score, fraction = data.get('verdict'), data.get('score'), data.get('ai_fraction')
    if truncated:
        status = 'truncated'
    elif verdict == 'insufficient_text':
        status = 'insufficient_text'
    elif supported is False:
        status = 'unsupported'
    elif low is True:
        status = 'low_confidence'
    elif not submitted_text and not valid:
        status = 'coverage_unknown'
    elif ((not submitted_text and not count) or not evidence['language']
          or supported is not True or low is not False
          or verdict not in ('human', 'mixed', 'ai') or not probability(score)
          or (fraction is not None and not probability(fraction))):
        status = 'incomplete'
    else:
        status = 'signal'
        evidence['signal'] = {'verdict': verdict, 'score': score, 'ai_fraction': fraction,
                              'spans': None if submitted_text else ranges(data.get('segments'), count)}
    return status, evidence


def interpret(response):
    if response.status_code in DENIED:
        return DENIED[response.status_code], None
    if response.status_code == 200:
        return summarize(response.json())
    if response.status_code == 400:
        body = response.json()
        if isinstance(body, dict) and body.get('code') in ('file_text_unreadable', 'unsupported_file_type'):
            return 'unreadable', None
    return 'unknown', None


def private_api():
    key = os.environ.get('SAPLING_API_KEY', '').strip()
    if (key in ('', '<YOUR_API_KEY>', 'YOUR_API_KEY') or not key.isascii()
            or not key.isprintable() or ' ' in key):
        raise Stopped('Set SAPLING_API_KEY to your private key.')
    try:
        import requests
    except ImportError:
        raise Stopped('Install requests with python3 -m pip install requests.')

    def authorize(request):
        # An explicit auth callable also prevents automatic .netrc authentication.
        request.headers['Authorization'] = 'Bearer ' + key
        return request

    return requests, authorize


def paid_uploader():
    requests, authorize = private_api()

    def upload(extension, content):
        # One private request. Keep the real filename, intake ID and paths local.
        try:
            response = requests.post(
                ENDPOINT,
                auth=authorize,
                data={'jsonParams': json.dumps({'zero_retention': True})},
                files={'file': ('submission.' + extension, content)},
                timeout=(10, 120), allow_redirects=False,
            )
            return interpret(response)
        except (requests.RequestException, ValueError, RecursionError):
            return 'unknown', None

    return upload


def prepare(db, documents, new_batch):
    # Store only local fingerprints, never paths, file contents or raw responses.
    expected = [(key, path.suffix[1:].lower(), digest) for key, (path, digest) in documents.items()]
    with db:
        db.execute('BEGIN IMMEDIATE')
        if new_batch:
            db.execute('CREATE TABLE batch (id TEXT)')
            db.execute('INSERT INTO batch VALUES (?)', (secrets.token_hex(12),))
            db.execute('''CREATE TABLE docs (id TEXT PRIMARY KEY, format TEXT, digest TEXT,
                          status TEXT DEFAULT 'pending', evidence TEXT)''')
            db.executemany('INSERT INTO docs (id, format, digest) VALUES (?, ?, ?)', expected)
        if db.execute('SELECT id, format, digest FROM docs ORDER BY rowid').fetchall() != expected:
            raise Stopped('The intake changed. Restore the original rows and files to resume.')


def write_queue(destination, batch, documents, *, replace=False, plan=None):
    """Publish the complete queue at once. Only a file ledger updates its own queue."""
    queue = {'schema': 'review-queue-v1', 'batch': batch, 'documents': documents}
    if plan is not None:
        queue['plan'] = plan
    stream = tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=destination.parent, delete=False)
    try:
        with stream:
            json.dump(queue, stream, allow_nan=False)
        if replace:
            os.replace(stream.name, destination)
        else:
            os.link(stream.name, destination)
    finally:
        Path(stream.name).unlink(missing_ok=True)


def snapshot(db, destination):
    """Atomically replace the public-facing queue from the durable local ledger."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        batches = db.execute('SELECT id FROM batch').fetchall()
        if len(batches) != 1 or not re.fullmatch('[0-9a-f]{24}', str(batches[0][0])):
            raise Stopped('Invalid ledger. Restore the original before continuing.')
        batch = batches[0][0]
        rows = db.execute('SELECT id, format, status, evidence FROM docs ORDER BY rowid')
        documents = [{'id': key, 'format': kind, 'status': status,
                      'evidence': json.loads(value) if value else None}
                     for key, kind, status, value in rows]
        write_queue(destination, batch, documents, replace=True)
    return documents


def run_live(db, queue, documents, retry_denied, upload):
    rows = snapshot(db, queue)
    next_start = 0
    for row, item in enumerate(rows, 2):
        status, doc_id = item['status'], item['id']
        if status != 'pending' and not (retry_denied and status in DENIED.values()):
            continue
        path, digest = documents[doc_id]
        time.sleep(max(0, next_start - time.monotonic()))
        content = read_document(path, row)
        if hashlib.sha256(content).hexdigest() != digest:
            raise Stopped(f'Row {row} changed after validation. No upload for this row.')
        # Commit BEFORE POST. A timeout, lost response or process crash cannot turn this
        # back into a pending job. A second runner must also win this conditional update.
        with db:
            claimed = db.execute("UPDATE docs SET status='unknown' WHERE id=? AND status=?",
                                 (doc_id, status))
        if not claimed.rowcount:
            continue
        snapshot(db, queue)
        next_start = time.monotonic() + 1.05
        status, evidence = upload(item['format'], content)
        with db:
            db.execute('UPDATE docs SET status=?, evidence=? WHERE id=?',
                       (status, json.dumps(evidence), doc_id))
        snapshot(db, queue)
        if status in GUIDANCE:
            raise Stopped(f'Paused at row {row}. ' + GUIDANCE[status])


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('manifest', type=Path, help='CSV with id,file columns')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--live', action='store_true', help='send pending documents for paid scoring')
    mode.add_argument('--export', action='store_true', help='rebuild the JSON from the ledger offline')
    parser.add_argument('--retry-denied', action='store_true',
                        help='include 401/402/403/429 rows with --live')
    args = parser.parse_args(argv)
    if args.retry_denied and not args.live:
        raise Stopped('--retry-denied requires --live.')
    manifest = args.manifest
    if manifest.suffix.lower() != '.csv':
        raise Stopped('Provide a CSV intake file.')
    ledger = manifest.with_suffix('.review.sqlite3')
    queue = manifest.with_suffix('.review.json')
    if not args.export:
        documents = preflight(manifest)
        if not args.live:
            print(f'Validated {len(documents)} documents offline. No uploads or charges.')
            return
    if ledger.is_symlink() or queue.is_symlink():
        raise Stopped('Use a local directory with regular output files.')
    if args.live:
        upload = paid_uploader()
    new_batch = not ledger.exists()
    if new_batch:
        if args.export or queue.exists():
            raise Stopped('Missing local ledger. Restore it before continuing.')
        # An empty or damaged existing ledger must never start a fresh set of uploads.
        with ledger.open('xb'):
            pass
    db = sqlite3.connect(ledger)
    try:
        if args.live:
            prepare(db, documents, new_batch)
            run_live(db, queue, documents, args.retry_denied, upload)
        rows = snapshot(db, queue)
        unresolved = sum(doc['evidence'] is None for doc in rows)
        print(f'Queue ready. {len(rows)} rows, {unresolved} without a result.')
        if unresolved:
            print('Open the queue to check files and reconcile possible charges.')
            if args.live:
                return 2
    finally:
        db.close()


def cli():
    os.umask(0o077)
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Stopped as error:
        raise SystemExit(str(error)) from None
    except KeyboardInterrupt:
        raise SystemExit('Interrupted. Keep the ledger and run --export to inspect progress.') from None
    except (OSError, ValueError, csv.Error, sqlite3.Error):
        raise SystemExit('Check the local CSV, files and ledger. Preserve existing progress.') from None


if __name__ == '__main__':
    cli()

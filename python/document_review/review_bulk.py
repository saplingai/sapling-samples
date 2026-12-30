"""Read an existing, finished text job into an offline review queue. GET only."""

import argparse
import hashlib
from pathlib import Path
import sys
from uuid import UUID

from check_documents import MODEL, Stopped, private_api, summarize, write_queue
from review_plan import load_job

ENDPOINT = 'https://api.sapling.ai/api/v1/aidetect/bulk'
PAGE_SIZE = 100


def require(condition):
    if not condition:
        raise Stopped('Incomplete or inconsistent bulk results. No queue was written.')


def metadata(data, bulk_id):
    require(isinstance(data, dict) and data.get('bulk_id') == bulk_id)
    total = data.get('total_items')
    require(type(total) is int and 1 <= total <= 1000)
    version = data.get('version')
    if 'strict_version' in data or 'version' in data:
        require(data.get('strict_version') is True and isinstance(version, str)
                and MODEL.fullmatch(version))
    return data.get('status'), total, version


def read_job(get, bulk_id, expected, planned=None):
    job = get()
    status, total, pin = metadata(job, bulk_id)
    if planned and (total != len(planned.ids) or type(job.get('total_chars')) is not int
                    or job['total_chars'] != planned.total_chars):
        raise Stopped('The job size does not match the selected plan entry. No queue was written.')
    if status in ('queued', 'running'):
        raise Stopped('This job is still processing. Run this reader again when it finishes.')
    succeeded, failed, pending = (job.get(k) for k in ('succeeded', 'failed', 'pending'))
    require(all(type(n) is int and n >= 0 for n in (succeeded, failed, pending)))
    require(not pending and succeeded + failed == total)
    require(status == ('succeeded' if not failed else 'failed' if not succeeded else 'partial'))
    if expected and ((pin and expected != pin) or (not pin and not succeeded)):
        raise Stopped('Cannot verify the requested model version. No queue was written.')

    documents = []
    failures = 0
    while len(documents) < total:
        offset = len(documents)
        page = get(offset)
        require(metadata(page, bulk_id) == (status, total, pin))
        require(type(page.get('offset')) is int and page['offset'] == offset)
        require(type(page.get('limit')) is int and page['limit'] == PAGE_SIZE)
        items = page.get('items')
        require(isinstance(items, list) and len(items) == min(PAGE_SIZE, total - offset))
        for index, item in enumerate(items, offset):
            require(isinstance(item, dict) and type(item.get('index')) is int and item['index'] == index)
            if planned and item.get('id') != planned.ids[index]:
                raise Stopped('Item IDs do not match the selected job in order. No queue was written.')
            result = item.get('result')
            if item.get('status') == 'failed':
                require(result is None)
                failures += 1
                state, evidence = 'failed', None
            else:
                require(item.get('status') == 'succeeded' and isinstance(result, dict))
                if (expected or pin) and result.get('version') != (expected or pin):
                    raise Stopped('A model version was missing or different. No queue was written.')
                state, evidence = summarize(result, submitted_text=True)
                require(evidence is not None)
            # Keep the original position, never copy an API item ID or failure message.
            documents.append({'id': f'D{index + 1:04d}', 'format': 'text',
                              'status': state, 'evidence': evidence})
    require(failures == failed)
    return documents, failures


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('bulk_id', help='UUID of an existing detector job')
    parser.add_argument('--output', required=True, type=Path, help='new *.review.json file')
    parser.add_argument('--expected-version', help='require the same model on every successful row')
    parser.add_argument('--plan', type=Path, help='private manifest.json from sapling bulk-detect plan')
    parser.add_argument('--job-number', help='one-based job number in --plan, requires an ID per row')
    args = parser.parse_args(argv)
    try:
        if str(UUID(args.bulk_id)) != args.bulk_id:
            raise ValueError
    except ValueError:
        raise Stopped('Provide a canonical lowercase job UUID.') from None
    if args.expected_version is not None and not MODEL.fullmatch(args.expected_version):
        raise Stopped('Use an eight-digit model version, optionally prefixed with ml.')
    output = args.output
    if (not output.name.endswith('.review.json') or output.exists() or output.is_symlink()
            or output.with_suffix('.sqlite3').exists() or not output.parent.is_dir()):
        raise Stopped('Choose a new *.review.json path in a private local directory.')
    if (args.plan is None) != (args.job_number is None):
        raise Stopped('Provide --plan and --job-number together.')
    planned = load_job(args.plan, args.job_number) if args.plan else None

    requests, authorize = private_api()
    url = ENDPOINT + '/' + args.bulk_id

    def get(offset=None):
        params = None if offset is None else {'offset': offset, 'limit': PAGE_SIZE}
        try:
            response = requests.get(url if offset is None else url + '/results', params=params,
                                    auth=authorize, timeout=(10, 60), allow_redirects=False)
            if response.status_code != 200:
                raise Stopped(f'HTTP {response.status_code}. Check access and job expiry.')
            return response.json()
        except (requests.RequestException, ValueError, RecursionError):
            raise Stopped('Could not read the job. No queue was written.') from None

    documents, failures = read_job(get, args.bulk_id, args.expected_version, planned)
    # Stable across downloads of the same job. The exported batch label omits its UUID.
    batch = hashlib.sha256(('review-bulk-v1:' + args.bulk_id).encode('ascii')).hexdigest()[:24]
    write_queue(output, batch, documents, plan=planned.position if planned else None)
    print(f'Queue ready. {len(documents)} text rows, {failures} failed.')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    except Stopped as error:
        raise SystemExit(str(error)) from None
    except (KeyboardInterrupt, OSError):
        raise SystemExit('Could not finish the export. Check the output directory.') from None

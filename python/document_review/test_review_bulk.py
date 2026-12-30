"""The reader must never submit, reorder, silently drop or expose an item."""

import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import requests

import review_bulk as reader
from check_documents import Stopped

try:
    from sapling import _bulk_plan, cli
except ImportError:
    cli = None


JOB = '86a804c7-14d2-4433-8a87-19aa38e86953'
PIN = '20261210'
GOOD = {'language': {'code': 'en'}, 'language_supported': True, 'low_confidence': False,
        'version': PIN, 'verdict': 'mixed', 'score': 0.53, 'ai_fraction': 0.37}
SECRET = 'DO_NOT_EXPORT'


def responses(rows, *, pinned=False, job=JOB):
    failures = rows.count(None)
    state = 'succeeded' if not failures else 'failed' if failures == len(rows) else 'partial'
    common = dict(bulk_id=job, status=state, total_items=len(rows))
    if pinned:
        common.update(strict_version=True, version=PIN)
    status = dict(common, succeeded=len(rows) - failures, failed=failures, pending=0,
                  callback={'url': f'https://example.org/{SECRET}'})
    items = [
        {'index': i, 'id': SECRET + '@example.org',
         'status': 'failed' if row is None else 'succeeded',
         'result': row, 'error': SECRET if row is None else None}
        for i, row in enumerate(rows)
    ]
    pages = [dict(common, offset=i, limit=reader.PAGE_SIZE, items=items[i:i + reader.PAGE_SIZE])
             for i in range(0, len(items), reader.PAGE_SIZE)]
    return [status, *pages]


def reply(message, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = message if isinstance(message, bytes) else json.dumps(message).encode()
    return response


class ReaderCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.output = Path(directory.name) / 'submission.review.json'
        adapter = patch('requests.adapters.HTTPAdapter.send')
        self.send = adapter.start()
        self.addCleanup(adapter.stop)
        credentials = patch.dict(os.environ, SAPLING_API_KEY=SECRET)
        credentials.start()
        self.addCleanup(credentials.stop)

    def read(self, pages, *args, job=JOB):
        self.send.reset_mock()
        self.send.side_effect = [reply(item) if isinstance(item, dict) else item for item in pages]
        logs = io.StringIO()
        with contextlib.redirect_stdout(logs):
            reader.main([job, '--output', str(self.output), *args])
        content = self.output.read_text(encoding='utf-8')
        self.assertNotIn(SECRET, content + logs.getvalue())
        self.assertNotIn(job, content + logs.getvalue())
        return json.loads(content)

    def reject(self, pages, *args, job=JOB):
        with self.assertRaises(Stopped) as caught:
            self.read(pages, *args, job=job)
        self.assertNotIn(SECRET, str(caught.exception))
        self.assertFalse(self.output.exists())


class BulkReviewTests(ReaderCase):
    def test_private_get_only_keeps_positions_across_ten_pages(self):
        rows = [dict(GOOD, text=SECRET, sentence_scores=[{'sentence': SECRET}])] * 1000
        rows[99] = rows[999] = None
        rows[100] = GOOD  # A response with no text or file metadata is valid.
        with patch('requests.sessions.get_netrc_auth', return_value=('other', 'account')):
            data = self.read(responses(rows, pinned=True), '--expected-version', PIN)
        self.assertEqual(self.send.call_count, 11)
        for i, call in enumerate(self.send.call_args_list):
            request = call.args[0]
            path = reader.ENDPOINT + '/' + JOB
            if i:
                path += f'/results?offset={(i - 1) * 100}&limit=100'
            self.assertEqual((request.method, request.url, request.body), ('GET', path, None))
            self.assertEqual(request.headers['Authorization'], 'Bearer ' + SECRET)
        docs = data['documents']
        self.assertEqual([doc['id'] for doc in docs], [f'D{i:04d}' for i in range(1, 1001)])
        self.assertEqual([doc['id'] for doc in docs if doc['status'] == 'failed'], ['D0100', 'D1000'])
        self.assertIsNone(docs[99]['evidence'])
        self.assertEqual(docs[100]['format'], 'text')
        self.assertIsNone(docs[100]['evidence']['source'])
        self.assertEqual(docs[100]['evidence']['signal']['score'], 0.53)

    def test_same_job_restores_a_stable_label_even_if_text_disappears(self):
        first = self.read(responses([dict(GOOD, text=SECRET)]))
        self.output.unlink()
        self.assertEqual(first, self.read(responses([GOOD]), '--expected-version', PIN))
        self.output.unlink()
        other = str(uuid4())
        self.assertNotEqual(first['batch'], self.read(responses([GOOD], job=other), job=other)['batch'])

    def test_inconclusive_signals_and_all_failed_jobs(self):
        rows = [dict(GOOD, low_confidence=True), dict(GOOD, language_supported=False),
                dict(GOOD, truncated=True), dict(GOOD, verdict='insufficient_text')]
        docs = self.read(responses(rows))['documents']
        self.assertEqual([d['status'] for d in docs],
                         ['low_confidence', 'unsupported', 'truncated', 'insufficient_text'])
        self.assertTrue(all(d['evidence']['signal'] is None for d in docs))
        self.output.unlink()
        self.assertEqual(self.read(responses([None]))['documents'][0]['status'], 'failed')

    def test_verify_strict_and_older_results_before_export(self):
        self.reject(responses([GOOD], pinned=True), '--expected-version', '20261202')
        for version in [None, '20261202']:
            self.reject(responses([dict(GOOD, version=version)], pinned=True))
            self.reject(responses([dict(GOOD, version=version)]), '--expected-version', PIN)
        self.reject(responses([None]), '--expected-version', PIN)
        pages = responses([GOOD], pinned=True)
        del pages[1]['strict_version']
        self.reject(pages)

    def test_reject_inconsistent_or_incomplete_pages_without_saving_a_prefix(self):
        for target, changes in [
            ('job', {'status': 'running'}), ('job', {'total_items': 1001}),
            ('job', {'bulk_id': str(uuid4())}), ('job', {'failed': False}),
            ('job', {'succeeded': 0, 'failed': 101}), ('job', {'pending': 1}),
            ('page', {'offset': 0}), ('page', {'limit': 1}), ('page', {'total_items': 102}),
            ('page', {'bulk_id': str(uuid4())}), ('page', {'status': 'partial'}),
            ('page', {'items': []}), ('page', {'items': [{}]}),
            ('item', {'index': 0}), ('item', {'status': 'queued'}),
            ('item', {'result': None}), ('item', {'result': {'text': SECRET}}),
            ('item', {'status': 'failed', 'result': None}),
        ]:
            with self.subTest(target=target, changes=changes):
                pages = responses([GOOD] * 101)
                target_obj = {'job': pages[0], 'page': pages[-1], 'item': pages[-1]['items'][0]}
                target_obj[target].update(changes)
                self.reject(pages)
        pages = responses([GOOD])
        pages[1]['items'][0]['index'] = False
        self.reject(pages)

    def test_no_http_errors_or_credentials_in_output(self):
        redirect = reply({}, 307)
        redirect.url = reader.ENDPOINT + '/' + JOB
        redirect.request = requests.Request('GET', redirect.url).prepare()
        redirect.headers['Location'] = 'https://other.invalid/'
        for error in (redirect, reply(SECRET.encode()), reply({'error': SECRET}, 403),
                      requests.Timeout(SECRET)):
            self.reject([error])
            self.send.assert_called_once()
        for job in ('../' + SECRET, JOB + '?bad=true', JOB.upper()):
            self.reject([], job=job)
        self.reject([], '--expected-version', SECRET)
        with patch.dict(os.environ, clear=True):
            self.reject([])
        self.send.assert_not_called()

    def test_never_overwrite_an_existing_file(self):
        self.output.write_text(SECRET)
        with self.assertRaises(Stopped):
            self.read([])
        self.send.assert_not_called()
        self.assertEqual(self.output.read_text(), SECRET)


@unittest.skipUnless(os.name == 'posix', 'saved plans require POSIX')
class PlannedReviewTests(ReaderCase):
    def prepare(self):
        folder = self.output.parent / SECRET
        folder.mkdir()
        self.manifest = folder / 'manifest.json'
        self.job = folder / 'job-000002.jsonl'
        self.args = ['--plan', str(self.manifest), '--job-number', '2']
        self.rows = [{'id': SECRET + str(i), 'text': SECRET + '\u2028\n😊'} for i in range(2)]
        chars = sum(len(row['text']) for row in self.rows)
        self.payload = dict(total_items=7, total_chars=1_000_000 + chars, total_jobs=2, jobs=[
            dict(file='job-000001.jsonl', start_index=0, total_items=5, total_chars=1_000_000,
                 idempotency_key=str(uuid4())),
            dict(file=self.job.name, start_index=5, total_items=2, total_chars=chars,
                 idempotency_key=str(uuid4()))])
        self.manifest.write_text(json.dumps(self.payload))
        self.job.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in self.rows),
                            encoding='utf-8')
        pages = responses([GOOD, None])
        pages[0]['total_chars'] = chars
        for item, row in zip(pages[1]['items'], self.rows):
            item['id'] = row['id']
        return pages

    def test_match_job_and_failed_row_before_publishing(self):
        pages = self.prepare()
        for changes in ({'total_chars': True}, {'total_chars': 2}, {'total_items': 1}):
            self.reject([dict(pages[0], **changes)], *self.args)
        self.reject([{k: v for k, v in pages[0].items() if k != 'total_chars'}], *self.args)
        failed = pages[1]['items'][1]
        del failed['id']
        self.reject(pages, *self.args)
        failed['id'] = self.rows[0]['id']
        self.reject(pages, *self.args)
        failed['id'] = self.rows[1]['id']
        queue = self.read(pages, *self.args)
        self.assertEqual(queue['plan'], dict(job_number=2, start_index=5))
        self.assertEqual(queue['documents'][1]['status'], 'failed')
        for job in self.payload['jobs']:
            self.assertNotIn(job['idempotency_key'], json.dumps(queue))

    def test_invalid_arguments_or_manifest_stop_before_get(self):
        self.prepare()
        for args in (self.args[:2], self.args[2:], *[self.args[:-1] + [number]
                     for number in ('0', '02', '-2', '3', SECRET)]):
            self.reject([], *args)
        first, second = self.payload['jobs']
        for target, key, value in [
            (self.payload, 'total_jobs', 1), (self.payload, 'total_items', 6),
            (self.payload, 'total_chars', 3), (first, 'start_index', False),
            (first, 'total_chars', 1_000_001), (second, 'start_index', 4),
            (first, 'file', '../job-000001.jsonl'), (second, 'file', '/job-000002.jsonl'),
            (second, 'idempotency_key', first['idempotency_key']), (second, 'total_items', True),
        ]:
            with patch.dict(target, {key: value}):
                self.manifest.write_text(json.dumps(self.payload))
                self.reject([], *self.args)
        self.send.assert_not_called()

    def test_require_unique_ids_and_valid_original_text_sizes_before_get(self):
        self.prepare()
        one, two = self.rows
        for row in [one, {'text': two['text']}, dict(two, id=' '), dict(two, id=SECRET * 30),
                    dict(two, text=two['text'] + '!'), dict(two, text='\0' + two['text'][1:]),
                    dict(two, text='\ud800' + two['text'][1:]), dict(two, extra=SECRET)]:
            self.job.write_text(json.dumps(one) + '\n' + json.dumps(row) + '\n')
            self.reject([], *self.args)
        self.job.write_text(json.dumps(one) + '\n{"id":"extra",' + json.dumps(two)[1:])
        self.reject([], *self.args)
        self.send.assert_not_called()

    def test_refuse_traversal_symlinks_pipes_and_oversize_files_before_get(self):
        self.prepare()
        link = self.output.parent / 'link'
        link.symlink_to(self.manifest.parent)
        for path in (link / 'manifest.json', self.manifest.parent / '..' / SECRET / 'manifest.json'):
            self.reject([], '--plan', str(path), '--job-number', '2')
        for path, limit in [(self.job, 8_000_000), (self.manifest, 4_000_000)]:
            original = path.rename(path.with_suffix('.saved'))
            path.symlink_to(original)
            self.reject([], *self.args)
            path.unlink()
            os.mkfifo(path)
            self.reject([], *self.args)
            path.unlink()
            with path.open('wb') as stream:
                stream.truncate(limit + 1)
            self.reject([], *self.args)
            original.replace(path)
        self.send.assert_not_called()

    @unittest.skipIf(cli is None, 'install sapling-py 4.20+ for the offline planner check')
    def test_cli_plan_disambiguates_equal_size_jobs_and_two_result_pages(self):
        root = self.output.parent
        source, directory = root / 'docs.jsonl', root / 'intake'
        with source.open('w') as stream:
            for i in range(1000):
                stream.write(json.dumps(dict(id=SECRET + str(i), text='x' * 6000)) + '\n')
        with contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(['bulk-detect', 'plan', str(source), '--output-dir', str(directory)])
        self.assertEqual(code, 0)
        self.send.assert_not_called()
        args = ['--plan', str(directory / 'manifest.json'), '--job-number', '2']
        rows = [GOOD] * 166
        rows[100] = None
        pages = responses(rows, pinned=True)
        pages[0]['total_chars'] = 996_000
        for page in pages[1:]:
            for item in page['items']:
                item['id'] = SECRET + str(item['index'] + 166)
        self.reject(pages, *args[:-1], '1')
        a, b = pages[1]['items'][0], pages[2]['items'][0]
        a['id'], b['id'] = b['id'], a['id']
        self.reject(pages, *args)
        a['id'], b['id'] = b['id'], a['id']
        queue = self.read(pages, *args, '--expected-version', PIN)
        self.assertEqual(queue['plan'], dict(job_number=2, start_index=166))
        self.assertEqual(queue['documents'][100]['status'], 'failed')
        self.assertEqual([c.args[0].method for c in self.send.call_args_list], ['GET'] * 3)


if __name__ == '__main__':
    unittest.main()

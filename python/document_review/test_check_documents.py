"""Offline tests. The HTTP adapter sees real multipart bodies but sends nothing."""

import contextlib
import io
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

import check_documents as checker


def result(**changes):
    data = {
        'text': 'SECRET_TEXT', 'score': 0.31, 'verdict': 'mixed', 'ai_fraction': 0.22,
        'language': {'code': 'en', 'name': 'SECRET_LANG'}, 'language_supported': True,
        'low_confidence': False, 'version': '20261210',
        'source': {'characters': 860, 'truncated': False, 'extra': 'SECRET_NAME'},
        'segments': [{'start': 0, 'end': 190, 'note': 'SECRET_EXCERPT'}],
        'sentence_scores': [{'sentence': 'SECRET_SENTENCE'}], 'key': 'SECRET_KEY',
    }
    return {**data, **changes}


def response(status=200, body=None):
    reply = requests.Response()
    reply.request = requests.Request('POST', checker.ENDPOINT).prepare()
    reply.url = checker.ENDPOINT
    reply.status_code = status
    if body is None:
        body = result()
    reply._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return reply


class IntakeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.csv = self.root / 'intake.csv'
        self.csv.write_text('id,file\nD0001,SECRET_A.txt\nD0002,SECRET_B.pdf\n')
        self.one = self.root / 'SECRET_A.txt'
        self.two = self.root / 'SECRET_B.pdf'
        self.one.write_text('SECRET_CONTENT')
        self.two.write_bytes(b'%PDF-1.7\nSECRET_CONTENT')
        self.queue = self.csv.with_suffix('.review.json')
        self.db = self.csv.with_suffix('.review.sqlite3')
        self.send = self.mock('requests.adapters.HTTPAdapter.send', return_value=response())
        self.mock('time.sleep')
        env = patch.dict('os.environ', SAPLING_API_KEY='SECRET_KEY', NETRC=str(self.root / 'no-netrc'))
        env.start()
        self.addCleanup(env.stop)

    def mock(self, name, **kwargs):
        mock = patch(name, **kwargs)
        self.addCleanup(mock.stop)
        return mock.start()

    def run_check(self, *flags):
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            checker.main([str(self.csv), *flags])
        self.assertNotIn('SECRET', log.getvalue())
        return log.getvalue()

    def rows(self):
        content = self.queue.read_text()
        self.assertNotIn('SECRET', content)
        self.assertNotIn(str(self.root), content)
        self.assertNotIn('digest', content)
        return json.loads(content)['documents']

    def test_preflight_and_export_cannot_send_or_create_a_ledger(self):
        with patch.dict('os.environ', clear=True):
            self.assertIn('Validated 2', self.run_check())
            for flags in (('--export',), ('--live',), ('--retry-denied',)):
                with self.assertRaises(checker.Stopped):
                    self.run_check(*flags)
        self.send.assert_not_called()
        self.assertFalse(self.db.exists())
        self.assertFalse(self.queue.exists())

    def test_symlink_outside_the_intake_directory_is_not_read(self):
        with TemporaryDirectory() as other:
            outside = Path(other) / 'SECRET.txt'
            outside.write_text('SECRET_CONTENT')
            try:
                (self.root / 'link.txt').symlink_to(outside)
            except OSError:
                self.skipTest('symlink creation unavailable')
            self.csv.write_text('id,file\nD0001,link.txt\n')
            with self.assertRaisesRegex(checker.Stopped, 'inside the CSV directory'):
                self.run_check('--live')
        self.send.assert_not_called()

    def test_reject_the_whole_intake_before_billing(self):
        (self.root / 'repeat.txt').write_bytes(self.one.read_bytes())
        (self.root / 'wrong.pdf').write_bytes(self.one.read_bytes())
        (self.root / 'blank.txt').write_text('   ')
        (self.root / 'SECRET.zip').write_bytes(b'PK')
        with (self.root / 'large.txt').open('wb') as stream:
            stream.truncate(checker.MAX_BYTES + 1)
        for row in ('D0001,SECRET_B.pdf', 'wrong,SECRET_B.pdf', 'D0002,missing.txt',
                    'D0002,repeat.txt', 'D0002,wrong.pdf', 'D0002,blank.txt', 'D0002,large.txt',
                    'D0002,../SECRET.pdf', 'D0002,SECRET.zip', 'D0002,' + str(self.two),
                    'D0002,SECRET_B.pdf,other'):
            self.csv.write_text('id,file\nD0001,SECRET_A.txt\n' + row)
            with self.subTest(row=row), self.assertRaises(checker.Stopped) as caught:
                self.run_check('--live')
            self.assertNotIn('SECRET', str(caught.exception))
        self.send.assert_not_called()
        self.assertFalse(self.db.exists())

    def test_live_uses_one_anonymous_multipart_per_file_and_saves_only_evidence(self):
        self.run_check('--live')
        self.assertEqual(self.send.call_count, 2)
        for call, kind in zip(self.send.call_args_list, ['txt', 'pdf']):
            prepared = call.args[0]
            self.assertEqual(prepared.url, 'https://api.sapling.ai/api/v1/file-aidetect')
            self.assertEqual(prepared.method, 'POST')
            self.assertEqual(prepared.headers['Authorization'], 'Bearer SECRET_KEY')
            self.assertIn(f'name="file"; filename="submission.{kind}"'.encode(), prepared.body)
            self.assertIn(b'name="jsonParams"\r\n\r\n{"zero_retention": true}', prepared.body)
            self.assertIn(b'SECRET_CONTENT', prepared.body)
            for private in [b'SECRET_KEY', b'SECRET_A', b'SECRET_B', b'D0001', b'D0002']:
                self.assertNotIn(private, prepared.body)
        self.assertNotIn(b'SECRET', self.db.read_bytes())
        rows = self.rows()
        self.assertEqual([item['id'] for item in rows], ['D0001', 'D0002'])
        self.assertEqual(rows[0]['evidence']['signal']['spans'], {'count': 1, 'offsets': [[0, 190]]})
        old_queue = self.queue.read_bytes()
        self.run_check('--live', '--retry-denied')
        self.queue.unlink()
        self.one.unlink()
        self.run_check('--export')
        self.assertEqual(self.queue.read_bytes(), old_queue)
        self.assertEqual(self.send.call_count, 2)

    def test_timeout_and_process_interruption_never_retry_unconfirmed_file(self):
        self.send.side_effect = [requests.Timeout('SECRET_ERROR'), KeyboardInterrupt()]
        with self.assertRaisesRegex(checker.Stopped, 'may have been billed'):
            self.run_check('--live')
        self.assertEqual([r['status'] for r in self.rows()], ['unknown', 'pending'])
        with self.assertRaises(KeyboardInterrupt):
            self.run_check('--live', '--retry-denied')
        self.assertEqual([r['status'] for r in self.rows()], ['unknown', 'unknown'])
        self.run_check('--live', '--retry-denied')
        self.assertEqual(self.send.call_count, 2)
        self.assertIn(b'submission.pdf', self.send.call_args.args[0].body)

    def test_another_runner_cannot_claim_an_in_flight_upload(self):
        self.csv.write_text('id,file\nD0001,SECRET_A.txt\n')

        def while_sending(*args, **kwargs):
            self.assertEqual(self.rows()[0]['status'], 'unknown')
            self.assertEqual(checker.main([str(self.csv), '--live', '--retry-denied']), 2)
            return response()

        self.send.side_effect = while_sending
        self.run_check('--live')
        self.send.assert_called_once()
        self.assertEqual(self.rows()[0]['status'], 'signal')

    def test_key_and_rate_limit_denials_pause_without_automatic_retry(self):
        self.csv.write_text('id,file\nD0001,SECRET_A.txt\n')
        self.send.side_effect = [response(401), response(403), response(429), response()]
        for attempt, status in enumerate(('auth', 'auth', 'rate_limit'), 1):
            with self.assertRaises(checker.Stopped):
                self.run_check('--live', '--retry-denied')
            self.assertEqual(self.rows()[0]['status'], status)
            self.run_check('--live')
            self.assertEqual(self.send.call_count, attempt)
        self.run_check('--live', '--retry-denied')
        self.assertEqual(self.rows()[0]['status'], 'signal')

    def test_http_failures_and_malformed_success_are_not_retried(self):
        redirect = response(307)
        redirect.headers['Location'] = 'https://other.invalid/'
        for idx, reply in enumerate((redirect, response(503), response(400, {'error': 'SECRET_ERROR'}),
                                     response(200, b'SECRET_BAD_JSON'), response(200, {}))):
            with self.subTest(status=reply.status_code):
                self.csv = self.root / f'test{idx}.csv'
                self.csv.write_text('id,file\nD0001,SECRET_A.txt\n')
                self.send.return_value = reply
                self.send.reset_mock()
                with self.assertRaisesRegex(checker.Stopped, 'may have been billed'):
                    self.run_check('--live')
                self.run_check('--live', '--retry-denied')
                self.send.assert_called_once()

    def test_billing_pause_keeps_completed_files_and_requires_opt_in_to_retry_denials(self):
        self.send.side_effect = [response(), response(402, b'SECRET_ERROR'), response()]
        with self.assertRaisesRegex(checker.Stopped, 'HTTP 402') as caught:
            self.run_check('--live')
        self.assertNotIn('SECRET', str(caught.exception))
        self.assertIn('input=file&tab=billing#billing', str(caught.exception))
        self.assertEqual([r['status'] for r in self.rows()], ['signal', 'billing'])
        self.run_check('--live')
        self.assertEqual(self.send.call_count, 2)
        self.run_check('--live', '--retry-denied')
        self.assertEqual([r['status'] for r in self.rows()], ['signal', 'signal'])
        self.assertEqual(self.send.call_count, 3)
        self.assertIn(b'submission.pdf', self.send.call_args.args[0].body)

    def test_rejected_document_keeps_its_place_and_other_uploads_continue(self):
        self.send.side_effect = [response(400, {'code': 'file_text_unreadable'}), response()]
        self.run_check('--live')
        self.run_check('--live', '--retry-denied')
        self.assertEqual([r['status'] for r in self.rows()], ['unreadable', 'signal'])
        self.assertEqual(self.send.call_count, 2)

    def test_file_change_after_preflight_and_on_resume(self):
        def switch(*args, **kwargs):
            self.two.write_bytes(b'%PDF-1.7\nchanged')
            return response()
        self.send.side_effect = switch
        with self.assertRaisesRegex(checker.Stopped, 'changed after validation'):
            self.run_check('--live')
        self.assertEqual([r['status'] for r in self.rows()], ['signal', 'pending'])
        with self.assertRaisesRegex(checker.Stopped, 'intake changed'):
            self.run_check('--live')
        self.send.assert_called_once()

    def test_missing_or_empty_ledger_cannot_restart_existing_queue(self):
        self.run_check('--live')
        self.db.unlink()
        with self.assertRaises(checker.Stopped):
            self.run_check('--live')
        self.db.touch()
        with self.assertRaises(sqlite3.Error):
            self.run_check('--live')
        self.assertEqual(self.send.call_count, 2)


class ReviewTests(unittest.TestCase):
    def test_inconclusive_rows_omit_scores_verdict_and_segments(self):
        cases = [
            ('low_confidence', {'low_confidence': True}),
            ('unsupported', {'language_supported': False}),
            ('insufficient_text', {'verdict': 'insufficient_text'}),
            ('truncated', {'source': {'truncated': True, 'characters': 200000}}),
            ('coverage_unknown', {'source': None}),
            ('coverage_unknown', {'source': {'truncated': False, 'characters': False}}),
            ('incomplete', {'language': {'code': 'SECRET_LANG'}}),
            ('incomplete', {'score': True}),
            ('incomplete', {'verdict': 'SECRET_VERDICT'}),
            ('incomplete', {'ai_fraction': float('nan')}),
        ]
        for status, changes in cases:
            with self.subTest(status=status):
                actual, evidence = checker.summarize(result(**changes))
                self.assertEqual(status, actual)
                self.assertIsNone(evidence['signal'])
                self.assertNotIn('SECRET', json.dumps(evidence))

    def test_zero_score_and_optional_metadata(self):
        status, evidence = checker.summarize(result(score=0, ai_fraction=None, version='SECRET_MODEL',
                                                    segments=[{'start': -1, 'end': 99}]))
        self.assertEqual(status, 'signal')
        self.assertEqual(evidence['signal'], {'verdict': 'mixed', 'score': 0,
                                              'ai_fraction': None, 'spans': None})
        self.assertIsNone(evidence['version'])


if __name__ == '__main__':
    unittest.main()

"""Optional offline browser checks. Install Playwright and Chromium to run."""

import json
import os
from pathlib import Path
import unittest

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

from check_documents import summarize


def queue_file():
    data = {'source': {'characters': 855, 'truncated': False}, 'version': 'ml20261222',
            'score': 0, 'verdict': 'human', 'low_confidence': False,
            'language_supported': True, 'language': {'code': 'es'}}
    status, evidence = summarize(data)
    return {
        'schema': 'review-queue-v1', 'batch': '1234567890abcdef12345678',
        'documents': [
            {'id': 'D0001', 'format': 'txt', 'status': status, 'evidence': evidence},
            {'id': 'D0002', 'format': 'pdf', 'status': 'unknown', 'evidence': None},
        ],
    }


@unittest.skipIf(sync_playwright is None, 'install Playwright for browser checks')
class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(executable_path=os.environ.get('CHROME_PATH'))
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(offline=True)
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(3000)
        self.errors = []
        self.page.on('pageerror', lambda error: self.errors.append(str(error)))
        self.page.on('request', lambda req: self.errors.append(req.url)
                     if req.url.startswith(('http:', 'https:')) else None)
        self.page.goto(Path(__file__).with_name('review.html').resolve().as_uri())

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def load(self, data, control='#queueFile'):
        self.page.set_input_files(control, {
            'name': 'LOCAL_ONLY.json', 'mimeType': 'application/json',
            'buffer': json.dumps(data).encode(),
        })

    def test_review_and_restore_across_queue_updates(self):
        p = self.page
        for width in (1280, 390):
            p.set_viewport_size({'width': width, 'height': 900})
            self.assertFalse(p.evaluate('document.documentElement.scrollWidth > innerWidth'))
            p.reload()
            self.assertIn('Synthetic', p.inner_text('#batch'))
            p.click('#next')
            self.assertIn('withheld', p.inner_text('#signal'))
            self.load(queue_file())
            p.wait_for_selector('text=Queue opened locally.')
            self.assertIn('score 0 of 1', p.inner_text('#signal'))
            p.select_option('#action', 'context')
            p.select_option('#basis', 'drafts')
            p.click('#record')
            with p.expect_download() as download:
                p.click('#export')
            file = json.loads(download.value.path().read_text())
            decision, = file['decisions']
            self.assertEqual(set(file), {'schema', 'batch', 'decisions'})
            self.assertEqual(set(decision), {'id', 'action', 'basis', 'recorded_at'})
            self.assertEqual(decision['id'], 'D0001')
            p.reload()
            updated = queue_file()
            updated['documents'][1]['status'] = 'billing'
            self.load(updated)
            p.wait_for_selector('text=Queue opened locally.')
            self.load(file, '#decisionFile')
            p.wait_for_selector('text=Restored 1 decision.')
            self.assertEqual(p.input_value('#action'), 'context')
            self.assertEqual(p.input_value('#basis'), 'drafts')
            p.select_option('#filter', 'issues')
            self.assertIn('Billing', p.inner_text('#status'))
            self.assertFalse(p.is_visible('#human'))
            p.select_option('#filter', 'done')
            p.click('#undo')
            self.assertTrue(p.is_visible('#empty'))
            with p.expect_download():
                p.click('#export')

    def test_invalid_imports_preserve_the_current_queue(self):
        p = self.page
        for field, value in [('id', '<img src=x>'), ('status', '__proto__'), ('text', 'PRIVATE')]:
            queue = queue_file()
            queue['documents'][0][field] = value
            self.load(queue)
            p.wait_for_selector('text=Choose a valid .review.json')
            self.assertIn('Synthetic', p.inner_text('#batch'))
            self.assertNotIn('PRIVATE', p.inner_text('body'))
            p.reload()
        self.load({'schema': 'review-decisions-v1', 'batch': '012345678901234567890123',
                   'decisions': []}, '#decisionFile')
        p.wait_for_selector('text=Choose a valid decisions file')
        self.assertIn('Synthetic', p.inner_text('#batch'))

    def test_bulk_text_keeps_absolute_positions_and_never_shows_file_coverage(self):
        p = self.page
        queue = queue_file()
        first = queue['documents'][0]
        first['evidence']['source'] = None
        queue['documents'] = [dict(first, id=f'D{i:04d}', format='text') for i in range(1, 1001)]
        queue['documents'][255].update(status='failed', evidence=None)
        self.load(queue)
        p.wait_for_selector('text=Queue opened locally.')
        self.assertEqual(p.inner_text('#coverage'), 'Row 1')
        self.assertNotIn('Characters scored', p.inner_text('body'))
        p.select_option('#filter', 'issues')
        self.assertEqual(p.inner_text('#identifier'), 'D0256')
        self.assertIn('index 255', p.inner_text('#format'))
        self.assertFalse(p.is_visible('#human'))
        p.set_viewport_size({'width': 390, 'height': 900})
        p.select_option('#filter', 'open')
        p.select_option('#choice', 'D1000')
        self.assertIn('index 999', p.inner_text('#format'))
        self.assertEqual(p.inner_text('#coverage'), 'Row 1000')
        queue['documents'].reverse()
        self.load(queue)
        p.wait_for_selector('text=Choose a valid .review.json')
        self.assertEqual(p.inner_text('#identifier'), 'D1000')

    def test_planned_rows_survive_failed_items_and_decision_restore(self):
        p = self.page
        queue = queue_file()
        queue['plan'] = dict(job_number=2, start_index=166)
        first, failed = queue['documents']
        first.update(format='text')
        first['evidence']['source'] = None
        failed.update(format='text', status='failed')
        queue['documents'].append(dict(first, id='D0003'))
        for width in (1280, 320):
            p.set_viewport_size({'width': width, 'height': 900})
            p.reload()
            self.load(queue)
            p.wait_for_selector('text=Queue opened locally.')
            self.assertEqual(p.inner_text('#format'), 'Job 2 · index 0 · original row 167')
            self.assertEqual(p.inner_text('#coverage'), '167')
            self.assertFalse(p.evaluate('document.documentElement.scrollWidth > innerWidth'))
            p.select_option('#filter', 'issues')
            self.assertIn('index 1 · original row 168', p.inner_text('#format'))
            self.assertFalse(p.is_visible('#human'))
            p.select_option('#filter', 'open')
            p.click('#next')
            self.assertIn('original row 169', p.inner_text('#format'))
            p.select_option('#action', 'context')
            p.select_option('#basis', 'sources')
            p.click('#record')
            with p.expect_download() as download:
                p.click('#export')
            file = json.loads(download.value.path().read_text())
            decision, = file['decisions']
            self.assertEqual(file['plan'], queue['plan'])
            self.assertEqual((decision['id'], decision['original_row']), ('D0003', 169))
            p.reload()
            self.load(queue)
            p.wait_for_selector('text=Queue opened locally.')
            self.load(file, '#decisionFile')
            p.wait_for_selector('text=Restored 1 decision.')
            p.select_option('#filter', 'done')
            self.assertIn('index 2 · original row 169', p.inner_text('#format'))
            self.assertEqual(p.input_value('#basis'), 'sources')

        for invalid in [dict(file, plan=dict(job_number=3, start_index=166)),
                        dict(file, plan=dict(job_number=2, start_index=165)),
                        dict(file, decisions=[dict(decision, original_row=168)]),
                        {k: v for k, v in file.items() if k != 'plan'}]:
            p.reload()
            self.load(queue)
            p.wait_for_selector('text=Queue opened locally.')
            self.load(invalid, '#decisionFile')
            p.wait_for_selector('text=Choose a valid decisions file')
            self.assertTrue(p.is_disabled('#export'))
        for invalid in [dict(queue_file(), plan=queue['plan']),
                        dict(queue, plan=dict(job_number=1, start_index=166)),
                        dict(queue, plan=dict(queue['plan'], private='PRIVATE'))]:
            p.reload()
            self.load(invalid)
            p.wait_for_selector('text=Choose a valid .review.json')
            self.assertIn('Synthetic', p.inner_text('#batch'))
            self.assertNotIn('PRIVATE', p.inner_text('body'))


if __name__ == '__main__':
    unittest.main()

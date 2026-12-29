import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from compare_detector_thresholds import compare


SCRIPT = Path(__file__).with_name('compare_detector_thresholds.py')
EXAMPLE = SCRIPT.with_name('detector_eval_example.json')


class ThresholdTests(unittest.TestCase):
    def setUp(self):
        self.report = json.loads(EXAMPLE.read_text(encoding='utf-8'))
        self.row = self.report['results'][0]

    def test_same_rows_inclusive_boundaries_and_direction(self):
        result = compare(self.report, 0.5, 0.8)
        self.assertEqual(result['coverage'], {
            'total': 9, 'labeled': 8, 'unlabeled': 1, 'eligible_labeled': 4,
            'share_of_labeled': 0.5, 'eligible_human': 2, 'eligible_ai': 2,
            'excluded_labeled': {'insufficient_text': 1, 'unsupported_language': 1,
                                 'low_confidence': 1, 'unknown': 1},
        })
        self.assertEqual(result['thresholds'], [
            {'threshold': 0.5, 'false_positives': 1, 'false_positive_rate': 0.5,
             'misses': 0, 'miss_rate': 0},
            {'threshold': 0.8, 'false_positives': 0, 'false_positive_rate': 0,
             'misses': 1, 'miss_rate': 0.5},
        ])
        self.assertEqual(result['eligible_mixed_for_review'], [1])
        self.assertEqual(result['changed_flags'], {'added': [], 'removed': [1, 2]})
        reverse = compare(self.report, 0.81, 0.5)
        self.assertEqual(reverse['changed_flags'], {'added': [1, 2, 4], 'removed': []})

    def test_missing_denominators_and_unknown_rows(self):
        one = {'count': 1, 'results': [self.row]}
        self.assertIsNone(compare(one, 0, 1)['thresholds'][0]['miss_rate'])
        self.row['review_status'] = 'unknown'
        result = compare(one, 0, 1)
        self.assertEqual(result['coverage']['share_of_labeled'], 0)
        self.assertIsNone(result['thresholds'][0]['false_positive_rate'])
        self.assertEqual(result['changed_flags']['removed'], [])
        self.row['label'] = None
        self.assertIsNone(compare(one, 0, 1)['coverage']['share_of_labeled'])

    def run_script(self, content, first='0.5', second='0.8'):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'PRIVATE.json'
            path.write_text(content, encoding='utf-8')
            proc = subprocess.run([sys.executable, '-BS', str(SCRIPT), str(path), first, second],
                                  capture_output=True, text=True)
        self.assertNotIn('PRIVATE', proc.stdout + proc.stderr)
        self.assertNotIn('Traceback', proc.stderr)
        return proc

    def test_ignores_original_flags_and_private_fields(self):
        expected = compare(self.report, 0.5, 0.8)
        self.report.update(dataset='PRIVATE', threshold=0, metrics={'extra': 'PRIVATE'})
        for row in self.report['results']:
            row.update(text='PRIVATE', predicted_ai=True)
        proc = self.run_script(json.dumps(self.report))
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout), expected)

    def test_rejects_bad_input_without_partial_output(self):
        bad_rows = [
            {'label': 1}, {'index': True}, {'index': -1}, {'score': False}, {'score': 1.2},
            {'score': float('nan')}, {'review_status': 'PRIVATE'}, {'low_confidence': True},
            {'language_supported': False}, {'verdict': 'insufficient_text'},
        ]
        cases = [json.dumps({'count': 1, 'results': [dict(self.row, **bad)]})
                 for bad in bad_rows]
        cases += ['{"PRIVATE":', '{"dry_run":true}', '{"results":[],"count":0}',
                  json.dumps(dict(self.report, count=8)),
                  json.dumps({'count': 2, 'results': [self.row, self.row]}),
                  '{"count":9,' + json.dumps(self.report)[1:]]
        for content in cases:
            with self.subTest(content=content):
                result = self.run_script(content)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
        for arg in ('-0.1', '1.1', 'nan', 'inf', 'PRIVATE'):
            self.assertNotEqual(self.run_script(json.dumps(self.report), arg).returncode, 0)


if __name__ == '__main__':
    unittest.main()

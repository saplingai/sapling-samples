"""Compare two score cutoffs on one saved sapling eval-detect --json report."""

import json
import sys


def probability(value):
    return type(value) in (int, float) and 0 <= value <= 1


def ratio(count, total):
    return round(count / total, 4) if total else None


def unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('Duplicate JSON field.')
    return fields


def checked_status(row):
    status, verdict = row['review_status'], row['verdict']
    if verdict not in ('ai', 'human', 'mixed', 'insufficient_text', None):
        raise ValueError('Invalid verdict.')
    for field in ('language_supported', 'low_confidence'):
        if field in row and type(row[field]) is not bool:
            raise ValueError('Invalid review metadata.')

    if verdict == 'insufficient_text':
        expected = 'insufficient_text'
    elif row.get('language_supported') is False:
        expected = 'unsupported_language'
    elif row.get('low_confidence') is True:
        expected = 'low_confidence'
    elif (status == 'eligible' and verdict and row.get('language_supported') is True
          and row.get('low_confidence') is False):
        expected = 'eligible'
    else:
        # The CLI omits language codes. Never promote an unknown row.
        expected = 'unknown'
    if status != expected:
        raise ValueError('Inconsistent review status.')
    return status


def compare(report, first, second):
    rows = report['results']
    if (report.get('dry_run') or not isinstance(rows, list) or not rows
            or type(report['count']) is not int or report['count'] != len(rows)):
        raise ValueError('Expected a complete scored report.')
    if not probability(first) or not probability(second):
        raise ValueError('Thresholds must be between 0 and 1.')

    eligible = []
    excluded = dict(insufficient_text=0, unsupported_language=0, low_confidence=0, unknown=0)
    unlabeled = 0
    previous = -1
    for row in rows:
        index, label, status = row['index'], row['label'], checked_status(row)
        # Blank JSONL lines can leave gaps in the original zero-based indexes.
        if (type(index) is not int or index <= previous or not probability(row['score'])
                or (label is not None and type(label) is not bool)):
            raise ValueError('Invalid index, label or score.')
        previous = index
        if label is None:
            unlabeled += 1
        elif status == 'eligible':
            eligible.append(row)
        else:
            excluded[status] += 1

    labeled = len(rows) - unlabeled
    ai = sum(row['label'] for row in eligible)
    human = len(eligible) - ai

    def metrics(threshold):
        # Recompute the flag. predicted_ai belongs to the report's original cutoff.
        flagged = {row['index'] for row in eligible if row['score'] >= threshold}
        hits = sum(row['label'] for row in eligible if row['index'] in flagged)
        false_positives, misses = len(flagged) - hits, ai - hits
        return flagged, {
            'threshold': threshold,
            'false_positives': false_positives,
            'false_positive_rate': ratio(false_positives, human),
            'misses': misses, 'miss_rate': ratio(misses, ai),
        }

    before, a = metrics(first)
    after, b = metrics(second)
    return {
        'use': 'Illustrative only. Mixed results require human review. Never automate decisions.',
        'coverage': {
            'total': len(rows), 'unlabeled': unlabeled, 'labeled': labeled,
            'eligible_labeled': len(eligible), 'share_of_labeled': ratio(len(eligible), labeled),
            'eligible_human': human, 'eligible_ai': ai, 'excluded_labeled': excluded,
        },
        'thresholds': [a, b],
        'changed_flags': {'added': sorted(after - before), 'removed': sorted(before - after)},
        'eligible_mixed_for_review': [r['index'] for r in eligible if r['verdict'] == 'mixed'],
    }


if __name__ == '__main__':
    if len(sys.argv) != 4:
        raise SystemExit('Usage: python3 compare_detector_thresholds.py REPORT.json FIRST SECOND')
    try:
        with open(sys.argv[1], encoding='utf-8-sig') as source:
            data = json.load(source, object_pairs_hook=unique_fields)
        result = compare(data, float(sys.argv[2]), float(sys.argv[3]))
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        # Do not copy paths, raw JSON or exception messages into CI logs.
        raise SystemExit('Use a scored eval-detect report and two thresholds in [0, 1].') from None
    print(json.dumps(result, indent=2))

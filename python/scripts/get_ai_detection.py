"""Preview human review offline. Only --live sends text for a paid check."""

import json
import os
import sys

SAMPLE = '''Phone chargers are essential accessories that have become an integral part of modern life. These devices are designed to replenish the battery life of our smartphones and other electronic gadgets, enabling us to stay connected and productive throughout the day. With advancements in technology, phone chargers have evolved significantly, offering various types such as wired, wireless, fast-charging, and portable chargers.

The convenience and versatility of phone chargers have revolutionized the way we use our devices, ensuring we can always stay powered up and connected in our fast-paced, digital world.'''


def in_range(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def review(result):
    """Only include a detector signal when the response supports using it."""
    summary = {'action': 'human_review'}
    if result.get('verdict') == 'insufficient_text':
        return dict(summary, reason='insufficient_text')
    if result.get('language_supported') is False:
        return dict(summary, reason='unsupported_language')
    language = result.get('language')
    code = language.get('code') if isinstance(language, dict) else None
    if result.get('language_supported') is not True or not isinstance(code, str) or not code.strip():
        return dict(summary, reason='language_unknown')
    if result.get('low_confidence') is True:
        return dict(summary, reason='low_confidence')

    score, fraction = result.get('score'), result.get('ai_fraction')
    if (result.get('low_confidence') is not False
            or result.get('verdict') not in ('human', 'mixed', 'ai')
            or not in_range(score) or (fraction is not None and not in_range(fraction))):
        return dict(summary, reason='incomplete_result')
    # Never print response text, tokens or sentences. A missing fraction stays null.
    return dict(summary, verdict=result['verdict'], score=score, ai_fraction=fraction)


def main(args):
    if not args:
        example = {'score': 0.62, 'ai_fraction': 0.34, 'verdict': 'mixed',
                   'language': {'code': 'en'}, 'language_supported': True,
                   'low_confidence': False}
        return {'mode': 'synthetic', 'examples': [
            review(example), review(dict(example, verdict='insufficient_text'))]}

    catalog = args == ['--models']
    from_file = len(args) == 3 and args[:2] == ['--live', '--input']
    if not catalog and args != ['--live'] and not from_file:
        raise SystemExit('Usage: python3 get_ai_detection.py [--models | --live [--input PATH]]')
    key = '' if catalog else os.environ.get('SAPLING_API_KEY', '').strip()
    if not catalog and key in ('', '<YOUR_API_KEY>'):
        raise SystemExit('Set SAPLING_API_KEY for a paid check. Run without flags to try offline.')

    install = 'Install the latest client with python3 -m pip install --upgrade sapling-py'
    try:
        from sapling import SaplingClient, SaplingError
        from requests import RequestException
    except ImportError:
        raise SystemExit(install) from None
    if not hasattr(SaplingClient, 'aidetect_models'):
        raise SystemExit(install)

    client = SaplingClient(api_key=key)
    try:
        if catalog:
            data = client.aidetect_models()  # Public GET, no key or text.
            models = data.get('models') if isinstance(data, dict) else None
            if not isinstance(models, list) or not all(
                    isinstance(m, dict) and isinstance(m.get('version'), str) for m in models):
                raise SystemExit('Unexpected model catalog response.')
            return {'default': data.get('default'), 'pinnable': [
                m['version'] for m in models if m.get('pinnable') is True]}
        text = SAMPLE
        if from_file:
            with open(args[2], encoding='utf-8-sig', newline='') as source:
                text = source.read(200_001)
        if not text.strip() or len(text) > 200_000:
            raise SystemExit('Provide nonempty text up to 200,000 characters.')

        # One document, one request. Repeating a zero-retention check can cost more.
        result = client.aidetect(text, sent_scores=False, min_words=50, zero_retention=True)
        if not isinstance(result, dict):
            raise SystemExit('Unexpected API response. No result to display.')
        return {'mode': 'live', 'input_characters': len(text), **review(result)}
    except SaplingError as error:
        # Some error bodies include request details. Show only safe guidance.
        if error.status_code == 402:
            billing = 'https://sapling.ai/api_settings?tool=detector&input=text&tab=billing#billing'
            if getattr(error, 'code', None) == 'payment_required':
                raise SystemExit('HTTP 402. The free API trial excludes AI detection. '
                                 f'Subscribe or buy credits at {billing}')
            raise SystemExit('HTTP 402. Check your plan, credits and monthly billing limit at '
                             + billing)
        if error.status_code == 401:
            raise SystemExit('HTTP 401. Check SAPLING_API_KEY at https://sapling.ai/api_settings')
        raise SystemExit(f'HTTP {error.status_code}. See https://sapling.ai/docs/rate_limits/')
    except RequestException:
        raise SystemExit('Request failed. Check connectivity before retrying.')
    except (OSError, UnicodeError):
        raise SystemExit('Could not read the input as a UTF-8 text file.')


if __name__ == '__main__':
    print(json.dumps(main(sys.argv[1:]), indent=2))

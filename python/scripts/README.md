# Sapling Python 3 Examples

These use Sapling's [PyPI package](https://pypi.org/project/sapling-py/).

Documentation for the client is available at [Read the Docs](https://sapling.readthedocs.io/) and documentation for the HTTP API is available on [Sapling.ai](https://sapling.ai/docs).

## AI detection

In `python/scripts`, preview two synthetic results with Python 3.8+.
This needs no packages, key or network connection.

```sh
python3 get_ai_detection.py
```

To check the public model catalog, install the client in a virtual environment.
The free lookup lists default and pinnable versions without sending a key or text.

```sh
python3 -m pip install "sapling-py>=4.17.0"
python3 get_ai_detection.py --models
```

**Live AI detection requires paid API access, including testing.**
The free API trial excludes it. [Review pricing](https://sapling.ai/docs/api/pricing/),
[subscribe](https://sapling.ai/api-checkout) or
[buy credits](https://sapling.ai/api_settings?tool=detector&input=text&tab=billing#billing).
Set `SAPLING_API_KEY` in your server environment using your
[private key](https://sapling.ai/api_settings).
In Bash, read it without storing it in your command history.

```bash
read -rsp "Private API key (hidden) " SAPLING_API_KEY && export SAPLING_API_KEY
```

Choose one command. Each sends one document with `zero_retention=True`.
Repeating the check can incur another charge, including when the detector abstains.

```sh
python3 get_ai_detection.py --live                         # built-in 609-character example
python3 get_ai_detection.py --live --input /path/to/document.txt
```

Use a nonempty UTF-8 text file of up to 200,000 characters. `input_characters`
is the local length. HTTP 402 means you should check your plan, credit balance
or monthly billing limit before retrying.

The example sends `min_words=50`. It withholds scores on insufficient text,
low confidence, missing or unsupported language, or incomplete results. A
missing `ai_fraction` stays `null`. The script omits the submitted text from its output.
Review the result with the original evidence. A detector cannot prove authorship.
See the [AI Detector API reference](https://sapling.ai/docs/api/detector/).

For PDFs, Word files or a folder of submissions, use the
[document review sample](../document_review/). It includes a local review page
and a CSV uploader that remembers completed and interrupted requests.

## Compare two thresholds offline

From `python/scripts`, try the [synthetic report](detector_eval_example.json).
The [comparison script](compare_detector_thresholds.py) uses only Python 3.8+
and needs no API key or network connection.

```sh
python3 compare_detector_thresholds.py detector_eval_example.json 0.5 0.8
```

Four of eight labeled rows qualify. One more row is unlabeled. Both cutoffs
use the same two human and two AI examples. Scores at or above a cutoff count
as positive in this illustrative benchmark.

| Cutoff | False positives among human rows | Misses among AI rows |
|---|---|---|
| 0.5 | 1 of 2 | 0 of 2 |
| 0.8 | 0 of 2 | 1 of 2 |

The higher cutoff removes flags at indexes 1 and 2. `changed_flags` uses the
report's zero-based indexes, which can skip blank JSONL lines. Index 1 is
`mixed`. It contributes to the benchmark but still needs human review.
Never use a cutoff to decide authorship or take automatic action.

To compare your own scores, replace the example filename with the saved
output of `sapling eval-detect dataset.jsonl --json` from `sapling-py` 4.18.0.
Generating that report requires paid access. A dry run has no scores.
Keep the report private because it can include the dataset path, labels and
scores. The synthetic example keeps only the fields the comparison reads.

Like the CLI's `eligible_metrics`, this compares only labeled rows with
`review_status: "eligible"`. It recomputes both flags from each score.
`excluded_labeled` counts insufficient text, unsupported languages, low
confidence and unknown metadata separately.
Rates are `null` when their denominator is zero. Pick cutoffs on validation
data and check them on held-out examples before drawing conclusions.

Run `python3 test_compare_detector_thresholds.py` for the offline tests.

## Other Python examples

Install the `sapling-py` package from PyPI with
[pip](https://pip.pypa.io/en/stable/installation/):

```sh
python -m pip install sapling-py
```

Or add it to a [uv](https://docs.astral.sh/uv/) project:

```sh
uv add sapling-py
```

Set your API key in the `SAPLING_API_KEY` environment variable and run either example.

```
python3 get_edits.py           # Grammar and spelling edits
python3 analyze_text.py        # Rephrase, tone, sentiment and language detection
```

`analyze_text.py` requires `sapling-py` version 4.1.0 or later.

The result of `get_edits.py` should be an array of edits of this form:
```
{
  edits: [
    {
      "id": "aa5ee291-a073-5146-8ebc-c9c899d01278",
      "sentence": "Lets get started!",
      "sentence_start": 0,
      "start": 0
      "end": 4,
      "replacement": "Let's",
      "error_type": "R:OTHER",
      "general_error_type": "Other"
    }
  ]
}
```

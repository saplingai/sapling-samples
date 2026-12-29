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
[buy credits](https://sapling.ai/api_settings#billing), and set `SAPLING_API_KEY`
in your server environment using your [private key](https://sapling.ai/api_settings).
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

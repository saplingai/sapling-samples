# Sapling JavaScript Example

## AI detection

In `javascript/script`, preview two synthetic results with Node.js 20+.
This needs no packages, key or network connection.

```sh
node get_ai_detection.mjs
```

To check the public model catalog, install the client first.
The free lookup lists default and pinnable versions without sending a key or text.

```sh
npm ci
node get_ai_detection.mjs --models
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

Choose one command. Each sends one document with `zero_retention: true`.
Repeating the check can incur another charge, including when the detector abstains.

```sh
node get_ai_detection.mjs --live                         # built-in 609-character example
node get_ai_detection.mjs --live --input /path/to/document.txt
```

Use a nonempty UTF-8 text file of up to 200,000 characters. `input_characters`
is the local length. HTTP 402 means you should check your plan, credit balance
or monthly billing limit before retrying.

The example sends `min_words: 50`. It withholds scores on insufficient text,
low confidence, missing or unsupported language, or incomplete results. A
missing `ai_fraction` stays `null`. The script omits the submitted text from its output.
Review the result with the original evidence. A detector cannot prove authorship.
See the [AI Detector API reference](https://sapling.ai/docs/api/detector/).

## Grammar and spelling

- Register for an account at https://sapling.ai and sign in.
- Generate a development API key in your dashboard.
- In `get_edits.mjs`, use `const apiKey = process.env.SAPLING_API_KEY;` to read the key.
- Install the JavaScript client with `npm ci`.
- Run `node get_edits.mjs`.

The result should be an array of edits of this form:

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


## CommonJS

The Sapling JavaScript SDK is a ES6 (ECMAScript 6) module, standard for web JavaScript and supported by Node.js since v13.


ES modules use `import` to including libraries and cannot use `require`.
CommonJS modules use `require` to include libraries and cannot use `import`.


If you want to use Sapling in a CommonJS module or file, you can use a dynamic import. An example of this is provided in `commonjs_get_edits.cjs`.

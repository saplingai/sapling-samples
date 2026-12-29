// Preview human review offline. Only --live sends text for a paid check.
import { readFileSync, statSync } from 'node:fs';

const sample = `Phone chargers are essential accessories that have become an integral part of modern life. These devices are designed to replenish the battery life of our smartphones and other electronic gadgets, enabling us to stay connected and productive throughout the day. With advancements in technology, phone chargers have evolved significantly, offering various types such as wired, wireless, fast-charging, and portable chargers.

The convenience and versatility of phone chargers have revolutionized the way we use our devices, ensuring we can always stay powered up and connected in our fast-paced, digital world.`;

function review(result) {
  const summary = { action: 'human_review' };
  if (result.verdict === 'insufficient_text') {
    return { ...summary, reason: 'insufficient_text' };
  }
  if (result.language_supported === false) {
    return { ...summary, reason: 'unsupported_language' };
  }
  const code = result.language?.code;
  if (result.language_supported !== true || typeof code !== 'string' || !code.trim()) {
    return { ...summary, reason: 'language_unknown' };
  }
  if (result.low_confidence === true) {
    return { ...summary, reason: 'low_confidence' };
  }

  const { verdict, score, ai_fraction = null } = result;
  const inRange = value => Number.isFinite(value) && value >= 0 && value <= 1;
  if (result.low_confidence !== false || !['human', 'mixed', 'ai'].includes(verdict)
      || !inRange(score) || (ai_fraction !== null && !inRange(ai_fraction))) {
    return { ...summary, reason: 'incomplete_result' };
  }
  // Never print response text, tokens or sentences. A missing fraction stays null.
  return { ...summary, verdict, score, ai_fraction };
}

async function main(args) {
  if (!args.length) {
    const example = {
      score: 0.62, ai_fraction: 0.34, verdict: 'mixed',
      language: { code: 'en' }, language_supported: true, low_confidence: false,
    };
    return { mode: 'synthetic', examples: [
      review(example), review({ ...example, verdict: 'insufficient_text' }),
    ] };
  }

  const catalog = args.length === 1 && args[0] === '--models';
  const fromFile = args.length === 3 && args[0] === '--live' && args[1] === '--input';
  const builtIn = args.length === 1 && args[0] === '--live';
  if (!catalog && !fromFile && !builtIn) {
    return fail('Usage: node get_ai_detection.mjs [--models | --live [--input PATH]]');
  }
  const key = catalog ? '' : process.env.SAPLING_API_KEY?.trim();
  if (!catalog && (!key || key === '<YOUR_API_KEY>')) {
    return fail('Set SAPLING_API_KEY for a paid check. Run without flags to try offline.');
  }

  const { Client } = await import('@saplingai/sapling-js/client');
  const client = new Client(key);
  if (typeof client.aidetectModels !== 'function') {
    return fail('Run npm ci in javascript/script to update the client.');
  }
  if (catalog) {
    const { data } = await client.aidetectModels(); // Public GET, no key or text.
    if (!Array.isArray(data?.models) || data.models.some(m => typeof m?.version !== 'string')) {
      return fail('Unexpected model catalog response.');
    }
    const pinnable = data.models.filter(m => m.pinnable === true).map(m => m.version);
    return { default: data.default, pinnable };
  }

  let text = sample;
  if (fromFile) {
    try {
      const file = statSync(args[2]);
      if (!file.isFile() || file.size > 4 * 200_000 + 3) {
        return fail('Provide a UTF-8 text file up to 200,000 characters.');
      }
      text = new TextDecoder('utf-8', { fatal: true }).decode(readFileSync(args[2]));
    } catch {
      return fail('Could not read the input as a UTF-8 text file.');
    }
  }
  const characters = [...text].length;
  if (!text.trim() || characters > 200_000) {
    return fail('Provide nonempty text up to 200,000 characters.');
  }

  // One document, one request. Repeating a zero-retention check can cost more.
  const { data } = await client.aidetect(text, {
    sent_scores: false, min_words: 50, zero_retention: true,
  });
  if (!data || typeof data !== 'object' || Array.isArray(data)) {
    return fail('Unexpected API response. No result to display.');
  }
  return { mode: 'live', input_characters: characters, ...review(data) };
}

function fail(message) {
  console.error(message);
  process.exitCode = 1;
}

try {
  const output = await main(process.argv.slice(2));
  if (output) console.log(JSON.stringify(output, null, 2));
} catch (error) {
  // An Axios error may include the request body and key. Show only safe guidance.
  const status = error.response?.status;
  // Also accept clients that leave the API code in the response body.
  const code = error.response?.data?.code ?? error.code;
  const billing = 'https://sapling.ai/api_settings?tool=detector&input=text&tab=billing#billing';
  if (status === 402 && code === 'payment_required') {
    fail('HTTP 402. The free API trial excludes AI detection. '
      + `Subscribe or buy credits at ${billing}`);
  } else if (status === 402) {
    fail(`HTTP 402. Check your plan, credits and monthly billing limit at ${billing}`);
  } else if (status === 401) {
    fail('HTTP 401. Check SAPLING_API_KEY at https://sapling.ai/api_settings');
  } else if (status) {
    fail(`HTTP ${status}. See https://sapling.ai/docs/rate_limits/`);
  } else if (error.code === 'ERR_MODULE_NOT_FOUND') {
    fail('Run npm ci in javascript/script to install the client.');
  } else {
    fail('Request failed. Check connectivity before retrying.');
  }
}

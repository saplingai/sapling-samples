# Review selected writing in VS Code

Use this local extension to check a passage in a document or a comment. The
extension makes requests only when you choose a live command. A check sends
the selected text to Sapling, including any code or secrets you select.

## Try it without a key

With the VS Code desktop CLI available, run this from this folder.

```sh
code --extensionDevelopmentPath="$PWD"
```

In the new window, open the Command Palette and run **Sapling: Try Offline
Review**. Hover over “likes” for an explanation or open the Problems panel.
Put the cursor on the word and choose **Quick Fix** → **Use “like”**.
The diagnostic clears when you edit. The example uses a fixed local response.

## Check your own text

Run **Sapling: Set API Key** in a trusted window. Use your own
[development key](https://sapling.ai/api_settings) and review
[API pricing](https://sapling.ai/docs/api/pricing/) before using live commands.
The extension uses VS Code [SecretStorage](https://code.visualstudio.com/api/references/vscode-api#SecretStorage).
Run **Sapling: Forget API Key** to remove the stored key.

Select text, right-click, then choose one of these commands.

- **Check Selected Text** checks one passage up to 10,000 UTF-16 units.
  Each diagnostic uses the API explanation when available, with local guidance
  for common categories. A banned phrase has no automatic fix. An empty
  replacement means deletion. Check again after editing or a partial response.
- **Find Synonyms** shows synonyms first and labels related terms separately.
  Choose one to replace the selection, or press Escape to leave it alone.
- **Add Selection to Dictionary** saves a case-sensitive term after confirmation.
  Choose personal for the key owner's account. Team entries affect every member
  and require a team UUID and administrator access. Use the dashboard to review
  or remove entries. Ignoring a correction never changes a dictionary.

The last two commands accept a single line up to 100 UTF-16 units.
These limits keep the sample small. The extension does not watch or upload files.

## Test

Run `npm test` with Node 20 or newer. No installation is required. To exercise
the offline diagnostic, Quick Fix and invalidation in a separate VS Code host,
run the following from this folder with a temporary profile.

```sh
code --disable-extensions --user-data-dir="$(mktemp -d)" \
  --extensionDevelopmentPath="$PWD" --extensionTestsPath="$PWD/smoke.js"
```

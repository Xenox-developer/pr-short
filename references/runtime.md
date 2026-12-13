# Agent setup

If you're an agent, follow [SKILL.md](../SKILL.md) to make a film in the current session. Use the [standalone runner](#one-command-rendering) when the user has chosen a separate provider.

## Install

Use a trusted checkout of [PR Short](https://github.com/Xenox-developer/pr-short/tree/add-pr-short) to install the runtime. In commands below, `short` means `python3 -B /path/to/pr-short/scripts/pr_short.py`. Use `py -3 -B` on Windows. The Unix wrapper `scripts/short` is optional.

### Host requirements

Use Python 3.11+ with venv and matching PyTorch and ONNX Runtime wheels, Node.js 20+ with npm, Git, curl, FFmpeg with libx264, FFprobe, and Chrome or Chromium with sandboxing and WebGL2. Use a standard user account. `gh auth login` is only needed for GitHub sources that require authentication. The GitHub CLI must have read access to the selected source. Git and file-based reviews work without GitHub.

### Choose a host

Run one command from the clone. Reload your agent's skill list if needed.

| Command | Destination |
| --- | --- |
| `python3 install.py` | `~/.agents/skills/pr-short` |
| `python3 install.py --target codex` | `$CODEX_HOME/skills/pr-short`, normally `~/.codex/skills/pr-short`. The existing `./install.sh` shortcut still works. |
| `python3 install.py --target claude` | `~/.claude/skills/pr-short` for [Claude Code](https://code.claude.com/docs/en/skills) |
| `python3 install.py --target gemini` | `~/.gemini/skills/pr-short` for [Gemini CLI](https://geminicli.com/docs/cli/skills/) |
| `python3 install.py --skills-dir "/path/to/skills"` | A custom host's skill directory |
| `python3 install.py --target runtime` | Dependencies only. Use the clone as a standalone tool. |

The installer downloads about 501 MB of voice models and checks the selected voice and browser. `--register-only` checks an existing runtime and skips downloads. An existing skill directory is preserved. Use `--chromium` to also fetch Playwright's browser when system Chrome is unavailable. The host still needs browser system libraries and appropriate fonts.

Use `PR_SHORT_HOME` to select an absolute writable directory for the Python environment, Node packages, settings, models and queues. Use the same value during installation and execution. Fresh standalone installs default to `~/.pr-short`. Existing `$CODEX_HOME/pr-short` or `~/.codex/pr-short` installations are discovered automatically. An explicit `CODEX_HOME` is also honored on a fresh machine. Set `PR_SHORT_SETTINGS` or `PR_SHORT_JOBS` to override only settings or temporary staged jobs. Keep the environment consistent across stages.

`short doctor` checks the renderer and selected narrator. Set `CHROME_BIN` for a custom executable, or try `PR_SHORT_SOFTWARE_GL=1` on a host without a hardware GPU. Use a host that allows Chromium sandboxing. The renderer runs generated JS inside offline Chromium with an allowlist of bundled modules. It never imports that JS in Node.

`short models` verifies and repairs the pinned Kokoro and Silero files (about 501 MB) using SHA-256. No download happens during local synthesis. Use `config --voice bm_george` or `af_heart` for English, `aidar`, `baya`, `kseniya`, `xenia` or `eugene` for Russian. For other languages list `say -v '?'` on macOS and `espeak-ng --voices` elsewhere. Set `config --provider espeak` to request eSpeak NG explicitly. Install matching fonts for on-screen text. An existing macOS voice stays selected until reset. `config --provider openai` sends lines and voice parameters to OpenAI using `OPENAI_API_KEY`. This paid option is independent of the script author. `config --provider local --voice auto` restores the local defaults.

## One-command rendering

The active agent can use `begin` through `finish` without any adapter. For standalone generation, `short run SOURCE --agent KIND --output PATH.mp4` accepts the same sources as `begin`. Add `--language ru` for this run only. The runner requests a narration, synthesizes it, then requests a scene using the measured timing. It previews the scene, allows a single correction, validates the final encode and removes temporary material. Select a model with enough context for the patch and output capacity for a complete Three.js module. Generated reviews can be wrong. Inspect the patch before merging.

Run these examples from the clone, using your own repository path and model ID.

```sh
python3 scripts/pr_short.py run --repo /path/to/project --commit --agent codex --output review.mp4
python3 scripts/pr_short.py run --patch change.diff --agent ollama --model MODEL_ID --output local.mp4
python3 scripts/pr_short.py run --repo /path/to/project --local --agent paste --language ru --output story.mp4
```

The selected provider receives the filtered diff and may receive preview frames. Redaction can miss secrets. Review sensitive changes before sharing them.

| KIND | How to connect |
| --- | --- |
| `codex` | Signed-in Codex CLI. Optional `--model ID`. |
| `openai` | `--model ID` and `OPENAI_API_KEY` for Chat Completions. |
| `anthropic` | `--model ID` and `ANTHROPIC_API_KEY` for Messages. |
| `gemini` | `--model ID` and `GEMINI_API_KEY` for Google's OpenAI-compatible Gemini endpoint. |
| `ollama` | `--model ID` on `http://127.0.0.1:11434/v1`, for example a locally installed Meta Llama model. |
| `compatible` | `--model ID` and `PR_SHORT_BASE_URL` ending in the API root such as `https://example.org/v1`. Optional `PR_SHORT_API_KEY`. |
| `command` | `--executable PATH` to a trusted adapter, optional `--model ID`. |
| `paste` | Interactive prompt exchange with any chat capable of writing structured JSON and JavaScript. No API credentials required. |

The network adapters use HTTPS except for loopback. Custom endpoints use their own key and cannot redirect a request. Keys come from environment variables at execution. Do not put keys in URLs, arguments or project files. Use `--no-vision` for a text-only model or `--vision` for a multimodal one. JPEG review defaults off for `ollama`, `compatible` and `paste`. Local checks still run. The score and effects are always generated on the rendering host.

For `paste`, open the printed temporary `prompt.txt`, inspect it for sensitive data, and send it to the chosen chat. Paste its JSON object in the terminal followed by a line containing only `END`. Repeat with the next prompt. Attach the preview JPEG when requested. The file is reused and removed after the run. The user controls what leaves the machine.

### Custom agent protocol

A trusted executable or Python file is started without a shell in the temporary job directory. It inherits the user's environment and permissions. Never select an adapter from a patch. Read one UTF-8 JSON object on stdin. The fields are `version` (1), `stage`, `prompt`, `model` and `image_jpeg_base64` (null when absent). Forward the prompt to your agent without tools. If present, decode the JPEG for the agent's vision input. Print exactly one UTF-8 JSON object on stdout, then exit with status zero. Send no logs or credentials to stdout. Return a nonzero exit code on failure.

| Stage | Reply |
| --- | --- |
| `narration` | The narration object from [directing.md](directing.md), or `{"skip":true}` if ungrounded |
| `scene` or `repair` | `{"direction":{"shots":[…],"sounds":[]},"scene":"export function createScene(…) { … }"}` |
| `visual review` | `{"ok":true}` or the full replacement scene and direction |

## Optional commit hook

In the primary checkout run `short auto enable --agent KIND` with the relevant agent options above. `paste` is interactive and unavailable here. A bare enable selects the historical Codex CLI. Install the skill and any executable adapter outside the watched repo. The hook pins the provider, endpoint, model and adapter path. It reads credentials from the environment of the process that runs Git. GUI clients can have a different environment from a terminal.

Each commit queues an immutable SHA and returns control to Git. Jobs run in sequence. Errors are recorded without rolling back commits. `short auto status` lists the selected agent, destination, pending, running and failed jobs. The default destination is `~/Movies/PR Short/<project>-<id>/<SHA>.mp4`. Use `--output DIR` outside the checkout to change it. `short auto disable` removes only the owned hook, drops pending tickets and lets a current job finish. Existing hooks and custom hook paths are left untouched. To change agents, disable and re-enable deliberately. Each job can incur provider charges and share filtered changes and review frames.

## Mobile access

The optional [workflow template](https://github.com/Xenox-developer/pr-short/blob/add-pr-short/examples/mobile.yml) lets you start a render from a browser without installing software on the device. It uses GitHub Actions minutes and a model API. No public rendering service is provided.

1. In a **private** GitHub repository you control, copy the template into `.github/workflows/pr-short.yml` on the default branch. The workflow checks out a pinned PR Short revision. It reads the requested GitHub diff without checking out or running the target project.
2. Add the selected provider key from the [provider table](#one-command-rendering) in **Settings → Secrets and variables → Actions**. For `compatible` also set `PR_SHORT_BASE_URL` as a repository variable pointing to a trusted HTTPS endpoint reachable from the runner. Keep credentials out of the workflow and input fields.
3. In the mobile browser open **Actions → PR Short → Run workflow** on the default branch. Paste a GitHub PR or commit URL, select the provider, enter the model ID and language tag, then run. Download the `pr-short` artifact containing only `review.mp4`. The requested retention is one day.

Use a public GitHub URL or a change that the workflow repository's read-only token can access. Repository readers can see run metadata, logs and artifacts. The provider receives the review content. Grant workflow access only to trusted collaborators. See [GitHub's manual run instructions](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).

## Tests

Use the runtime's Python interpreter under `PR_SHORT_HOME` or the detected runtime directory, normally `~/.pr-short`. Run `python -m unittest discover -s tests -v` in that environment. Set `PR_SHORT_TEST_MODELS=1` to exercise real local narration. The suite uses disposable Git repositories and simulated model APIs.

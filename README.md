# PR Short

Turn a commit, pull request or working diff into **one narrated 3D cartoon for code review**. A double click sends two parcels down a belt. The clerk catches one, reaches again and waits. The narrator explains which check now prevents a duplicate order, and what the reviewer should test next.

Your agent writes the story and a Three.js scene. PR Short records narration, measures the timing, renders the animation and checks the result. The MP4 includes captions, a local score, sound effects and a file or symbol from the patch.

| Picture | Sound | Typical length |
| --- | --- | --- |
| 1080 × 1920 · 30 fps · H.264 | Stereo AAC · 48 kHz | 30–45 seconds |

## Choose your setup

| What you use | How to start |
| --- | --- |
| Codex, Claude Code, Gemini CLI or another [Agent Skills](https://agentskills.io/specification) host | [Install](#install) once. Ask your current agent to use PR Short. No extra model key is needed. |
| An agent with terminal and file tools, without skill discovery | Install the runtime and have the agent follow [SKILL.md](SKILL.md). |
| OpenAI, Anthropic, Google, local Meta Llama or another service | [Choose a provider](#standalone-generation) for `run` or `auto enable`. |
| A chat that only sends text | Use `--agent paste` on a rendering host. Exchange prompts and JSON with the chat manually. |
| A phone, tablet or locked-down computer | Use the [browser workflow](#phone-or-tablet) in a private repository. GitHub hosts the renderer. |

## Install

Use a macOS, Linux or Windows computer with Python 3.11+ (3.12 recommended), venv, Node.js 20+ and npm, Git, curl, FFmpeg with libx264, FFprobe, and Chrome or Chromium with WebGL2 and sandboxing. The architecture must support the Python packages in [requirements.txt](requirements.txt). For GitHub URLs and PRs also install `gh` and authenticate it. Other sources work offline after setup when the authoring agent is local.

```sh
git clone --branch add-pr-short https://github.com/Xenox-developer/pr-short.git
cd pr-short
python3 install.py
python3 scripts/pr_short.py doctor
```

On Windows use `py -3` in place of `python3`. Choose **one** installation command. Restart or reload your agent's skill list if necessary.

| Command | Destination |
| --- | --- |
| `python3 install.py` | `~/.agents/skills/pr-short` |
| `python3 install.py --target codex` | `$CODEX_HOME/skills/pr-short`, normally `~/.codex/skills/pr-short`. The existing `./install.sh` shortcut still works. |
| `python3 install.py --target claude` | `~/.claude/skills/pr-short` for [Claude Code](https://code.claude.com/docs/en/skills) |
| `python3 install.py --target gemini` | `~/.gemini/skills/pr-short` for [Gemini CLI](https://geminicli.com/docs/cli/skills/) |
| `python3 install.py --skills-dir "/path/to/skills"` | A custom host's skill directory |
| `python3 install.py --target runtime` | Dependencies only. Use the clone as a standalone tool. |

The installer sets up isolated Python and Node dependencies, verifies about 501 MB of speech weights by SHA-256, checks WebGL and the selected voice, then registers the skill. It leaves existing skill folders untouched. To register another host against the same runtime, add `--register-only`. Use `--chromium` to download a browser if needed. Try `PR_SHORT_SOFTWARE_GL=1` on machines without a GPU. See [runtime setup and troubleshooting](references/runtime.md) for shared settings, paths and prerequisites.

## Ask your agent

Try “Use pr-short to explain my latest commit in Russian. Show what happens on a second click.” The agent should read the patch and direct the scene itself. Use `$pr-short` in Codex, or the skill invocation supported by your host.

| Request | Change source |
| --- | --- |
| `pr-short --commit` | Latest commit, pinned to its SHA |
| `pr-short --commit HEAD~2` | One revision, tag or SHA by any author |
| `pr-short https://github.com/owner/repo/commit/abc1234` | Accessible GitHub commit, also accepted as `owner/repo@abc1234` |
| `pr-short https://github.com/owner/repo/pull/42` | Published pull request |
| `pr-short 42` or `pr-short` | PR number or current branch's PR |
| `pr-short --local` | Staged, unstaged and new non-ignored files |
| `pr-short --branch` | Net changes from the merge base including working edits. Optional `--base origin/develop` |
| `pr-short --patch change.diff` | A saved Git diff, including one exported from GitLab, Bitbucket or a local repo |

Commit reviews compare with the first parent, or the empty tree for an initial commit. Add `--review` to request the same evidence for other inputs. Each review aims to explain the old and new behavior with an example and a test or question. Check the actual diff and run relevant tests before deciding whether to merge.

## Standalone generation

Run these examples from the clone. Point `--repo` at the project to review. Replace `MODEL_ID` with a model your provider supports. Choose one that can produce a complete Three.js module and follow a JSON contract.

```sh
python3 scripts/pr_short.py run --repo /path/to/project --commit --agent codex --output review.mp4
python3 scripts/pr_short.py run --patch change.diff --agent ollama --model MODEL_ID --output local.mp4
python3 scripts/pr_short.py run --repo /path/to/project --local --agent paste --language ru --output story.mp4
```

| `--agent` | Configuration |
| --- | --- |
| `codex` | Signed-in Codex CLI |
| `openai` | `--model MODEL_ID` and `OPENAI_API_KEY` for [Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create) |
| `anthropic` | `--model MODEL_ID` and `ANTHROPIC_API_KEY` for [Claude Messages](https://platform.claude.com/docs/en/api/messages/create) |
| `gemini` | `--model MODEL_ID` and `GEMINI_API_KEY` for [Gemini](https://ai.google.dev/gemini-api/docs/openai) |
| `ollama` | `--model MODEL_ID` served by local [Ollama](https://docs.ollama.com/openai), including installed Meta Llama models |
| `compatible` | `--model MODEL_ID`, `PR_SHORT_BASE_URL` such as `http://127.0.0.1:8000/v1` and optional `PR_SHORT_API_KEY` |
| `command` | `--executable /path/to/trusted-adapter.py` using the [JSON protocol](references/runtime.md#custom-agent-protocol) |
| `paste` | Open each printed prompt file, share it with a chat, paste back the JSON and enter `END` on its own line. No automated API call. |

A selected provider receives the filtered diff, timing and scene prompts. Multimodal review also sends a preview JPEG. Use `--no-vision` for text-only agents. JPEG review defaults off for Ollama, compatible endpoints and paste mode. Use `--vision` to enable it. Automatic frame, timing and media checks run in either case. The collector skips common credential files and redacts some sensitive lines. It can miss secrets and omit large files. Inspect sensitive changes before sharing. Only use trusted agents, adapters and rendering hosts.

## Phone or tablet

The optional [workflow template](examples/mobile.yml) lets you start a render from a browser without installing software on the device. It uses GitHub Actions minutes and a model API. No public rendering service is provided.

1. In a **private** GitHub repository you control, copy the template into `.github/workflows/pr-short.yml` on the default branch. The workflow checks out a pinned PR Short revision. It reads the requested GitHub diff without checking out or running the target project.
2. Add the selected provider key from the table above in **Settings → Secrets and variables → Actions**. For `compatible` also set `PR_SHORT_BASE_URL` as a repository variable pointing to a trusted HTTPS endpoint reachable from the runner. Keep credentials out of the workflow and input fields.
3. In the mobile browser open **Actions → PR Short → Run workflow** on the default branch. Paste a GitHub PR or commit URL, select the provider, enter the model ID and language tag, then run. Download the `pr-short` artifact containing only `review.mp4`. The requested retention is one day.

Use a public GitHub URL or a change that the workflow repository's read-only token can access. Repository readers can see run metadata, logs and artifacts. The provider receives the review content. Grant workflow access only to trusted collaborators. See [GitHub's manual run instructions](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-run-a-workflow).

## Optional automatic reviews

Run the following commands **from the primary checkout of the project to watch**, using the absolute path to the installed script. Choose an unattended agent from the table.

```sh
python3 /path/to/pr-short/scripts/pr_short.py auto enable --agent ollama --model MODEL_ID
python3 /path/to/pr-short/scripts/pr_short.py auto status
python3 /path/to/pr-short/scripts/pr_short.py auto disable
```

Opt-in is per repository. A bare `auto enable` keeps the Codex CLI default. Each local commit queues a pinned SHA in the background. The selected agent receives each filtered change and can incur usage costs. The hook stores no provider keys. Ensure the process running Git can read the required environment variables. The default destination is `~/Movies/PR Short/<project>-<id>/<SHA>.mp4`. Use `auto enable --output DIR` for another directory outside the checkout. Existing hooks and custom hook paths are left untouched. Disabling drops pending jobs and allows an active render to finish.

## Narration, music and effects

English is the default. `config --language ru` changes future films. The one-off `run --language ru` flag preserves the saved preference. Each film uses one language for voice, captions and in-scene text.

| Language | Default local narrator |
| --- | --- |
| English | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) via [ONNX](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0), `bm_george` |
| Russian | [Silero](https://github.com/snakers4/silero-models#text-to-speech), `v5_6_ru`, `aidar` |
| Other supported languages | Matching macOS `say` voice or eSpeak NG on PATH on Linux and Windows |

```sh
python3 scripts/pr_short.py config --language ru --voice xenia
python3 scripts/pr_short.py config --language en --voice auto
python3 scripts/pr_short.py config --music off --effects on
python3 scripts/pr_short.py config --music on --effects on
```

Music and effects start enabled. The mixer times the score to the cut and lowers the background during speech. The [directing guide](references/directing.md) covers pronunciation and cue timing. Optional `config --provider openai` sends lines and voice parameters to paid OpenAI speech using `OPENAI_API_KEY`. The agent choice never changes speech providers. Restore local speech with `config --provider local --voice auto`.

## Tests

Use the runtime's Python interpreter under `PR_SHORT_HOME` or the detected runtime directory, normally `~/.pr-short`. Run `python -m unittest discover -s tests -v` in that environment. Set `PR_SHORT_TEST_MODELS=1` to exercise real local narration. The suite uses disposable Git repositories and simulated model APIs.

The renderer adapts timing, visibility and camera checks from blenderAgent. Generated scenes run in sandboxed offline Chromium. A successful export removes its temporary project and preserves any existing video at the target path.

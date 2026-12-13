# PR Short

Review a Git commit, pull request or local changes through a narrated 3D cartoon in Codex.

A robot packs an order. Two parcels roll off the belt. The robot catches one, reaches for the second and waits. A narrator explains why a double click now places just one order.

PR Short finds a story in a code change. Codex writes an original Three.js scene, times the action to the recorded narration and checks the keyframes. You get **one vertical MP4** with captions, local narration, an original score and timed sound effects.

| Picture | Sound | Typical length |
| --- | --- | --- |
| 1080 × 1920 · 30 fps · H.264 | Stereo AAC · 48 kHz | 30–45 seconds |

## Install on macOS

Tested on Apple Silicon with Python 3.12. You need Codex, Git, curl, Python 3.11 or newer with compatible PyTorch and ONNX Runtime wheels, Node.js 20 or newer with npm, FFmpeg with libx264 and FFprobe, and Chrome with WebGL2. To read GitHub PRs, install the GitHub CLI and sign in with `gh auth login`. Local Git modes work without GitHub.

```sh
git clone --branch add-pr-short https://github.com/Xenox-developer/pr-short.git
cd pr-short
./install.sh
```

The installer creates a Python environment, installs Three.js and Playwright, downloads about 501 MB of speech models, verifies their SHA-256 checksums, checks the browser and voice, then copies the skill into `$CODEX_HOME/skills/pr-short`. The default Codex home is `~/.codex`. An existing skill is left untouched. If Chrome is installed elsewhere, set `CHROME_BIN` to its executable.

## Make a film

Enter one of these prompts **in Codex**. Try `$pr-short --commit` right after a commit, or paste a teammate’s GitHub commit link. Each review covers one revision, even if your working tree has moved on.

| Prompt | Source |
| --- | --- |
| `$pr-short --commit` | Latest commit, pinned to its SHA |
| `$pr-short --commit HEAD~2` | A specific revision, tag or SHA in the current repository |
| `$pr-short https://github.com/owner/repo/commit/abc1234` | Any accessible GitHub commit, including another author's |
| `$pr-short --commit owner/repo@abc1234` | The same GitHub commit in short form |
| `$pr-short https://github.com/owner/repo/pull/42` | GitHub pull request by URL |
| `$pr-short 42` | Pull request in the current repository |
| `$pr-short` | Pull request for the current branch |
| `$pr-short --local` | Staged, unstaged and new non-ignored files |
| `$pr-short --branch` | Net changes since the branch split from the default branch, including local edits |

For a different base, use `$pr-short --branch --base origin/develop`. You can include direction in the same prompt, such as “Make it a silent-film sight gag with a deadpan narrator.”

Codex authors the animation. The bundled scripts collect evidence, synthesize speech, render frames in Chromium and encode the MP4. The preview checks the first frame, key action and last frame of each shot. A completed export removes its temporary project, so request changes before the final export if you need to keep the same scene.

## Follow the code

Commit reviews show what changed for a concrete input, reference a file or symbol from the actual patch, and end with a test or a question for the reviewer. Ask for `$pr-short 42 --review` to apply the same treatment to a PR. The small label at the top points to the source behind a shot.

A merge is compared with its first parent and a root commit with an empty tree. PRs use the published diff. The local modes read the checkout without modifying the index. Some files and very large patches may be omitted. Inspect the diff and run relevant tests before deciding whether to merge.

## Optional automatic reviews

Automatic generation is off by default. Sign in to the Codex CLI and open the primary checkout of a project. Ask Codex for `$pr-short auto enable` or run the following in a terminal in that project.

```sh
tool="${CODEX_HOME:-$HOME/.codex}/skills/pr-short/scripts/short"
"$tool" auto enable
"$tool" auto status
"$tool" auto disable
```

These commands respectively opt in, inspect the queue and opt out. Enabling installs a repository-local Git `post-commit` hook. It leaves existing hooks and custom hook paths alone. Each local post-commit event queues an immutable SHA, then immediately returns control to Git. A background worker processes that repository’s jobs in order. Disabling removes this hook and drops pending tickets. A running job can finish.

Each review uses your Codex allowance. Filtered commit content and preview frames are sent to Codex for writing and visual review. Rendering and default speech stay local. Optional paid speech also applies to automatic jobs. Enable this only in projects whose changes can be sent to Codex. The hook does not upload movies, modify commits or post comments.

Find videos under `~/Movies/PR Short/<project>-<id>/<SHA>.mp4` or specify `auto enable --output /absolute/path` outside the repository. Use `auto status` for the precise path, pending jobs and failed SHAs. To retry one manually, use `$pr-short --commit SHA`.

## Narration, music and effects

English is the default. Changing the language updates the narrator, captions and in-scene text for both manual and automatic reviews. Local narration never requires a speech API. The installer stores models in `$CODEX_HOME/pr-short/models` outside the repository. See the upstream projects for model terms.

| Language | Default local narrator |
| --- | --- |
| English, including regional tags | [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) via [ONNX](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0), `bm_george` |
| Russian, including regional tags | [Silero](https://github.com/snakers4/silero-models#text-to-speech), `v5_6_ru`, `aidar` |
| Other languages | An installed macOS `say` voice for the selected language |

Ask Codex to change PR Short settings or run these examples from the clone. Each change persists.

```sh
scripts/short config --language ru
scripts/short config --language en --voice auto
scripts/short config --music off --effects on
scripts/short config --music on --effects on
scripts/short doctor
```

With `--provider local`, set `--voice af_heart` for another English voice or `--voice xenia` for another Russian voice. A saved macOS voice remains active until you switch languages or choose `--voice auto`. Use `--provider say` for system speech, or `--provider local --voice auto` to restore automatic selection. Run `scripts/short models` to verify or restore missing models. If local speech is unavailable, the job stops with an error.

Music and effects start enabled. The mixer fits a score to the cut, plays scene cues such as paper, clicks, projector noise and applause, and lowers the background during speech. Without explicit cues it places light accents on action beats. The [directing guide](references/directing.md) covers timing and pronunciation.

**Optional paid speech.** Set `OPENAI_API_KEY` in the environment and run `scripts/short config --provider openai` to send narration lines and voice instructions to OpenAI TTS. Switch back with `scripts/short config --provider local`. The renderer does not use a paid video API.

## Data and review

Codex reads the selected changes. The collector skips common credential files and build products, redacts some sensitive lines, and flags truncated sources. Review the intended scope before using private code. The scene runs with network access blocked. The skill neither posts to the PR nor uploads the finished movie.

Settings and runtime dependencies live under `$CODEX_HOME/pr-short`. See [the skill](SKILL.md), [scene format](references/directing.md) and [runtime notes](references/runtime.md) for details. The renderer includes camera and visibility checks adapted from blenderAgent.

## Tests

```sh
"${CODEX_HOME:-$HOME/.codex}/pr-short/python/bin/python3" -m unittest discover -s tests -v
```

The tests use disposable Git repositories and simulated API responses. Set `PR_SHORT_TEST_MODELS=1` to also synthesize both narrators using the installed models. The tests do not spend speech credits.

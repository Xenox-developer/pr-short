# PR Short

Turn a pull request or local Git changes into a narrated 3D cartoon in Codex.

A robot packs an order. Two parcels roll off the belt. The robot catches one, reaches for the second and waits. A narrator explains why a double click now places just one order.

PR Short finds a story in a code change. Codex writes an original Three.js scene, times the action to the recorded narration and checks the keyframes. You get **one vertical MP4** with captions, voice and sound effects.

| Picture | Sound | Typical length |
| --- | --- | --- |
| 1080 × 1920 · 30 fps · H.264 | Stereo AAC · 48 kHz | 30–45 seconds |

## Install on macOS

You need Codex, Git, Python 3.11 or newer, Node.js 20 or newer with npm, FFmpeg with libx264 and FFprobe, and Chrome with WebGL2. To read GitHub PRs, install the GitHub CLI and sign in with `gh auth login`. Local Git modes work without GitHub.

```sh
git clone --branch add-pr-short https://github.com/Xenox-developer/pr-short.git
cd pr-short
./install.sh
```

The installer creates a Python environment, installs Three.js and Playwright, checks the browser and voice, then copies the skill into `$CODEX_HOME/skills/pr-short`. The default Codex home is `~/.codex`. An existing skill is left untouched. If Chrome is installed elsewhere, set `CHROME_BIN` to its executable.

## Make a film

Enter one of these prompts **in Codex**. The first three use the published diff. The last two read the local checkout without changing the Git index.

| Prompt | Source |
| --- | --- |
| `$pr-short https://github.com/owner/repo/pull/42` | GitHub pull request by URL |
| `$pr-short 42` | Pull request in the current repository |
| `$pr-short` | Pull request for the current branch |
| `$pr-short --local` | Staged, unstaged and new non-ignored files |
| `$pr-short --branch` | Net changes since the branch split from the default branch, including local edits |

For a different base, use `$pr-short --branch --base origin/develop`. You can include direction in the same prompt, such as “Make it a silent-film sight gag with a deadpan narrator.”

Codex authors the animation. The bundled scripts collect evidence, synthesize speech, render frames in Chromium and encode the MP4. The preview checks the first frame, key action and last frame of each shot. A completed export removes its temporary project, so request changes before the final export if you need to keep the same scene.

## Language and voice

English is the default. Ask Codex to change the language in PR Short settings or run these commands from the clone.

```sh
scripts/short config --language ru
scripts/short config --language en --voice auto
scripts/short doctor
```

The language applies to narration, captions and text in the scene. The default voice comes from macOS `say`. Use `say -v '?'` to see available voices. If a voice is missing, the skill stops before rendering.

**Optional paid speech.** Set `OPENAI_API_KEY` in the environment and run `scripts/short config --provider openai` to send narration lines and voice instructions to OpenAI TTS. Switch back with `scripts/short config --provider local`. The renderer does not use a paid video API.

## Data and review

Codex reads the selected changes. The collector skips common credential files and build products, redacts some sensitive lines, and flags truncated sources. Review the intended scope before using private code. The scene runs with network access blocked. The skill neither posts to the PR nor uploads the finished movie.

Settings and runtime dependencies live under `$CODEX_HOME/pr-short`. See [the skill](SKILL.md), [scene format](references/directing.md) and [runtime notes](references/runtime.md) for details. The renderer includes camera and visibility checks adapted from blenderAgent.

## Tests

```sh
"${CODEX_HOME:-$HOME/.codex}/pr-short/python/bin/python3" -m unittest discover -s tests -v
```

The tests use disposable Git repositories and simulated API responses. They do not spend speech credits.

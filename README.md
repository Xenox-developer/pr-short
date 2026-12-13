# PR Short

PR Short turns a commit, pull request or local diff into a narrated 3D cartoon. File names appear on screen so you know where to start reading the code.

[![Nell gets two commits instead of two movies and tries projecting the diff for a theater full of penguins.](examples/nell.jpg)][demo]

[Watch Nell’s Double Feature][demo] · English · 0:41 · [Download MP4](https://github.com/Xenox-developer/pr-short/raw/0220ff4f147eb2279a7aa8dce98971538b2a033a/examples/pr-short-demo-en.mp4)

## Install

Check the [requirements](references/runtime.md#host-requirements) before installing.

```sh
git clone --branch add-pr-short https://github.com/Xenox-developer/pr-short.git
cd pr-short
python3 install.py
```

## Example

> Use pr-short to show me what changed in PR #42. Can a double click still place two orders?

**For agents**<br>See the [agent guide](references/runtime.md) for setup, model selection and post-commit hooks.

[demo]: https://cdn.jsdelivr.net/gh/Xenox-developer/pr-short@0220ff4f147eb2279a7aa8dce98971538b2a033a/examples/pr-short-demo-en.mp4

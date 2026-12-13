# PR Short

Turn a GitHub pull request or local Git changes into a short animated film in Codex.

A robot packs an order. Two parcels roll off the belt. The robot catches one, reaches for the second and waits. A narrator explains why a double click now places just one order.

PR Short builds stories like this from code changes. Codex writes the story and a Three.js scene. A local renderer adds narration and captions, then exports one vertical MP4.

**[Browse the first implementation and installation guide](https://github.com/Xenox-developer/pr-short/tree/add-pr-short)** · [Pull requests](https://github.com/Xenox-developer/pr-short/pulls)

```text
$pr-short https://github.com/owner/repo/pull/42
$pr-short --local
$pr-short --branch
```

The first release targets macOS. English narration uses the system voice by default.

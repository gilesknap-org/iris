# Working on Iris

Use Linux x86-64 with curl, a compiler, Linux headers and uv
(CI uses 0.14.0). From the repository root, prepare a local Python 3.12
environment and download Chromium and about 633 MiB of speech models.
Playwright's system dependency step may require sudo. If those libraries
are already installed, omit `--with-deps`.

```sh
uv sync --locked
uv run playwright install --with-deps chromium
uv run python tests/models.py
uv run ruff check
uv run ruff format --check
uv run pytest
```

The model setup checks [the installer's SHA-256 list](iris1/models.sha256)
before accepting each file in `.models/`. Rerun it after changing models.
Missing prerequisites fail the tests. No beta installation is required.

## One voice suite

[Voice scenarios](tests/test_voice.py) cover local dictation, choosing the
available book among identical buttons and teaching Browse → Summer, then
reopening the page and asking for Winter. The last step must work locally.
They also check dictation beginning with “Close” or “Hide” and repeating
a dismissal after the pane disappears. Other cases cover global speech
corrections and renaming and forgetting commands in Help.

A local explicit click verifies that a unique button is activated with
zero Haiku calls. Two addressed, model-assisted scenarios exercise
goal-directed navigation. The first expands two nested collapsed sections
to reach a hidden destination with a distractor section left closed. The
second expands a room list to reveal two articles with equally labelled buttons and
competing availability headings, the unsuitable floor first. Haiku must
expand the list, read the article headings to determine which room is
available, and click the correct button. Each scenario tracks every
button activation and asserts exactly one correct click with no unwanted
or duplicate activations. The dialogue must return to listening or the
test fails.

Iris handles simple commands locally even when addressed by name.
Unaddressed ordinary prose goes to the focused editor as dictation.
For an unresolved wake-prefixed command, the controller can delegate
to Haiku via `dialogue.run`. Haiku receives browser
observations, returns one tool call per turn and can expand collapsed
controls with set_state and return_dom to get fresh rows. A final_click
ends the dialogue immediately without requesting another observation.
The loop runs up to 12 tool calls with privacy, duplicate-activation,
confirmation and timeout protections active throughout.

Each test runs locked eSpeak NG and FFmpeg builds in memory, resamples to 16 kHz and pipes audio to the
real Beta 4 native host, Silero and Parakeet. Headless Chromium loads the
checkout extension in a temporary profile. The tests invoke the toolbar
handler, intercept page requests, disable desktop keys and use a disposable
database. Check the resulting tab title or editor value.

| Command | Haiku | Recording |
| --- | --- | --- |
| `uv run pytest` | Offline replay, including CI | Read only |
| `uv run pytest --live` | Paid HTTPS calls | Unchanged |
| `uv run pytest --record` | Paid HTTPS calls | Replace selected entries after a successful session |

For either paid mode, configure `CLAUDE_API_KEY` in your home directory's
`.env` using the [normal host setup](iris1/README.md#cloud-boundary).
Never put it in the repository. Use only synthetic pages and speech.
CI rejects both flags. Environment variables cannot opt you in.
The older test scripts remain for reference outside default discovery.

After recording, inspect `git diff -- tests/haiku.json`. Review synthetic
messages and actual tool responses for sensitive content and correct
targets. Check that only intended cases changed. Never hand-edit a model
answer. Replay again before committing. A missing or changed request fails
offline. The digest includes the full request body, including prompt and
tool schemas. No HTTP headers are recorded. Model responses can vary,
and changes to recognition or browser layout can invalidate a recording.
Replay checks the recorded path only. It cannot predict current model
quality, microphone performance, desktop key delivery or real site behaviour.

## Maintaining the template

The [Copier answers](.copier-answers.yml) record Diamond Light Source's
Python template 5.6.0. To inspect a clean render from the repository root,
choose a new output directory outside this checkout.

```sh
uv tool run copier@9.19.2 copy --defaults --data-file .copier-answers.yml \
  --vcs-ref 5.6.0 gh:DiamondLightSource/python-copier-template ../iris-template
```

For an upgrade, render both revisions separately and compare their files.
Apply relevant changes on a branch, regenerate the answers with the new
revision, run `uv lock` if dependencies changed and repeat the checks above.
Review any new template questions. Keep the app's existing scripts and
installer layout. The uv project manages dependencies in place. The
template's package scaffold, strict type-checking pipeline, licence,
container and release machinery are omitted. CI runs Ruff and the voice
suite directly on Linux. The installed beta keeps its own environment.

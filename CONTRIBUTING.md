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
Each runs locked eSpeak NG and FFmpeg builds in memory, resamples to 16 kHz and pipes audio to the
real native host from the checkout, Silero and Parakeet. Headless Chromium loads the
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
The default run includes [Jev command replay](tests/jev_commands.py) from
`tests/jev.json`. Both paid commands above run the Haiku suite only.
[Separate Jev runs](docs/jev-trial.md) require explicit opt-in. Review
changes to either recording before committing.

[Spoken safety scenarios](tests/test_safety.py) check confirmation on a
form-associated component, key delivery to a fake device, dictation when
focus moves, Stop during a pending response, and privacy across requests
and local diagnostics. The disposable browser intercepts all form traffic.
Never enable a physical keyboard or microphone in the suite.

For local debugging, add `--voice-trace` to any of the three modes above.
For example, `uv run pytest --live --voice-trace -k goal_directed` uses Haiku.
The flag alone keeps replay offline and never refreshes recordings.
Pytest prints the path to each private `voice.jsonl` in its temporary
directory, even on failure. Each event is appended immediately. Compare the
synthetic phrase, recognition, host and extension messages, model request
bodies (including history and tool definitions), replies and test outcomes.
The log omits HTTP headers, audio and screenshot data. Keep it local and use
only synthetic inputs. CI rejects tracing.

After recording, inspect `git diff -- tests/haiku.json`. Review synthetic
messages and actual tool responses for sensitive content and correct
targets. Check that only intended cases changed. Never hand-edit a model
answer. Replay again before committing. A missing or changed request fails
offline. The digest includes the full request body, including prompt and
tool schemas. No HTTP headers are recorded. Model responses can vary,
and changes to recognition or browser layout can invalidate a recording.
Replay checks the recorded path only. It cannot predict current model
quality, microphone performance, desktop key delivery or real site behaviour.

## Check the installed host

After changing host imports, test a clean installation outside the checkout.
From the repository root, use a disposable home and the verified models.
This checks packaging without starting Chromium or the listener.

```sh
(
  set -eu
  home=$(mktemp -d)
  trap 'rm -rf "$home"' EXIT
  lab="$home/.local/share/iris1-beta"
  mkdir -p "$lab"
  ln -s "$PWD/.models" "$lab/models"
  UV_PYTHON_INSTALL_DIR="$(uv python dir)" UV_CACHE_DIR="$(uv cache dir)" \
    HOME="$home" .venv/bin/python -E -s iris1/install
  cd "$lab"
  HOME="$home" venv/bin/python -E -s -c 'import controller; print(controller.BUILD)'
)
```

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

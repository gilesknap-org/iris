# Iris 1 listening lab

This Linux M1 build handles listening controls only. Recognition runs locally.
There is no model client, reply panel, editor access, key output or sending.
Unimplemented commands give a short status. The original transcript stays in
Python for routing and is discarded. Chrome receives only state and Help copy.

## Install and start

Use Python 3.11+, uv, curl, PipeWire with /usr/bin/pw-record and a Chromium
browser. From this directory run

```sh
./install
~/.local/share/iris1-lab/start
```

Set IRIS1_BROWSER to a Chrome for Testing or Chromium executable when running
the installer to override google-chrome. If using a separate sandbox helper,
set CHROME_DEVEL_SANDBOX to its absolute path at install time. The installer downloads and checks
about 633 MiB of [Parakeet](https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8)
and [Silero VAD](https://huggingface.co/csukuangfj/vad) files. It copies the
code into the lab. Close the lab and rerun the installer after edits.

The launcher selects the lab's own user-data directory. If the browser
ignores --load-extension, enable developer mode at chrome://extensions in
that window and load the unpacked extension directory printed by the installer.
Confirm the ID matches and pin Iris 1 Listening Lab. The profile-local
NativeMessagingHosts registration allows only that ID. The lab has its own
venv, settings.json (auto-send and screenshots off) and empty iris.sqlite3.
Reinstallation keeps these data files. No migration or shared registration.

**Use one listener at a time.** Disconnect RC2 before starting lab listening.
Standby still listens. The lab locks out a second lab listener. It cannot
check RC2 without interacting with that build, so switching builds is manual.

1. Open an ordinary HTTP or HTTPS fixture page and click the toolbar icon.
   Wait for ON. Browser-internal pages show toolbar status only.
2. Say “Help”, then “Stop” or click Stop. Help closes and listening continues.
3. Say “Iris off” or “Iris stop”. In standby (ZZ), ordinary speech is ignored.
   Say “Iris”, “Hey Iris”, “Iris on” or click the icon to wake. Try “Iris help”
   directly from standby. Say “Iris on” while awake and follow with “Help”.
   Exact “Iris on” leaves no question pending. Longer requests stay intact.
4. Click the icon while awake to disconnect. A lost connection shows !.
   Click again for a clean session. Close the lab before returning to RC2.

## Checks without a microphone

Run after a fresh install. The browser test also needs libespeak-ng.so.1
and ffmpeg. Use an idle lab. From this directory run

```sh
python=~/.local/share/iris1-lab/venv/bin/python
uv pip install --python "$python" pytest playwright==1.66.1
"$python" -m playwright install chromium
"$python" -m pytest -q
```

The test uses a disposable profile, intercepted fixture pages, and the toolbar
handler. Its host replaces pw-record with a synthetic PCM pipe. It exercises
real recognition, Native Messaging, Help and Stop on two layouts, recorder
loss and reconnect. Synthetic voice recognition can vary by platform. Scripted
tests check exact transcripts, aliases, ignored standby speech and stale results
independently. Live microphone quality and manual switching need an owner trial.

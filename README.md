# Iris

Control Chromium by voice on Linux. Dictate into a text box, ask Iris to
find an item on a busy page, or show it a sequence of clicks you use often.
Speech recognition runs on your computer.

**Start with disposable data.** Iris 2.0.0 Beta 2 can click real controls
and send desktop keys. An ordinary button can send or delete immediately.
Unresolved requests may send transcribed speech and page context to
Anthropic. Read [what leaves your computer](iris1/README.md#cloud-boundary)
before trying private pages.

## What’s new in Beta 2

Say “Remember that” after navigating by voice to save a command. Open
“Learned commands” to review it or change its name. Help now has two
pages. Say “Wait” during the auto-send countdown to keep a draft, or
“Recover draft” after focus moves while you speak. This release also
updates click matching, scrolling and zoom shortcuts. The
[Jev comparison](docs/jev-trial.md) remains opt-in.

## Try Iris

Use the [Linux installation guide](iris1/README.md#install-and-start) for
prerequisites and browser options. From the repository root, install the
beta into its own profile and start the practice page.

```sh
cd iris1
./install
~/.local/share/iris1-beta/venv/bin/python trial.py
```

In another terminal run `~/.local/share/iris1-beta/start`. Pin Iris 2.0.0 Beta 2
and open [Garden club practice](http://127.0.0.1:18763/). Disconnect other
listeners, click the Iris icon and keep auto-send off. Focus Notes and say
“Dictate blue sky”. Check the words in Notes. Say “Show help” to explore.
Click the icon while listening to disconnect. Standby still listens.

## Next steps

- [Take the guided tour](iris1/README.md#first-trial) and learn how to keep a site local.
- [Teach a command](iris1/README.md#teach-a-command) and [find saved commands](iris1/README.md#learned-commands).
- Review [known limitations](iris1/README.md#known-limits) and [optional screenshots](iris1/README.md#panes-and-optional-vision).
- [Develop Iris and run the voice tests](CONTRIBUTING.md).

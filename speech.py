"""Local microphone host for the Iris Chrome extension."""

import json
import re
import select
import struct
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import numpy as np
import sherpa_onnx as so

from interaction import DRAFT_ACTIONS, interaction
from routing import dispatch, local_alias

MODELS = Path.home() / ".cache/iris/models"


def emit(**event):
    data = json.dumps(event).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


def load():
    recognizer = so.OfflineRecognizer.from_transducer(
        encoder=str(MODELS / "encoder.int8.onnx"),
        decoder=str(MODELS / "decoder.int8.onnx"),
        joiner=str(MODELS / "joiner.int8.onnx"),
        tokens=str(MODELS / "tokens.txt"),
        num_threads=3,
        model_type="nemo_transducer",
    )
    config = so.VadModelConfig()
    config.silero_vad.model = str(MODELS / "silero_vad.onnx")
    config.silero_vad.threshold = 0.35
    config.silero_vad.min_speech_duration = 0.15
    config.silero_vad.min_silence_duration = 0.65
    config.silero_vad.max_speech_duration = 45
    return recognizer, so.VoiceActivityDetector(config, buffer_size_in_seconds=60)


# Keep unrelated speech local. Page vocabulary belongs to the current snapshot.
COMMAND = re.compile(
    r"(?:(?:next|previous|scroll|toggle|open|show|switch|go|take|jump|expand|"
    r"focus|set focus|turn on|turn off|add .+ (?:panel|pane) to|view|click|select|find|read|describe|summarise|summarize|which|what|what's|"
    r"where|where's|who|how|is|are|do|does|tell|can you|could you) .{1,160}|"
    r"(?:the )?(?:first|second|third|fourth|fifth)(?: one)?)"
)


SCROLL_ENDPOINT = re.compile(
    r"(?:(?:scroll(?: (?:back|right|up|down|all the way))?|go|jump) to (?:the )?(?:very )?"
    r"(top|start|beginning|bottom|end)(?: of the page)?|scroll all the way (up|down))"
)


WAKE = re.compile(r"(?:hey )?(iris|irs|virus|hirus|irish|iris's|aris)(?: (.+))?")


# Only Iris and IRS can introduce open-ended requests. Even "open" or
# "is" after a recognition alias can be the start of ordinary prose.
FIXED_COMMANDS = {
    "help", "show links", "dictate here", "clear dictation target",
    "close popup", "close pop up", "next tab", "previous tab",
    "scroll up", "scroll down", "scroll to top", "scroll to bottom",
}


BLANK_TAB = re.compile(r"(?:(?:can|could) you (?:please )?)?open (?:a )?new (?:browser )?tab(?: please)?")


def emit_speech(**event):
    alias = event.get("aliasPhrase", "")
    emit(
        **event,
        interaction=interaction(**event),
        localAlias=local_alias(alias),
        routes=dispatch(
            event["transcript"], event.get("phrase", ""), event.get("command", ""),
            addressed=event.get("addressed", False), alias=alias,
        ),
    )


def route(transcript, awake):
    words = " ".join(re.findall(r"[\w']+", transcript.lower().replace("’", "'")))
    # Parakeet sometimes joins "Iris off" into one word. Only allow this
    # recognition variant to end a session, never to wake or navigate.
    if re.fullmatch(r"[ia]ris(?:off|loff|lov)", words):
        emit(awake=False, transcript=transcript if awake else None)
        return False
    wake = WAKE.fullmatch(words)
    if not awake and not wake:
        emit(awake=False)
        return False
    if wake and wake[2] in ("off", "stop"):
        emit(awake=False, transcript=transcript if awake else None)
        return False
    if words == "iris on":
        emit(awake=True, transcript=transcript, interaction={"wakeAlias": True})
        return True
    if wake and not wake[2]:
        emit(awake=True, transcript=transcript)
        return True
    command = wake[2] if wake else words
    command = re.sub(r"^please ", "", command)
    command = re.sub(r"^opened ", "open ", command)
    command = re.sub(r"^switched to ", "switch to ", command)
    if wake and command == "showlinks":
        command = "show links"
    if wake and command in ("closed popup", "closed pop up"):
        command = "close popup"
    # Keep an explicit extension when recognition prints “atlas.md” instead
    # of “atlas dot md”. Ordinary dictation still uses the original transcript.
    if re.match(r"^(choose|select|open|click) ", command):
        literal = re.search(r"(\w+(?:\.\w+)*\.[a-z][a-z0-9]*)[.!?]?$", transcript.lower())
        if literal:
            normalized = literal[1].replace(".", " ")
            if command.endswith(" " + normalized):
                command = command.removesuffix(normalized) + literal[1]
    if endpoint := SCROLL_ENDPOINT.fullmatch(command):
        direction = endpoint[1] or endpoint[2]
        command = "scroll to top" if direction in ("top", "start", "beginning", "up") else "scroll to bottom"
    if command in ("mic check", "microphone check"):
        emit(check=True, transcript=transcript, interaction={})
    elif words.startswith("dictate "):
        emit_speech(
            unmatched=True,
            transcript=re.sub(r"^dictate[,:]?\s+", "", transcript, flags=re.IGNORECASE),
        )
    elif words in DRAFT_ACTIONS:
        emit(draft=words, transcript=transcript, interaction=interaction(transcript, draft=words))
    elif (
        wake and wake[1] not in ("iris", "irs")
        and command not in FIXED_COMMANDS and not BLANK_TAB.fullmatch(command)
    ):
        if not awake:
            emit(awake=False)
            return False
        # Chrome alone knows the shortcut and hint grammars. Keep the whole
        # phrase unless the worker recognizes a local control.
        emit_speech(unmatched=True, transcript=transcript, phrase=words, aliasPhrase=command)
    elif (
        command == "help"
        or (wake and command in FIXED_COMMANDS)
        or (wake and re.fullmatch(r"(?:give me (?:a |the )?list of|list|choose) .{1,160}", command))
        or COMMAND.fullmatch(command)
    ):
        emit_speech(
            command=command, transcript=transcript, addressed=bool(wake), phrase=command
        )
    else:
        emit_speech(
            unmatched=True, transcript=transcript, addressed=bool(wake), phrase=command
        )
    return True


def listen(recognizer, vad, blocks):
    # Keep 250 ms before the detector's start so quiet initial syllables survive.
    recent = deque(maxlen=1500)
    end = 0
    talking = False
    awake = True
    for block in blocks:
        if block is None:
            # Ignore any speech that began before the toolbar wake click.
            vad.reset()
            recent.clear()
            end = 0
            talking = False
            awake = True
            emit(awake=True)
            continue
        samples = np.frombuffer(block, dtype="<i2").astype(np.float32) / 32768
        recent.append((time.time_ns() // 1_000_000, samples))
        end += len(samples)
        vad.accept_waveform(samples)
        if vad.is_speech_detected() and not talking:
            if awake:
                # Detection needs several voiced blocks. Use the arrival time of
                # the first one, including when the microphone pipe is buffered.
                segment = getattr(vad, "current_segment", None)
                offset = (end - 1 - segment.start) // len(samples) if segment else 0
                started = recent[-1 - offset][0] if 0 <= offset < len(recent) else recent[-1][0]
                emit(speaking=True, speechStart=started)
            talking = True
        while not vad.empty():
            talking = False
            stream = recognizer.create_stream()
            segment = vad.front
            audio = np.concatenate([chunk for _, chunk in recent])
            start = len(audio) - end + segment.start
            lead = audio[max(0, start - 4000) : max(0, start)]
            # Short wake phrases need trailing silence for the final syllable.
            tail = np.zeros(4800, dtype=np.float32)
            stream.accept_waveform(16000, np.concatenate((lead, segment.samples, tail)))
            vad.pop()
            recognizer.decode_stream(stream)
            transcript = stream.result.text.strip()
            awake = route(transcript, awake)


def microphone(proc):
    try:
        from virtual_keyboard import Keyboard

        keyboard = Keyboard()
    except (ImportError, OSError):
        # Keep dictation available without evdev or permission to open uinput.
        keyboard = None
    ready = False
    while True:
        readable, _, _ = select.select([sys.stdin, proc.stdout], [], [], 10)
        if sys.stdin in readable:
            header = sys.stdin.buffer.read(4)
            if len(header) != 4:
                return  # Chrome closed the native port
            (size,) = struct.unpack("=I", header)
            if size > 128:
                return
            request = json.loads(sys.stdin.buffer.read(size))
            if request == {"wake": True}:
                yield None
            elif "key" in request:
                try:
                    status = keyboard.press(request) if keyboard else "unavailable"
                except OSError:
                    # A failed write may already have delivered keyDown.
                    status = "unknown"
                emit(keyResult={"id": request["id"], "status": status})
            continue
        if not readable:
            raise RuntimeError("No microphone audio")
        block = proc.stdout.read(1024)
        if len(block) != 1024:
            raise RuntimeError("Microphone stopped")
        if not ready:
            emit(ready=True)
            ready = True
        yield block


if __name__ == "__main__":
    recognizer, vad = load()
    with subprocess.Popen(
        [
            "/usr/bin/pw-record",
            "--rate=16000",
            "--channels=1",
            "--format=s16",
            "--raw",
            "-",
        ],
        stdout=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
    ) as proc:
        try:
            listen(recognizer, vad, microphone(proc))
        finally:
            proc.terminate()

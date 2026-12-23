"""One Chrome native port owns one listening session."""

import fcntl
import json
import struct
import subprocess
import sys
import threading
from pathlib import Path

import speech
from routing import HELP, route

ROOT = Path(__file__).resolve().parent
RECORDER = [
    "/usr/bin/pw-record",
    "--rate=16000",
    "--channels=1",
    "--format=s16",
    "--raw",
    "-",
]


def emit(state):
    data = json.dumps(
        {"state": state, "help": HELP if state == "help" else ""}
    ).encode()
    sys.stdout.buffer.write(struct.pack("=I", len(data)) + data)
    sys.stdout.buffer.flush()


class Session:
    def __init__(self):
        self.lock = threading.Lock()
        self.epoch = 0
        self.awake = True

    def control(self, action):
        with self.lock:
            self.epoch += 1
            if action == "wake":
                self.awake = True
                emit("listening")
            else:
                emit("stopped" if self.awake else "standby")

    def report(self, epoch, transcript):
        with self.lock:
            if epoch != self.epoch:
                return
            if transcript is None:
                emit("listening" if self.awake else "standby")
            elif result := route(transcript, self.awake):
                self.awake = result.state != "standby"
                emit(result.state)


def controls(session, recorder):
    # Own the buffer here so a blocked daemon read cannot hold stdin's
    # shared lock during interpreter shutdown if the recorder exits first.
    try:
        with open(0, "rb", closefd=False) as pipe:
            while len(header := pipe.read(4)) == 4:
                (size,) = struct.unpack("=I", header)
                if size > 128:
                    break
                action = json.loads(pipe.read(size))
                if action in ("stop", "wake"):
                    session.control(action)
    finally:
        recorder.terminate()


def main(recorder=RECORDER):
    with (ROOT / "listener.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        session = Session()
        with subprocess.Popen(
            recorder, stdout=subprocess.PIPE, stdin=subprocess.DEVNULL
        ) as proc:
            threading.Thread(target=controls, args=(session, proc), daemon=True).start()
            try:
                speech.listen(
                    proc.stdout, ROOT / "models", lambda: session.epoch, session.report
                )
            finally:
                proc.terminate()


if __name__ == "__main__":
    main()

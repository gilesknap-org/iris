"""Local Parakeet and Silero recognition of 16 kHz mono PCM."""

import threading
import time
from collections import deque
from queue import Queue


def blocks(source, generation):
    # Timestamp incoming PCM independently of decoding the preceding sentence.
    incoming = Queue()

    def read():
        try:
            while len(block := source.read(1024)) == 1024:
                incoming.put((block, time.time_ns() // 1000000, generation()))
        finally:
            incoming.put(None)

    threading.Thread(target=read, daemon=True).start()
    yield from iter(incoming.get, None)


def listen(source, models, generation, report, onset, sustained=None):
    import numpy as np
    import sherpa_onnx as so

    recognizer = so.OfflineRecognizer.from_transducer(
        encoder=str(models / "encoder.int8.onnx"),
        decoder=str(models / "decoder.int8.onnx"),
        joiner=str(models / "joiner.int8.onnx"),
        tokens=str(models / "tokens.txt"),
        num_threads=3,
        model_type="nemo_transducer",
    )
    config = so.VadModelConfig()
    config.silero_vad.model = str(models / "silero_vad.onnx")
    config.silero_vad.threshold = 0.35
    config.silero_vad.min_speech_duration = 0.15
    config.silero_vad.min_silence_duration = 0.65
    config.silero_vad.max_speech_duration = 45
    vad = so.VoiceActivityDetector(config, buffer_size_in_seconds=60)
    recent = deque(maxlen=1500)
    epoch = generation()
    end = 0
    ready = False
    talking = False
    for block, received, captured in blocks(source, generation):
        if captured != generation():
            continue
        if epoch != generation():
            epoch = generation()
            vad.reset()
            talking = False
            recent.clear()
            end = 0
        if not ready:
            report(epoch, None)
            ready = True
        samples = np.frombuffer(block, dtype="<i2").astype(np.float32) / 32768
        recent.append(samples)
        end += len(samples)
        vad.accept_waveform(samples)
        if vad.is_speech_detected() and not talking:
            talking = True
            first_sample = vad.current_segment.start
            started = received - (end - first_sample) // 16
            onset(epoch, started)
            warned = False
        # VAD includes up to 650 ms of trailing silence. Give short commands
        # time to finish without waiting for a transcript of longer speech.
        if talking and not warned and end - first_sample >= 40000 and vad.empty():
            warned = True
            if sustained:
                sustained(epoch, started)
        while not vad.empty():
            talking = False
            # Keep the beginning and final syllable of short wake phrases.
            segment = vad.front
            audio = np.concatenate(recent)
            start = max(0, len(audio) - end + segment.start)
            lead = audio[max(0, start - 4000) : start]
            stream = recognizer.create_stream()
            stream.accept_waveform(
                16000,
                np.concatenate(
                    (lead, segment.samples, np.zeros(4800, dtype=np.float32))
                ),
            )
            vad.pop()
            recognizer.decode_stream(stream)
            if text := stream.result.text.strip():
                report(epoch, text)

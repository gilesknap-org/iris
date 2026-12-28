import ctypes as c
import subprocess
import espeakng_loader
import imageio_ffmpeg


def synthesize(phrase, voice="en-us"):
    lib = c.CDLL(espeakng_loader.get_library_path())
    rate = lib.espeak_Initialize(
        2, 0, espeakng_loader.get_data_path().encode(), 0
    )  # synchronous, no speaker
    samples = bytearray()

    @c.CFUNCTYPE(c.c_int, c.c_void_p, c.c_int, c.c_void_p)
    def collect(data, count, events):
        if data:
            samples.extend(c.string_at(data, count * 2))
        return 0

    lib.espeak_SetSynthCallback(collect)
    lib.espeak_SetVoiceByName(voice.encode())
    lib.espeak_SetParameter(1, 145, 0)
    data = phrase.encode()
    lib.espeak_Synth(data, len(data) + 1, 0, 1, 0, 0, None, None)
    lib.espeak_Terminate()
    pcm = subprocess.check_output(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-f",
            "s16le",
            "-ar",
            str(rate),
            "-i",
            "-",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-",
        ],
        input=samples,
    )
    audio = bytes(8000) + pcm + bytes(40000)
    return audio + bytes(-len(audio) % 1024)


if __name__ == "__main__":
    import sys

    sys.stdout.buffer.write(synthesize(*sys.argv[1:]))

"""Cut the first minutes of an AMI meeting recording into a small Ogg Opus
sample for the audio reader.

Usage: ami_audio_excerpt.py MIX_HEADSET.wav OUT.ogg MINUTES

MIX_HEADSET.wav is the meeting's mixed headset recording from the AMI
corpus mirror, for example
https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/ES2002d/audio/ES2002d.Mix-Headset.wav
Needs PyAV (`pip install av`; faster-whisper installs it too).
"""
import sys

import av


def main(src, out, minutes):
    limit = float(minutes) * 60
    with av.open(src) as inp, av.open(out, "w", format="ogg") as outp:
        stream = outp.add_stream("libopus", rate=16000)
        stream.layout = "mono"
        stream.bit_rate = 24000
        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        for frame in inp.decode(audio=0):
            if frame.time is not None and frame.time >= limit:
                break
            for rf in resampler.resample(frame):
                for packet in stream.encode(rf):
                    outp.mux(packet)
        for packet in stream.encode(None):
            outp.mux(packet)


if __name__ == "__main__":
    main(*sys.argv[1:4])

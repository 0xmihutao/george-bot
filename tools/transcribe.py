#!/usr/bin/env python3
"""Transcribe a Telegram voice note locally with faster-whisper (no audio leaves the machine).

Run with the dedicated venv:
    ~/.venvs/whisper/bin/python tools/transcribe.py <audio file> [--model base.en]
"""
import argparse
import subprocess

import numpy as np

from faster_whisper import WhisperModel


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("--model", default="base.en")
    a = ap.parse_args()
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    # Decode with ffmpeg (avoids PyAV version issues): 16 kHz mono float32.
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "quiet", "-i", a.audio, "-f", "f32le",
                          "-ac", "1", "-ar", "16000", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.float32)
    segments, _ = model.transcribe(audio, beam_size=5, vad_filter=False)
    print(" ".join(s.text.strip() for s in segments).strip())


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Build the bundled Recon/KICAS voice clips from the documented source lines.

Requires Piper CLI plus soundfile/libsndfile in an isolated build environment.
Voice model files are supplied separately and are never copied into this repo.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import soundfile
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parents[1]
PHRASES = ROOT / "resources/plugins/base/recon_kicas_audio_phrases.json"
OUTPUT = ROOT / "resources/plugins/base/SoundFiles"
PREFIX = "dr_recon_kicas_"
SAMPLE_RATE = 24000


def load_phrases() -> dict[str, str]:
    """Read and validate stable phrase keys and spoken lines."""
    phrases: Any = json.loads(PHRASES.read_text(encoding="utf-8"))
    if not isinstance(phrases, dict) or not phrases:
        raise ValueError("phrase file must contain a non-empty JSON object")
    for key, text in phrases.items():
        if not isinstance(key, str) or not key.isidentifier():
            raise ValueError(f"invalid phrase key: {key!r}")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"empty phrase text for {key!r}")
    return phrases


def generate(model: Path, config: Path, output: Path, overwrite: bool) -> None:
    """Generate mono 24 kHz OGG/Vorbis clips via Piper and libsndfile."""
    phrases = load_phrases()
    output.mkdir(parents=True, exist_ok=True)
    for key, text in phrases.items():
        target = output / f"{PREFIX}{key}.ogg"
        if target.exists() and not overwrite:
            raise FileExistsError(f"refusing to overwrite {target}; pass --overwrite")
        with tempfile.TemporaryDirectory(prefix="recon-kicas-audio-") as temp_dir:
            wav = Path(temp_dir) / "speech.wav"
            subprocess.run(
                [
                    "piper",
                    "--model",
                    str(model),
                    "--config",
                    str(config),
                    "--output_file",
                    str(wav),
                ],
                input=text.encode("utf-8"),
                check=True,
            )
            audio, sample_rate = soundfile.read(wav, dtype="float32", always_2d=True)
            if audio.shape[1] != 1 or len(audio) == 0:
                raise ValueError(
                    f"unexpected Piper WAV properties for {key}: "
                    f"{sample_rate} Hz, {audio.shape[1]} channels, {len(audio)} frames"
                )
            if sample_rate != SAMPLE_RATE:
                from math import gcd

                divisor = gcd(sample_rate, SAMPLE_RATE)
                audio = resample_poly(
                    audio, SAMPLE_RATE // divisor, sample_rate // divisor, axis=0
                )
            soundfile.write(target, audio, SAMPLE_RATE, format="OGG", subtype="VORBIS")
            decoded, decoded_rate = soundfile.read(
                target, dtype="float32", always_2d=True
            )
            if (
                decoded_rate != SAMPLE_RATE
                or decoded.shape[1] != 1
                or len(decoded) == 0
            ):
                raise ValueError(f"OGG round-trip check failed for {target}")
            print(f"{target}: {len(decoded) / decoded_rate:.2f}s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", type=Path, required=True, help="Piper ONNX model path"
    )
    parser.add_argument(
        "--config", type=Path, required=True, help="matching Piper JSON config"
    )
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    generate(args.model, args.config, args.output, args.overwrite)


if __name__ == "__main__":
    main()

# Warden radio fragment source and reproduction

`recon_kicas_audio_phrases.json` is the authoritative offline source for the
`aircraft`, `warden`, and `common` banks. The generator emits one mono 24 kHz
Vorbis OGG per stable fragment key as `dr_warden_<role>_<key>.ogg`; Piper,
libsndfile, and SciPy are build-only dependencies and the voice model is never
packaged. `recon_kicas_audio_durations.json` records the decoded duration of
every generated clip and is consumed by `recon_kicas_audio.lua`.

The reproducible build used:

- `piper-tts==1.9.2`, PyPI arm64 wheel
  `piper_tts-1.9.2-cp39-abi3-macosx_11_0_arm64.whl`, SHA-256
  `447eb299213b9629ca89f453934ae73f7044693332ac7e3a353a4207974d5b55`.
- Hugging Face repository `rhasspy/piper-voices`, revision
  `f91ed70ea42ea6cd64ed84e69e1d005dade0b9d7`.
- Aircraft voice: [en_US/bryce/medium](https://huggingface.co/rhasspy/piper-voices/tree/f91ed70ea42ea6cd64ed84e69e1d005dade0b9d7/en/en_US/bryce/medium).
  Its model card says the dataset license is public domain. The model/config
  SHA-256 values are retained in the build record.
- Warden voice: [en_US/ljspeech/medium](https://huggingface.co/rhasspy/piper-voices/tree/f91ed70ea42ea6cd64ed84e69e1d005dade0b9d7/en/en_US/ljspeech/medium).
  Its model card says the LJ Speech dataset license is public domain. The
  model/config SHA-256 values are retained in the build record.

Generate into the repository's `SoundFiles` directory with build-only models:

```text
python scripts/generate_recon_kicas_audio.py \
  --aircraft-model MODEL-BRYCE.onnx --aircraft-config MODEL-BRYCE.onnx.json \
  --warden-model MODEL-LJSPEECH.onnx --warden-config MODEL-LJSPEECH.onnx.json \
  --output resources/plugins/base/SoundFiles \
  --manifest resources/plugins/base/recon_kicas_audio_durations.json --overwrite
```

The aircraft model supplies common fragments, callsigns, units, and locations;
the Warden model supplies Warden fixed fragments. The runtime resolves all
fragments before enqueueing either line, attaches the complete subtitle and
measured total duration only to the first fragment, and uses one shared AM
`RADIOQUEUE` with the generated relay unit as sender.

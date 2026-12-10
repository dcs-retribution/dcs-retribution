# Recon/KICAS radio dialogue source and reproduction

The bundled `dr_recon_kicas_*.ogg` clips are generated from the plain-text lines
in `recon_kicas_audio_phrases.json`. They are not assembled from existing radio
fragments. Regenerate them with `scripts/generate_recon_kicas_audio.py`, Piper,
`rhasspy/piper-voices` `en_US-ljspeech-medium`, and the matching voice JSON
configuration. Do not commit the voice model, its configuration, or build tools.
The script uses Piper's CLI, SciPy polyphase resampling, and libsndfile to encode mono 24 kHz Vorbis OGGs.

The selected Piper voice model card identifies the voice as public domain:
<https://huggingface.co/rhasspy/piper-voices/raw/main/en/en_US/ljspeech/medium/MODEL_CARD>
The underlying LJ Speech corpus is also identified by its publisher as public
domain in the United States:
<https://keithito.com/LJ-Speech-Dataset/>.

These sources ground the selected voice and corpus, not a global legal opinion
about every jurisdiction, generated output, or downstream use. Recheck the
current model card and corpus terms before redistributing in other contexts.

Each clip filename has a `dr_recon_kicas_` prefix to avoid collisions when
mission resources are flattened into `l10n/DEFAULT/`. The mission audio owner
must add these OGGs as mission resources using the existing plugin resource
packager. The Lua module `recon_kicas_audio.lua` queues each requested clip once
on the configured common AM frequency and never schedules repeated phrase
broadcasts. Matching player-visible message text remains in the calling feature.

The shared frequency is configured at runtime by `recon_kicas_audio.configure`
and must also be printed in briefing and kneeboard content by their owners.
Choose one mission-wide AM frequency in the existing radio-frequency owner;
this module deliberately does not introduce a second frequency setting.

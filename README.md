# YTSS Full-Cast Table-Read Studio v2

Local-first full-cast audiobook script adapter, interjection-stripping editorial workbench, RTX 5080 neural voice-cloning director, and Multi-Track Studio Timeline DAW built for ***The Year of Three Ships Sailing* (YTSS) — Book One: *The Absolved***.

## Quickstart on `spinwh33l-pc` (Windows + RTX 5080)

1. Double-click **`start-windows.bat`** (or run from PowerShell):
   ```powershell
   cd <path-to-tyss-table-read>
   .\start-windows.bat
   ```
2. `start-windows.bat` automatically launches the **RTX 5080 CUDA 13.0 GPU backend** (`backend\.venv-gpu`, port `8420`) and the **React + Vite Studio v2 UI** (port `5173`), opening `http://localhost:5173`.
3. Vault/Media separation (`CLAUDE.md` Rule 10c):
   - `VAULT_PATH`: `C:\neuroprint\obsidian-tyss` (strictly Markdown notes — zero audio binaries ever stored here).
   - `MEDIA_PATH`: `C:\neuroprint\tyss-media` (stores 24 kHz `.wav` takes, BG3/VoiceDesign reference anchors, Stage 1.5 ledgers, DAW timelines, and exported stem/master bundles).

## Studio v2 Architecture

- **RTX 5080 Hybrid Local Voice Cloning & VoiceDesign (`$0.00` Cloud Spend):**
  - **`Qwen/Qwen3-TTS-12Hz-1.7B-Base` (`qwen_clone`):** Zero-shot ICL & speaker-embedding cloning across 300+ indexed & Whisper-transcribed BG3 and ElevenLabs vocal samples (`ClipBank`), automatically matching clip mood (`conversational`, `fierce`, `pained`, `intimate`, `hushed`) to each turn's `[Style]` cue.
  - **`Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign` (`qwen_voicedesign`):** Two-Stage Persona-to-Anchor synthesis for original & unsampled characters (`Skye`, `Eleah Lovari`, `Dream Guardian`, `Viconia`, `Ren`, `Arabella`, childhood variants), minting reusable 24 kHz Anchor WAVs in `MEDIA_PATH/voices/` so actor timbre stays 100% consistent across chapters.
  - **`Kokoro-ONNX 24 kHz` (`local_kokoro`):** Fast CPU scratch ear-edit mode, plus optional manual Cloud TTS (`Gemini`, `OpenAI`, `ElevenLabs`).
- **Stage 1.5 — Interjection-Stripping & Editorial Workbench:**
  - Inspects every mid-dialogue narrative bridge (`[Interjecting]`), bare dialogue attribution (`"Skye said"`), speech-manner verb fold, and Canon Lock alignment in a persistent JSON ledger (`MEDIA_PATH/ledgers/<slug>.json`).
  - One-click toggles per item: `Keep on NARRATOR`, `Strip & Merge` (joins split character halves), `Strip (Keep Split)`, or `Fold into [Style]`.
- **Stage 2 — Script & Voice Director:**
  - Turn-by-turn script editing (`+Above`, `+Below`, `Split`, `Merge Next`, `Delete`), per-turn Reference Clip mood override selector, non-destructive gap/interruption overlap slider (`-350ms` to `+2200ms`), `Spin 3 Alts` take carousel, and side-by-side Legacy ElevenLabs `EL-fullCast` reference player.
- **Stage 3 — Multi-Track Studio Timeline DAW:**
  - Interactive zoomable horizontal arrangement & mixing GUI (`MEDIA_PATH/timelines/<slug>.json`) with Web Audio API real-time multi-track playback.
  - Drag-and-drop snippet repositioning (`Free / Slip` and `Ripple Shift` modes), magnetic snap, clip trim/fade/gain inspector, per-track Volume dB, Stereo Pan, Mute/Solo, wet `FX_INTERNAL` (close chamber) & `FX_TELEPATHY` (psionic shimmer) DSP buses, and a Chapter `EL-SFX` & `EL-musicalScore` shelf.
- **Master Mix + BandLab + Audacity Bounce:**
  - Exports finished stereo `_MASTER_MIX.wav`/`.mp3` (with wet FX, SFX, and dialogue-ducked musical score), `_DRY_COMPOSITE.wav`/`.mp3`, `00:00.000`-aligned BandLab stems (`<= 16` tracks), and Audacity `.lof` + `.labels.txt`, automatically appending an entry to `07_References/Media Registry.md`.

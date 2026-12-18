from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

from app.affect.routing import RoutingPolicyStore
from app.config import load_effective_settings
from app.director.director_engine import (
    generate_director_script_from_prose,
    synthesize_and_assemble_director_script,
)

DEFAULT_BENCHMARK_SLUG = "07-the-strangers-phase2-benchmark"


def prepare_measured_literary_narrator_anchor(media: Path) -> tuple[Path, str]:
    """Load or slice the studio-dry literary narration reference anchor from MEDIA_PATH/voices/."""
    dry_wav = media / "voices" / "narrator_literary_dry_24k.wav"
    dry_txt = dry_wav.with_suffix(".txt")
    if dry_wav.exists():
        tx = dry_txt.read_text(encoding="utf-8").strip() if dry_txt.exists() else ""
        return dry_wav, tx

    out_wav = media / "voices" / "narrator_literary_measured_24k.wav"
    out_txt = out_wav.with_suffix(".txt")
    if out_wav.exists():
        tx = out_txt.read_text(encoding="utf-8").strip() if out_txt.exists() else ""
        return out_wav, tx
    raise FileNotFoundError(
        "Narrator literary reference WAV not found in MEDIA_PATH/voices/. Mint or place narrator_literary_dry_24k.wav first."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 2 4-Scope LLM Director's Script Benchmark.")
    parser.add_argument(
        "--prose-file",
        type=Path,
        default=Path(os.environ.get("PHASE2_BENCHMARK_PROSE_PATH", "")),
        help="Path to the private manuscript slice (.md) to annotate and synthesize.",
    )
    parser.add_argument("--slug", type=str, default=DEFAULT_BENCHMARK_SLUG)
    parser.add_argument("--llm-model", type=str, default="gemini-3.8-flash")
    args = parser.parse_args()

    if not args.prose_file or not args.prose_file.is_file():
        raise SystemExit(
            "Provide --prose-file <path/to/manuscript_slice.md> or set PHASE2_BENCHMARK_PROSE_PATH."
        )

    t0 = time.perf_counter()
    settings = load_effective_settings()
    media = Path(settings["media_path"])

    print("=== STEP 1: PREPARING LITERARY NARRATOR ANCHOR & ROUTING POLICY ===", flush=True)
    lit_wav, lit_tx = prepare_measured_literary_narrator_anchor(media)
    p_store = RoutingPolicyStore(media)
    policy = p_store.load()
    policy.narrator_anchor_mode = "literary_measured"
    policy.narrator_literary_wav = f"voices/{lit_wav.name}"
    policy.narrator_literary_transcript = lit_tx
    p_store.save(policy)

    print("\n=== STEP 2: GENERATING 4-SCOPE LLM DIRECTOR'S SCRIPT ===", flush=True)
    raw_prose = args.prose_file.read_text(encoding="utf-8")
    doc = generate_director_script_from_prose(
        raw_prose_md=raw_prose,
        slug_name=args.slug,
        settings=settings,
        llm_model=args.llm_model,
    )
    utts = doc["utterances"]
    g1_count = sum(1 for u in utts if u.get("gate1_flag"))
    print(
        f"  Generated {len(utts)} annotated utterances across {len(doc['scenes'])} scene scopes "
        f"in {doc['inference_provenance']['annotation_latency_sec']}s | Gate-1 Exception Flags: {g1_count}/{len(utts)}",
        flush=True,
    )

    print("\n=== STEP 3: SYNTHESIZING, SCORING LAYER-5 QC, & ASSEMBLING MASTER MIX ===", flush=True)
    completed = synthesize_and_assemble_director_script(args.slug, settings)
    qc_flagged = [u for u in completed["utterances"] if u.get("qc_flags")]
    print(
        f"\nPHASE 2 BENCHMARK COMPLETE in {round(time.perf_counter() - t0, 1)}s!\n"
        f"  Audio runtime: {completed['audio_duration_sec']}s ({completed['audio_duration_sec']/60.0:.2f} min)\n"
        f"  Export folder: {completed.get('export_dir')}\n"
        f"  Gate-1 Editorial Exceptions: {g1_count}/{len(utts)}\n"
        f"  Gate-2 Advisory QC Flags   : {len(qc_flagged)}/{len(utts)}",
        flush=True,
    )


if __name__ == "__main__":
    main()

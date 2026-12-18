from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Literal
from pydantic import BaseModel, Field

_ROUTING_LOCK = threading.RLock()


class RoutingPolicyConfig(BaseModel):
    """
    Configurable Phase 2 provisional routing policy (never hardcoded).
    Captures empirical Phase 1 rules while allowing instant adjustment or alpha-blend experiments.
    """

    policy_version: str = "phase2_provisional_v1"
    qwen_default_mode: Literal["cfgC_hybrid_centroid", "cfgB_full_prototype", "cfgA_fixed_baseline"] = (
        "cfgC_hybrid_centroid"
    )
    qwen_low_register_mode: Literal["cfgB_full_prototype", "cfgC_hybrid_centroid", "alpha_blend"] = (
        "cfgB_full_prototype"
    )
    low_register_prototype_ids: list[str] = Field(
        default_factory=lambda: [
            "ast_velvet_menace",
            "sh_cool_menace",
            "lae_low_intimate",
        ]
    )
    # Optional per-prototype or global centroid interpolation alpha in [0.0, 1.0] (1.0 = pure centroid, 0.0 = pure proto)
    prototype_centroid_alpha: dict[str, float] = Field(default_factory=dict)

    narrator_segmenter: Literal["sentence_intact", "legacy_165"] = "sentence_intact"
    narrator_anchor_mode: Literal["literary_measured", "frontmatter_promo"] = "literary_measured"
    narrator_literary_wav: str = "voices/narrator_literary_dry_24k.wav"
    narrator_literary_transcript: str = (
        "Sallow light leaked from its grimy windows, casting jaundiced pools across the wet cobblestones."
    )

    skye_gemini_model: str = "gemini-3.8-flash-tts"
    skye_gemini_voice: str = "Sulafat"
    skye_language_code: str = "en-GB"
    skye_dialect_hint: str = "Educated Southern British accent"
    gemini_loudness_trim_db: float = -1.6
    elevenlabs_loudness_trim_db: float = -0.8


class RoutingPolicyStore:
    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.file_path = media_path / "project" / "routing_policy.json"
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> RoutingPolicyConfig:
        with _ROUTING_LOCK:
            if not self.file_path.exists():
                cfg = RoutingPolicyConfig()
                self.save(cfg)
            else:
                try:
                    raw = json.loads(self.file_path.read_text(encoding="utf-8"))
                    cfg = RoutingPolicyConfig(**raw)
                except Exception:
                    cfg = RoutingPolicyConfig()
            exp_file = self.media_path / "project" / "expanded_affect_prototypes.json"
            if exp_file.exists():
                try:
                    exp_raw = json.loads(exp_file.read_text(encoding="utf-8"))
                    for pid in exp_raw.get("low_register_prototype_ids", []):
                        if pid and pid not in cfg.low_register_prototype_ids:
                            cfg.low_register_prototype_ids.append(pid)
                except Exception:
                    pass
            return cfg

    def save(self, cfg: RoutingPolicyConfig) -> RoutingPolicyConfig:
        with _ROUTING_LOCK:
            tmp = self.file_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(cfg.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(str(tmp), str(self.file_path))
            return cfg


def resolve_qwen_conditioning_rule(
    prototype_id: str | None,
    policy: RoutingPolicyConfig,
) -> dict[str, Any]:
    """
    Resolve which Qwen3 conditioning configuration (`cfgC`, `cfgB`, `cfgA`, or `alpha_blend`)
    governs a specific utterance, returning explicit rule provenance.
    """
    pid = (prototype_id or "").strip()
    if pid and pid in policy.prototype_centroid_alpha:
        alpha = float(policy.prototype_centroid_alpha[pid])
        return {
            "conditioning_mode": "alpha_blend",
            "centroid_alpha": max(0.0, min(1.0, alpha)),
            "rule_triggered": f"explicit_prototype_alpha({pid}={alpha:.2f})",
        }

    if pid and pid in policy.low_register_prototype_ids:
        mode = policy.qwen_low_register_mode
        alpha = 0.0 if mode == "cfgB_full_prototype" else (1.0 if mode == "cfgC_hybrid_centroid" else 0.5)
        return {
            "conditioning_mode": mode,
            "centroid_alpha": alpha,
            "rule_triggered": f"low_register_menace_intimacy_override->{mode}",
        }

    mode = policy.qwen_default_mode
    alpha = 1.0 if mode == "cfgC_hybrid_centroid" else 0.0
    return {
        "conditioning_mode": mode,
        "centroid_alpha": alpha,
        "rule_triggered": f"general_default->{mode}",
    }

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

NarrativeConsciousnessMode = Literal[
    "neutral_narration",
    "focalized_narration",
    "free_indirect_discourse",
    "explicit_internal_monologue",
    "spoken_dialogue",
]

RegulationStrategy = Literal[
    "unfiltered",
    "suppression",
    "masking",
    "theatrical_deflection",
    "controlled_dominance",
    "partial_softening",
    "collapsed_control",
]

OrdinalOrScalar = float | Literal["none", "low", "mild", "moderate", "high", "extreme"] | None


class InternalAffectState(BaseModel):
    """Layer 1: Inferred or experimentally manipulated internal affective state (engine-independent)."""

    positive_affect: OrdinalOrScalar = None
    negative_affect: OrdinalOrScalar = None
    arousal: OrdinalOrScalar = None
    perceived_control: OrdinalOrScalar = None
    discrete_emotions: list[str] = Field(default_factory=list)
    uncertainty: float | None = Field(default=None, ge=0.0, le=1.0)


class MotivationalState(BaseModel):
    """Layer 2: Interpersonal goal and relational stance."""

    interpersonal_goal: str = ""
    intended_dominance: OrdinalOrScalar = None
    interpersonal_warmth: OrdinalOrScalar = None


class ExpressiveRegulation(BaseModel):
    """Layer 3: Regulatory transformation moderating internal state -> observable expression."""

    strategy: RegulationStrategy = "unfiltered"
    emotional_concealment: OrdinalOrScalar = None
    theatricality: OrdinalOrScalar = None
    genuineness: OrdinalOrScalar = None
    notes: str = ""


class DeterministicTimingSpec(BaseModel):
    """Deterministic DSP instructions executed independently of synthesis engine."""

    pre_pause_ms: int = 0
    post_pause_ms: int = 420
    inline_breaks_ms: list[int] = Field(default_factory=list)
    rate_multiplier: float = 1.0
    pitch_semitones: float = 0.0
    bus: Literal["dialogue", "fx_internal", "fx_telepathy"] = "dialogue"


class InterpretiveDirectionSpec(BaseModel):
    """Interpretive acting guidance translated by modular engine adapters."""

    acting_direction: str = ""
    vocal_register: str = ""
    recommended_prototype_id: str | None = None
    emphasis_tokens: list[str] = Field(default_factory=list)


class IntendedExpression(BaseModel):
    """Layer 4: Context-specific observable expression target."""

    interpretive: InterpretiveDirectionSpec = Field(default_factory=InterpretiveDirectionSpec)
    deterministic: DeterministicTimingSpec = Field(default_factory=DeterministicTimingSpec)


class AcousticObservation(BaseModel):
    """
    Layer 5: Strictly objective acoustic, prosodic, ASR, and speaker-embedding measurements.
    Kept strictly distinct from perceptual judgments of affect, fidelity, or naturalness.
    """

    duration_sec: float = 0.0
    active_speech_sec: float = 0.0
    rms_active_db: float = 0.0
    peak_dbfs: float = 0.0
    crest_factor_db: float = 0.0
    f0_median_hz: float | None = None
    f0_iqr_semitones: float | None = None
    f0_range_semitones: float | None = None
    spectral_centroid_hz: float = 0.0
    articulation_rate_wps: float = 0.0
    internal_pause_count: int = 0
    max_internal_pause_ms: float = 0.0
    boundary_flux_spike: float = 0.0
    whisper_transcript: str = ""
    whisper_wer: float = 0.0
    whisper_cer: float = 0.0
    wavlm_cosine_to_centroid: float | None = None
    wavlm_calibrated_zscore: float | None = None
    wavlm_within_human_p10: bool | None = None
    qwen_spk_cosine_to_centroid: float | None = None


class PerceptualJudgment(BaseModel):
    """
    Layer 6: Human (or blinded observer) perceptual ratings.
    Never conflated with Layer 5 acoustic measurements.
    """

    rater_id: str = "jd"
    blinded: bool = True
    perceived_affect_labels: list[str] = Field(default_factory=list)
    perceived_authenticity: Literal["genuine", "masked_concealed", "ambiguous"] | None = None
    vocal_identity_1_5: int | None = Field(default=None, ge=1, le=5)
    expressive_fidelity_1_5: int | None = Field(default=None, ge=1, le=5)
    naturalness_1_5: int | None = Field(default=None, ge=1, le=5)
    intelligibility_1_5: int | None = Field(default=None, ge=1, le=5)
    artifact_flags: list[str] = Field(default_factory=list)
    notes: str = ""
    rated_at: str = ""


# --- Four-Scope Inheritance & Expiration Hierarchy ---


class TraitScope(BaseModel):
    """Persistent character personality, vocal baseline, and habitual regulatory style across books."""

    character_id: str
    canonical_speaker: str
    dialect_code: str = "en-GB"
    vocal_baseline_summary: str = ""
    personality_summary: str = ""
    habitual_regulation: RegulationStrategy = "unfiltered"
    baseline_prototype_id: str | None = None
    default_rate: float = 0.98
    default_pitch_semitones: float = 0.0


class LongitudinalScope(BaseModel):
    """Multi-chapter / arc state shifts (overrides TraitScope defaults where specified)."""

    arc_id: str = "book1_part1"
    chapter_range: tuple[float, float] = (0.0, 14.0)
    baseline_affect_shift: InternalAffectState | None = None
    relational_stance_overrides: dict[str, str] = Field(default_factory=dict)
    override_prototype_id: str | None = None


class SceneScope(BaseModel):
    """Scene-panel state; resets automatically at '---' manuscript scene boundaries."""

    scene_id: str
    panel_index: int
    focal_pov: str = "SKYE"
    scene_affect: InternalAffectState = Field(default_factory=InternalAffectState)
    scene_goal: str = ""
    scene_acting_baseline: str = ""
    active_prototype_id: str | None = None
    reset_on_panel_boundary: bool = True


class UtteranceScope(BaseModel):
    """Momentary utterance direction; strictly expires immediately after utterance_id."""

    utterance_id: str
    narrative_mode: NarrativeConsciousnessMode = "spoken_dialogue"
    internal_affect: InternalAffectState | None = None
    motivational_state: MotivationalState | None = None
    expressive_regulation: ExpressiveRegulation | None = None
    intended_expression: IntendedExpression = Field(default_factory=IntendedExpression)
    ambiguity_flag: bool = False
    ambiguity_reason: str = ""
    expires_after_utterance: Literal[True] = True


def resolve_scoped_direction(
    trait: TraitScope,
    utterance: UtteranceScope,
    scene: SceneScope | None = None,
    longitudinal: LongitudinalScope | None = None,
) -> dict[str, Any]:
    """
    Deterministic 4-scope resolver with strict non-bleed semantics:
    Trait -> Longitudinal -> Scene -> Utterance (utterance fields never mutate scene/trait).
    """
    proto_id = (
        utterance.intended_expression.interpretive.recommended_prototype_id
        or (scene.active_prototype_id if scene else None)
        or (longitudinal.override_prototype_id if longitudinal else None)
        or trait.baseline_prototype_id
    )
    parts: list[str] = []
    if scene and scene.scene_acting_baseline:
        parts.append(scene.scene_acting_baseline)
    if utterance.intended_expression.interpretive.acting_direction:
        parts.append(utterance.intended_expression.interpretive.acting_direction)
    effective_direction = "; ".join(parts) if parts else trait.vocal_baseline_summary

    reg = utterance.expressive_regulation or ExpressiveRegulation(strategy=trait.habitual_regulation)
    det = utterance.intended_expression.deterministic

    return {
        "utterance_id": utterance.utterance_id,
        "character_id": trait.character_id,
        "dialect_code": trait.dialect_code,
        "narrative_mode": utterance.narrative_mode,
        "effective_prototype_id": proto_id,
        "effective_acting_direction": effective_direction,
        "regulation_strategy": reg.strategy,
        "rate_multiplier": det.rate_multiplier or trait.default_rate,
        "pitch_semitones": det.pitch_semitones if det.pitch_semitones != 0.0 else trait.default_pitch_semitones,
        "post_pause_ms": det.post_pause_ms,
        "bus": det.bus,
        "expires_after_utterance": True,
    }


class AffectivePrototype(BaseModel):
    prototype_id: str
    character_id: str
    label: str
    clip_id: str
    rel_media_path: str = ""
    duration_sec: float = 0.0
    verbatim_transcript: str = ""
    is_trait_baseline: bool = False
    internal_affect: InternalAffectState = Field(default_factory=InternalAffectState)
    motivational_state: MotivationalState = Field(default_factory=MotivationalState)
    expressive_regulation: ExpressiveRegulation = Field(default_factory=ExpressiveRegulation)
    intended_delivery_summary: str = ""


class CharacterSpeakerCalibration(BaseModel):
    """Empirical within-character & between-character WavLM speaker-embedding calibration."""

    character_id: str
    prototype_clip_count: int
    held_out_clip_count: int
    within_char_mean: float
    within_char_std: float
    within_char_p10: float
    within_char_p50: float
    within_char_p90: float
    between_char_mean: float
    between_char_p95: float
    separability_dprime: float

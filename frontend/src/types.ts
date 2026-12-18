export interface VaultChapterSummary {
  filename: string;
  rel_path: string;
  title: string;
  chapter_number?: number | string;
  order?: number;
  status: string;
  pov: string;
  words: number;
  kind: 'script' | 'webvtt' | 'prose';
  is_frontmatter_archived: boolean;
  turn_count: number;
  rendered_count: number;
  interjection_count?: number;
  speakers: string[];
}

export interface TakeRecord {
  take_key: string;
  label: string;
  wav_filename: string;
  speaker: string;
  provider: string;
  model: string;
  voice_id: string;
  style: string;
  clean_text: string;
  scratch_mode: boolean;
  pitch_semitones?: number;
  latency_ms: number;
  lexicon_applied: string[];
  created_at: number;
  duration_sec: number;
  sample_rate: number;
  lufs: number;
  peaks: number[];
}

export interface ReferenceClip {
  clip_id: string;
  character_id: string;
  label: string;
  filename: string;
  rel_media_path: string;
  source_folder: string;
  duration_sec: number;
  sample_rate: number;
  moods: string[];
  transcript: string;
  suitability_score: number;
  peaks: number[];
}

export interface SceneAudioAsset {
  asset_id: string;
  category: 'sfx' | 'score' | 'legacy_full_cast';
  label: string;
  filename: string;
  rel_media_path: string;
  stream_url: string;
  duration_sec: number;
  sample_rate: number;
  peaks: number[];
}

export interface ChapterAssetsBundle {
  chapter_folder?: string | null;
  sfx: SceneAudioAsset[];
  musical_score: SceneAudioAsset[];
  legacy_full_cast: SceneAudioAsset[];
}

export type InterjectionAction =
  | 'keep_narrator'
  | 'strip_merge'
  | 'strip_split'
  | 'fold_style'
  | 'canon_fix';

export interface InterjectionLedgerItem {
  id: string;
  kind: 'interjecting_bridge' | 'bare_attribution' | 'speech_manner_verb' | 'blocking_beat' | 'canon_alignment';
  action: InterjectionAction;
  speaker_before: string;
  quote_before: string;
  original_clause: string;
  edited_narrator_text: string;
  folded_style_cue: string;
  speaker_after: string;
  quote_after: string;
  same_speaker_wrap?: boolean;
  turn_index_hint: number;
  rationale?: string;
}

export interface InterjectionLedger {
  slug: string;
  filename: string;
  title: string;
  summary_note?: string;
  stats: {
    total: number;
    stripped: number;
    kept_narrator: number;
    canon_fixes: number;
  };
  items: InterjectionLedgerItem[];
}

export interface TimelineTrack {
  id: string;
  name: string;
  kind: 'dialogue' | 'fx' | 'sfx' | 'score';
  color: string;
  volume_db: number;
  pan: number;
  mute: boolean;
  solo: boolean;
  fx_preset: 'dry' | 'internal_thought' | 'telepathy_psychic';
  duck_under_dialogue?: boolean;
}

export interface TimelineClip {
  id: string;
  track_id: string;
  kind: 'voice' | 'sfx' | 'score';
  turn_index?: number | null;
  content_hash?: string | null;
  speaker: string;
  style?: string;
  bus?: string;
  label: string;
  clean_text: string;
  wav_filename: string;
  rel_media_path: string;
  stream_url: string;
  provider: string;
  start_sec: number;
  source_duration_sec: number;
  duration_sec: number;
  trim_start_sec: number;
  trim_end_sec: number;
  fade_in_ms: number;
  fade_out_ms: number;
  gain_db: number;
  user_positioned: boolean;
  peaks: number[];
}

export interface ChapterTimeline {
  slug: string;
  filename: string;
  title: string;
  sample_rate: number;
  total_duration_sec: number;
  tracks: TimelineTrack[];
  clips: TimelineClip[];
}

export interface ScriptTurn {
  index: number;
  turn_id: string;
  content_hash: string;
  speaker: string;
  raw_speaker: string;
  profile_id?: string;
  clip_character_id?: string;
  canonical_speaker: string;
  display_speaker: string;
  speaker_color: string;
  speaker_tier: string;
  style: string;
  spoken_with_tags: string;
  clean_text: string;
  post_pause_ms: number;
  bus: 'dialogue' | 'fx_internal' | 'fx_telepathy';
  preferred_clip_id?: string;
  is_interruption: boolean;
  is_heading: boolean;
  raw_markdown: string;
  active_take?: TakeRecord | null;
  takes?: TakeRecord[];
}

export interface ProsePanel {
  panel_index: number;
  pov: string;
  flashback_variant?: string | null;
  word_count: number;
  prose: string;
}

export interface LoadedChapter {
  slug?: string;
  filename: string;
  rel_path: string;
  kind: 'script' | 'webvtt' | 'prose';
  title: string;
  chapter_number?: number | string;
  pov?: string;
  frontmatter: Record<string, unknown>;
  score?: string;
  score_begin?: string;
  score_end?: string;
  speakers?: string[];
  turn_count?: number;
  rendered_count?: number;
  estimated_duration_sec?: number;
  scratch_mode?: boolean;
  turns?: ScriptTurn[];
  panels?: ProsePanel[];
  raw_prose?: string;
  adapted_markdown?: string;
  engine_used?: string;
  llm_fallback_notice?: string;
  chapter_assets?: ChapterAssetsBundle;
  ledger?: InterjectionLedger;
  timeline?: ChapterTimeline;
}

export interface CastVariant {
  id: string;
  speaker_tag: string;
  label: string;
  voice_id: string;
  preferred_clip_id?: string;
  reference_wav?: string;
  gemini_voice?: string;
  openai_voice?: string;
  speed?: number;
  pitch_semitones?: number;
  persona_prompt?: string;
}

export interface CastProfile {
  id: string;
  speaker: string;
  display_name: string;
  aliases: string[];
  tier: 'narrator' | 'principal' | 'minor_npc';
  color: string;
  gender: string;
  language_code: string;
  persona_prompt: string;
  sample_quote?: string;
  master_voice: {
    provider: string;
    voice_id: string;
    preferred_clip_id?: string;
    gemini_voice?: string;
    gemini_model?: string;
    openai_voice?: string;
    openai_model?: string;
    elevenlabs_voice_id?: string;
    elevenlabs_model?: string;
    speed: number;
    pitch_semitones?: number;
  };
  scratch_voice: {
    provider: string;
    voice_id: string;
    speed: number;
  };
  variants: CastVariant[];
  reference_wav?: string | null;
  gemini_preview_wav?: string | null;
  vault_note?: string;
  vault_excerpt?: string;
  notes?: string;
}

export interface AuditionGalleryEntry {
  profile_id: string;
  speaker: string;
  display_name: string;
  source_kind: 'bg3_clip_clone' | 'qwen_voicedesign_anchor';
  sample_line: string;
  candidates: Array<{
    label: string;
    provider: string;
    voice_id: string;
    clip_id?: string;
    take: TakeRecord;
  }>;
}

export interface LexiconEntry {
  id: string;
  term: string;
  variants: string[];
  phonetic: string;
  ipa: string;
  category: string;
  notes: string;
  enabled: boolean;
}

export interface ExportManifest {
  chapter: string;
  slug: string;
  export_dir: string;
  export_folder_name: string;
  created_at: string;
  total_duration_sec: number;
  turns_exported: number;
  clips_exported?: number;
  bandlab_stem_count: number;
  stems: Array<{
    track_number: number;
    track_name: string;
    filename: string;
    bytes: number;
  }>;
  audacity_lof: string;
  audacity_labels: string;
  master_wav?: string;
  master_mp3?: string;
  composite_wav: string;
  composite_mp3: string;
  providers_used: string[];
}

export interface ElevenLabsVoiceItem {
  voice_id: string;
  name: string;
  category: string;
}

export interface ProviderModelItem {
  id: string;
  label: string;
}

export interface QwenGpuStatus {
  available: boolean;
  cuda: boolean;
  device_name: string;
  vram_gb: number;
  base_loaded?: boolean;
  voicedesign_loaded?: boolean;
  error?: string;
}

export interface HealthInfo {
  status: string;
  version?: string;
  vault_path: string;
  vault_exists: boolean;
  media_path: string;
  qwen_gpu?: QwenGpuStatus;
  clip_bank?: {
    character_count: number;
    total_clips: number;
  };
  providers_configured: Record<string, boolean>;
  voice_catalogs: {
    local_kokoro: string[];
    gemini_tts: string[];
    openai_tts: string[];
    elevenlabs_tts?: ElevenLabsVoiceItem[];
  };
}

export interface BlindedTrialOption {
  blind_label: string;
  sample_id: string;
  rel_wav_path: string;
  hidden_condition_id: string;
  hidden_condition_label: string;
  alt_seed_wavs: string[];
}

export interface BlindedAuditionTrial {
  trial_id: string;
  section: string;
  character_id: string;
  display_speaker: string;
  target_prototype_label?: string;
  reference_clip_rel_path?: string;
  internal_affect?: Record<string, unknown>;
  expressive_regulation?: Record<string, unknown>;
  question_focus: string;
  context_note: string;
  target_text: string;
  options: BlindedTrialOption[];
}

export interface PerceptualSampleScore {
  vocal_identity_1_5?: number;
  expressive_fidelity_1_5?: number;
  naturalness_1_5?: number;
  perceived_authenticity?: 'genuine' | 'masked_concealed' | 'ambiguous' | '';
}

export interface TrialPerceptualRating {
  preferred_sample_id?: string;
  preferred_blind_label?: string;
  by_sample: Record<string, PerceptualSampleScore>;
  notes?: string;
  updated_at?: string;
}

export interface SpeakerCalibrationStats {
  character_id: string;
  prototype_clip_count: number;
  held_out_clip_count: number;
  within_char_mean: number;
  within_char_std: number;
  within_char_p10: number;
  within_char_p50: number;
  within_char_p90: number;
  between_char_mean: number;
  between_char_p95: number;
  separability_dprime: number;
}

export interface ExperimentConditionAggregate {
  n: number;
  mean_whisper_wer: number;
  mean_max_internal_pause_ms: number;
  mean_wavlm_cosine?: number | null;
  sd_wavlm_cosine?: number | null;
  mean_calibrated_zscore?: number | null;
  pct_within_human_p10?: number | null;
}

export interface ExperimentManifest {
  experiment_id: string;
  title: string;
  created_at: string;
  elapsed_sec: number;
  shared_carrier_sentence: string;
  seeds: number[];
  held_out_speaker_calibrations: Record<string, SpeakerCalibrationStats>;
  condition_aggregates: Record<string, ExperimentConditionAggregate>;
  blinded_trials: BlindedAuditionTrial[];
  samples: Array<Record<string, unknown>>;
  perceptual_ratings?: Record<string, TrialPerceptualRating>;
}

export interface RoutingPolicyConfig {
  policy_version: string;
  qwen_default_mode: 'cfgC_hybrid_centroid' | 'cfgB_full_prototype' | 'cfgA_fixed_baseline';
  qwen_low_register_mode: 'cfgB_full_prototype' | 'cfgC_hybrid_centroid' | 'alpha_blend';
  low_register_prototype_ids: string[];
  prototype_centroid_alpha: Record<string, number>;
  narrator_segmenter: 'sentence_intact' | 'legacy_165';
  narrator_anchor_mode: 'literary_measured' | 'frontmatter_promo';
  narrator_literary_wav: string;
  narrator_literary_transcript: string;
  skye_gemini_model: string;
  skye_gemini_voice: string;
  skye_language_code: string;
  skye_dialect_hint: string;
  gemini_loudness_trim_db: number;
  elevenlabs_loudness_trim_db: number;
}

export interface DirectorUtterance {
  index: number;
  utterance_id: string;
  content_hash: string;
  scene_id: string;
  panel_index: number;
  speaker: string;
  character_id: string;
  display_speaker: string;
  speaker_color: string;
  speaker_confidence: number;
  narrative_mode:
    | 'neutral_narration'
    | 'focalized_narration'
    | 'free_indirect_discourse'
    | 'explicit_internal_monologue'
    | 'spoken_dialogue';
  clean_text: string;
  spoken_with_pauses: string;
  trimmed_attribution: string;
  internal_affect: {
    positive_affect?: string;
    negative_affect?: string;
    arousal?: string;
    perceived_control?: string;
    discrete_emotions?: string[];
  };
  expressive_regulation: {
    strategy?: string;
    emotional_concealment?: string;
  };
  intended_expression: {
    interpretive: {
      acting_direction: string;
      recommended_prototype_id?: string | null;
    };
    deterministic: {
      post_pause_ms: number;
      bus: 'dialogue' | 'fx_internal' | 'fx_telepathy';
    };
  };
  routing_plan: Record<string, unknown>;
  gate1_flag: boolean;
  gate1_reason: string;
  gate1_resolved: boolean;
  active_take?: TakeRecord | null;
  takes?: TakeRecord[];
  acoustic_observation?: Record<string, unknown> | null;
  qc_flags: Array<{ code: string; severity: string; detail: string }>;
  qc_resolved: boolean;
  qc_resolution_kind?: string | null;
  regeneration_count: number;
}

export interface DirectorSceneScope {
  scene_id: string;
  panel_index: number;
  word_count: number;
  focal_pov: string;
  scene_goal: string;
  scene_acting_baseline: string;
  dominant_tension: string;
  reset_on_panel_boundary: boolean;
}

export interface DirectorTelemetry {
  active_human_editing_sec: number;
  editing_min_per_audio_min: number;
  total_utterances: number;
  gate1_initial_flags: number;
  gate2_initial_qc_flags: number;
  qc_false_positive_count: number;
  qc_true_positive_count: number;
  total_regenerations: number;
  first_pass_accepted_count: number;
  first_pass_acceptance_rate: number;
  regeneration_events: Array<Record<string, unknown>>;
  by_routing_rule?: Record<
    string,
    { utterances: number; regenerated: number; qc_flagged: number; false_positives: number }
  >;
}

export interface DirectorScriptDoc {
  slug: string;
  filename: string;
  title: string;
  chapter_number: number | string;
  pov: string;
  created_at: string;
  inference_provenance: {
    llm_model: string;
    system_prompt_sha256: string;
    routing_policy_version: string;
    annotation_latency_sec: number;
    panel_count: number;
  };
  scenes: DirectorSceneScope[];
  utterances: DirectorUtterance[];
  audio_duration_sec: number;
  master_mp3_url: string;
  export_folder_name: string;
  export_dir?: string;
  telemetry: DirectorTelemetry;
}

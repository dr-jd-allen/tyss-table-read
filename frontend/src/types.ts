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
  latency_ms: number;
  lexicon_applied: string[];
  created_at: number;
  duration_sec: number;
  sample_rate: number;
  lufs: number;
  peaks: number[];
}

export interface ScriptTurn {
  index: number;
  turn_id: string;
  content_hash: string;
  speaker: string;
  raw_speaker: string;
  canonical_speaker: string;
  display_speaker: string;
  speaker_color: string;
  speaker_tier: string;
  style: string;
  spoken_with_tags: string;
  clean_text: string;
  post_pause_ms: number;
  bus: 'dialogue' | 'fx_internal' | 'fx_telepathy';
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
}

export interface CastVariant {
  id: string;
  speaker_tag: string;
  label: string;
  voice_id: string;
  gemini_voice?: string;
  openai_voice?: string;
  speed?: number;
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
  master_voice: {
    provider: string;
    voice_id: string;
    gemini_voice?: string;
    openai_voice?: string;
    elevenlabs_voice_id?: string;
    speed: number;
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
  bandlab_stem_count: number;
  stems: Array<{
    track_number: number;
    track_name: string;
    filename: string;
    bytes: number;
  }>;
  audacity_lof: string;
  audacity_labels: string;
  composite_wav: string;
  composite_mp3: string;
  providers_used: string[];
}

export interface HealthInfo {
  status: string;
  vault_path: string;
  vault_exists: boolean;
  media_path: string;
  providers_configured: Record<string, boolean>;
  voice_catalogs: {
    local_kokoro: string[];
    gemini_tts: string[];
    openai_tts: string[];
  };
}

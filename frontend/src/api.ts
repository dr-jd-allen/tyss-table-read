import type {
  AuditionGalleryEntry,
  CastProfile,
  ChapterTimeline,
  DirectorScriptDoc,
  DirectorTelemetry,
  DirectorUtterance,
  ElevenLabsVoiceItem,
  ExperimentManifest,
  ExportManifest,
  HealthInfo,
  InterjectionAction,
  LexiconEntry,
  LoadedChapter,
  ProviderModelItem,
  QwenGpuStatus,
  ReferenceClip,
  RoutingPolicyConfig,
  SceneAudioAsset,
  ScriptTurn,
  TakeRecord,
  TrialPerceptualRating,
  VaultChapterSummary,
} from './types';

async function request<T>(url: string, init?: RequestInit, attempt = 0): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
      cache: 'no-store',
      headers: {
        'Content-Type': 'application/json',
        ...(init?.headers || {}),
      },
      ...init,
    });
  } catch (netErr) {
    if (attempt < 2) {
      await new Promise((r) => setTimeout(r, 350));
      return request<T>(url, init, attempt + 1);
    }
    throw netErr;
  }

  const rawText = await res.text();
  if (!res.ok) {
    if (attempt < 2 && (res.status === 502 || res.status === 503 || res.status === 504)) {
      await new Promise((r) => setTimeout(r, 350));
      return request<T>(url, init, attempt + 1);
    }
    let detail = `HTTP ${res.status}`;
    if (rawText) {
      try {
        const parsed = JSON.parse(rawText);
        detail = parsed.detail || JSON.stringify(parsed);
      } catch {
        detail = rawText.slice(0, 240);
      }
    }
    throw new Error(detail);
  }

  return (rawText ? JSON.parse(rawText) : {}) as T;
}

export const api = {
  getHealth: () => request<HealthInfo>('/api/health'),

  getSettings: () => request<Record<string, unknown>>('/api/settings'),

  saveSettings: (payload: Record<string, unknown>) =>
    request<Record<string, unknown>>('/api/settings', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listChapters: () =>
    request<{
      chapters: VaultChapterSummary[];
      archived_frontmatter: VaultChapterSummary[];
      vault_exists: boolean;
    }>('/api/vault/chapters'),

  loadChapter: (rel_path: string, scratch_mode = false) =>
    request<LoadedChapter>('/api/chapters/load', {
      method: 'POST',
      body: JSON.stringify({ rel_path, scratch_mode }),
    }),

  convertProse: (params: {
    rel_path: string;
    llm_backend: string;
    trim_bare_attributions: boolean;
    save_to_vault: boolean;
    scratch_mode: boolean;
  }) =>
    request<LoadedChapter>('/api/chapters/convert-prose', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  saveScript: (params: {
    filename: string;
    frontmatter: Record<string, unknown>;
    turns: ScriptTurn[];
    scratch_mode: boolean;
  }) =>
    request<LoadedChapter>('/api/chapters/save-script', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  applyLedgerDecision: (params: {
    filename: string;
    frontmatter: Record<string, unknown>;
    turns: ScriptTurn[];
    item_id: string;
    action: InterjectionAction;
    edited_narrator_text?: string;
    folded_style_cue?: string;
    save_to_vault?: boolean;
    scratch_mode?: boolean;
  }) =>
    request<LoadedChapter>('/api/chapters/ledger/apply', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  mutateTurns: (params: {
    filename: string;
    frontmatter: Record<string, unknown>;
    turns: ScriptTurn[];
    operation: 'insert_above' | 'insert_below' | 'split_turn' | 'merge_next' | 'delete_turn';
    turn_index: number;
    split_char_offset?: number;
    speaker?: string;
    scratch_mode?: boolean;
  }) =>
    request<LoadedChapter>('/api/chapters/turns/mutate', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  saveTurnOverride: (params: {
    filename: string;
    content_hash: string;
    post_pause_ms?: number;
    style?: string;
    bus?: string;
    speaker?: string;
    preferred_clip_id?: string;
    active_take_key?: string;
    user_pinned_take?: boolean;
  }) =>
    request<{ status: string }>('/api/chapters/turn-override', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  renderTurn: (params: {
    filename: string;
    speaker: string;
    clean_text: string;
    spoken_with_tags?: string;
    style: string;
    content_hash: string;
    preferred_clip_id?: string;
    override_provider?: string;
    override_voice_id?: string;
    override_model?: string;
    scratch_mode: boolean;
    spin_count?: number;
    force_new?: boolean;
  }) =>
    request<{ active_take: TakeRecord; takes: TakeRecord[] }>('/api/tts/render-turn', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  deleteTake: (params: { filename: string; content_hash: string; take_key: string }) =>
    request<{ active_take: TakeRecord | null; takes: TakeRecord[] }>('/api/chapters/delete-take', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  renderBatch: (params: {
    rel_path: string;
    start_index: number;
    count: number;
    scratch_mode: boolean;
    force_regenerate?: boolean;
  }) =>
    request<LoadedChapter & { batch_summary: { newly_rendered: number; cache_hits: number } }>(
      '/api/tts/render-batch',
      {
        method: 'POST',
        body: JSON.stringify(params),
      }
    ),

  runShootout: (params: {
    speaker: string;
    text: string;
    style: string;
    candidates: Array<{ provider: string; voice_id: string; model_id?: string; label: string }>;
  }) =>
    request<{
      results: Array<{
        status: 'ok' | 'error';
        label: string;
        take?: TakeRecord;
        error?: string;
      }>;
    }>('/api/tts/shootout', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  getAuditions: () => request<{ entries: AuditionGalleryEntry[] }>('/api/auditions'),

  listClips: (forceRescan = false) =>
    request<{
      by_character: Record<string, ReferenceClip[]>;
      character_count: number;
      total_clips: number;
    }>(`/api/clips?force_rescan=${forceRescan ? 'true' : 'false'}`),

  updateClipTranscript: (clipId: string, transcript: string) =>
    request<{ clip: ReferenceClip }>(`/api/clips/${clipId}/transcript`, {
      method: 'PUT',
      body: JSON.stringify({ transcript }),
    }),

  listCast: () =>
    request<{
      profiles: CastProfile[];
      clip_bank: Record<string, ReferenceClip[]>;
      qwen_gpu: QwenGpuStatus;
      providers_configured?: Record<string, boolean>;
      kokoro_voices: string[];
      gemini_voices: string[];
      openai_voices: string[];
      elevenlabs_voices?: ElevenLabsVoiceItem[];
      model_catalogs?: Record<string, ProviderModelItem[]>;
    }>('/api/cast'),

  updateCast: (profileId: string, patch: Partial<CastProfile>) =>
    request<{ profile: CastProfile }>(`/api/cast/${profileId}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  previewCastVoice: (
    profileId: string,
    params: { text?: string; style?: string; force_new?: boolean }
  ) =>
    request<{ take: TakeRecord }>(`/api/cast/${profileId}/preview`, {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  uploadReferenceClip: async (profileId: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    const res = await fetch(`/api/cast/${profileId}/reference-clip`, {
      method: 'POST',
      body: fd,
    });
    const raw = await res.text();
    if (!res.ok) {
      throw new Error(raw || `HTTP ${res.status}`);
    }
    return JSON.parse(raw) as { profile: CastProfile };
  },

  designQwenVoice: (
    profileId: string,
    params: {
      persona_prompt: string;
      anchor_text?: string;
      candidate_index?: number;
      variant_id?: string;
    }
  ) =>
    request<{ wav_filename: string; clip?: ReferenceClip; latency_ms: number }>(
      `/api/cast/${profileId}/qwen-design`,
      {
        method: 'POST',
        body: JSON.stringify(params),
      }
    ),

  designGeminiVoice: (
    profileId: string,
    params: { display_name: string; persona_prompt: string; gender: string; language_code: string }
  ) =>
    request<{ voice_id: string; preview_wav?: string }>(`/api/cast/${profileId}/gemini-design`, {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  getLexicon: () => request<{ entries: LexiconEntry[] }>('/api/lexicon'),

  upsertLexicon: (entry: Partial<LexiconEntry> & { term: string; phonetic: string }) =>
    request<{ entries: LexiconEntry[] }>('/api/lexicon', {
      method: 'POST',
      body: JSON.stringify(entry),
    }),

  deleteLexicon: (entryId: string) =>
    request<{ entries: LexiconEntry[] }>(`/api/lexicon/${entryId}`, {
      method: 'DELETE',
    }),

  previewLexiconWord: (term: string, phonetic: string, speaker = 'NARRATOR') =>
    request<{ take: TakeRecord }>('/api/lexicon/preview', {
      method: 'POST',
      body: JSON.stringify({ term, phonetic, speaker }),
    }),

  syncTimeline: (rel_path: string, scratch_mode = false, reset_positions = false) =>
    request<{ timeline: ChapterTimeline }>('/api/timeline/sync', {
      method: 'POST',
      body: JSON.stringify({ rel_path, scratch_mode, reset_positions }),
    }),

  saveTimeline: (filename: string, timeline: ChapterTimeline) =>
    request<{ timeline: ChapterTimeline }>('/api/timeline', {
      method: 'PUT',
      body: JSON.stringify({ filename, timeline }),
    }),

  addTimelineAsset: (params: {
    filename: string;
    asset: SceneAudioAsset;
    track_id: string;
    start_sec: number;
    max_duration_sec?: number;
    gain_db?: number;
  }) =>
    request<{ timeline: ChapterTimeline }>('/api/timeline/add-asset', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  exportChapter: (rel_path: string, scratch_mode = false, timeline_override?: ChapterTimeline) =>
    request<{ manifest: ExportManifest }>('/api/export', {
      method: 'POST',
      body: JSON.stringify({
        rel_path,
        scratch_mode,
        log_to_media_registry: true,
        timeline_override,
      }),
    }),

  listExperiments: () =>
    request<{
      experiments: Array<{
        experiment_id: string;
        title: string;
        created_at: string;
        sample_count: number;
        blinded_trial_count: number;
      }>;
    }>('/api/experiments'),

  getExperiment: (expId: string) => request<ExperimentManifest>(`/api/experiments/${expId}`),

  saveExperimentRating: (expId: string, trialId: string, payload: TrialPerceptualRating) =>
    request<{ status: string; perceptual_ratings: Record<string, TrialPerceptualRating> }>(
      `/api/experiments/${expId}/ratings/${trialId}`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  getAffectPrototypes: () =>
    request<{ by_character: Record<string, Array<{ prototype_id: string; label: string }>> }>(
      '/api/affect/prototypes'
    ),

  getRoutingPolicy: () => request<{ policy: RoutingPolicyConfig }>('/api/director/routing-policy'),

  saveRoutingPolicy: (policy: RoutingPolicyConfig) =>
    request<{ policy: RoutingPolicyConfig }>('/api/director/routing-policy', {
      method: 'PUT',
      body: JSON.stringify(policy),
    }),

  listDirectorScripts: () =>
    request<{
      scripts: Array<{
        slug: string;
        title: string;
        utterance_count: number;
        rendered_count: number;
        open_gate1_flags: number;
        open_gate2_qc_flags: number;
        audio_duration_sec: number;
        master_mp3_url: string;
      }>;
    }>('/api/director/scripts'),

  getDirectorScript: (slug: string) => request<DirectorScriptDoc>(`/api/director/scripts/${slug}`),

  updateDirectorUtterance: (slug: string, utteranceId: string, patch: Record<string, unknown>) =>
    request<{ utterance: DirectorUtterance; telemetry: DirectorTelemetry }>(
      `/api/director/scripts/${slug}/utterances/${utteranceId}/update`,
      {
        method: 'POST',
        body: JSON.stringify(patch),
      }
    ),

  regenerateDirectorUtterance: (slug: string, utteranceId: string, payload: Record<string, unknown>) =>
    request<{ utterance: DirectorUtterance; telemetry: DirectorTelemetry }>(
      `/api/director/scripts/${slug}/utterances/${utteranceId}/regenerate`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  rebounceDirectorScript: (slug: string) =>
    request<{ script: DirectorScriptDoc }>(`/api/director/scripts/${slug}/rebounce`, {
      method: 'POST',
    }),

  recordDirectorTelemetry: (slug: string, delta_active_sec: number) =>
    request<{ telemetry: DirectorTelemetry }>(`/api/director/scripts/${slug}/telemetry`, {
      method: 'POST',
      body: JSON.stringify({ delta_active_sec }),
    }),

  getBg3Status: () =>
    request<{
      available: boolean;
      bg3_data_dir?: string;
      presets?: string[];
      characters: Array<{ character_id: string; display_name: string; gender: string }>;
    }>('/api/bg3/status'),

  searchBg3Lines: (params: {
    character_id: string;
    query?: string;
    affect_preset?: string;
    min_words?: number;
    max_words?: number;
    limit?: number;
  }) =>
    request<{
      lines: Array<{
        uuid: string;
        transcript: string;
        wem_filename: string;
        larian_context: string;
        word_count: number;
        score: number;
      }>;
      count: number;
    }>('/api/bg3/search', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  importBg3Clip: (params: {
    character_id: string;
    target_profile_id?: string;
    wem_filename: string;
    transcript: string;
    mood_tags?: string[];
  }) =>
    request<{ clip: ReferenceClip }>('/api/bg3/import', {
      method: 'POST',
      body: JSON.stringify(params),
    }),

  auditChapterRepetition: (turns: ScriptTurn[], echo_window_words = 60) =>
    request<{
      total_words: number;
      turn_count: number;
      echo_count: number;
      echoes: Array<{
        turn_index: number;
        prev_turn_index: number;
        speaker: string;
        word: string;
        prev_word: string;
        stem: string;
        distance_words: number;
        turn_text: string;
      }>;
      crutch_words: Array<{ word: string; count: number; per_1k_words: number }>;
      repeated_phrases: Array<{ phrase: string; count: number }>;
    }>('/api/editorial/audit', {
      method: 'POST',
      body: JSON.stringify({ turns, echo_window_words }),
    }),

  proposeLiteraryPolish: (turns: ScriptTurn[], llm_model = 'gemini-3.8-flash', max_suggestions = 16) =>
    request<{
      model: string;
      editorial_summary: string;
      suggestions: Array<{
        turn_index: number;
        speaker: string;
        issue_kind: string;
        focus_term: string;
        original_text: string;
        suggested_text: string;
        rationale: string;
      }>;
    }>('/api/editorial/polish', {
      method: 'POST',
      body: JSON.stringify({ turns, llm_model, max_suggestions }),
    }),
};

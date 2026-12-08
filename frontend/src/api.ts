import type {
  CastProfile,
  ExportManifest,
  HealthInfo,
  LexiconEntry,
  LoadedChapter,
  ScriptTurn,
  TakeRecord,
  VaultChapterSummary,
} from './types';

async function request<T>(url: string, init?: RequestInit, attempt = 0): Promise<T> {
  let res: Response;
  try {
    res = await fetch(url, {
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

  saveTurnOverride: (params: {
    filename: string;
    content_hash: string;
    post_pause_ms?: number;
    style?: string;
    bus?: string;
    speaker?: string;
    active_take_key?: string;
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
    scratch_mode: boolean;
    spin_count?: number;
    force_new?: boolean;
  }) =>
    request<{ active_take: TakeRecord; takes: TakeRecord[] }>('/api/tts/render-turn', {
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
    candidates: Array<{ provider: string; voice_id: string; label: string }>;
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

  listCast: () =>
    request<{
      profiles: CastProfile[];
      kokoro_voices: string[];
      gemini_voices: string[];
      openai_voices: string[];
    }>('/api/cast'),

  updateCast: (profileId: string, patch: Partial<CastProfile>) =>
    request<{ profile: CastProfile }>(`/api/cast/${profileId}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    }),

  uploadReferenceClip: async (profileId: string, files: FileList | File[]) => {
    const fd = new FormData();
    Array.from(files).forEach((f) => fd.append('file', f));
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

  exportChapter: (rel_path: string, scratch_mode = false) =>
    request<{ manifest: ExportManifest }>('/api/export', {
      method: 'POST',
      body: JSON.stringify({ rel_path, scratch_mode, log_to_media_registry: true }),
    }),
};

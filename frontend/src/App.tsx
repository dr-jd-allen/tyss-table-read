import { useCallback, useEffect, useState } from 'react';
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  Clapperboard,
  Cpu,
  Feather,
  FlaskConical,
  ListMusic,
  Mic2,
  Settings,
  Sliders,
  SunMoon,
  Users,
} from 'lucide-react';
import { api } from './api';
import { CastStudioModal } from './components/CastStudioModal';
import { DirectorBenchModal } from './components/DirectorBenchModal';
import { ExperimentLabModal } from './components/ExperimentLabModal';
import { ExportModal, SettingsModal } from './components/ExportAndSettingsModals';
import { InterjectionWorkbench } from './components/InterjectionWorkbench';
import { LexiconModal } from './components/LexiconModal';
import { LiteraryPolishModal } from './components/LiteraryPolishModal';
import { MultiTrackTimeline } from './components/MultiTrackTimeline';
import { ProseConverterView } from './components/ProseConverterView';
import { TableReadDirector } from './components/TableReadDirector';
import type {
  CastProfile,
  ElevenLabsVoiceItem,
  ExportManifest,
  LexiconEntry,
  LoadedChapter,
  ProviderModelItem,
  QwenGpuStatus,
  ReferenceClip,
  ScriptTurn,
  VaultChapterSummary,
} from './types';

type StudioStage = 'workbench' | 'director' | 'timeline';

export default function App() {
  const [chapters, setChapters] = useState<VaultChapterSummary[]>([]);
  const [archivedFrontmatter, setArchivedFrontmatter] = useState<VaultChapterSummary[]>([]);
  const [showArchived, setShowArchived] = useState<boolean>(true);

  const [activeChapter, setActiveChapter] = useState<LoadedChapter | null>(null);
  const [studioStage, setStudioStage] = useState<StudioStage>('director');
  const [focusTurnIndex, setFocusTurnIndex] = useState<number | null>(null);

  const [scratchMode, setScratchMode] = useState<boolean>(false);
  const [isLoadingChapter, setIsLoadingChapter] = useState<boolean>(false);
  const [isConverting, setIsConverting] = useState<boolean>(false);
  const [isBatchRendering, setIsBatchRendering] = useState<boolean>(false);

  const [castProfiles, setCastProfiles] = useState<CastProfile[]>([]);
  const [castRevision, setCastRevision] = useState<number>(0);
  const [clipBank, setClipBank] = useState<Record<string, ReferenceClip[]>>({});
  const [providersConfigured, setProvidersConfigured] = useState<Record<string, boolean>>({});
  const [qwenGpu, setQwenGpu] = useState<QwenGpuStatus | undefined>(undefined);
  const [kokoroVoices, setKokoroVoices] = useState<string[]>([]);
  const [geminiVoices, setGeminiVoices] = useState<string[]>([]);
  const [openaiVoices, setOpenaiVoices] = useState<string[]>([]);
  const [elevenlabsVoices, setElevenlabsVoices] = useState<ElevenLabsVoiceItem[]>([]);
  const [modelCatalogs, setModelCatalogs] = useState<Record<string, ProviderModelItem[]>>({});
  const [lexiconEntries, setLexiconEntries] = useState<LexiconEntry[]>([]);

  const [castOpen, setCastOpen] = useState<boolean>(false);
  const [castInitialTab, setCastInitialTab] = useState<'cast' | 'auditions' | 'shootout'>('cast');
  const [lexiconOpen, setLexiconOpen] = useState<boolean>(false);
  const [expLabOpen, setExpLabOpen] = useState<boolean>(false);
  const [directorBenchOpen, setDirectorBenchOpen] = useState<boolean>(false);
  const [polishOpen, setPolishOpen] = useState<boolean>(false);
  const [exportOpen, setExportOpen] = useState<boolean>(false);
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [lastExport, setLastExport] = useState<ExportManifest | null>(null);
  const [isExporting, setIsExporting] = useState<boolean>(false);

  const [toast, setToast] = useState<string | null>(null);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => {
      setToast((curr) => (curr === msg ? null : curr));
    }, 4400);
  }, []);

  const refreshCastAndLexicon = useCallback(async () => {
    const [castRes, lexRes] = await Promise.all([api.listCast(), api.getLexicon()]);
    setCastProfiles(castRes.profiles);
    setClipBank(castRes.clip_bank || {});
    setProvidersConfigured(castRes.providers_configured || {});
    setQwenGpu(castRes.qwen_gpu);
    setKokoroVoices(castRes.kokoro_voices);
    setGeminiVoices(castRes.gemini_voices);
    setOpenaiVoices(castRes.openai_voices);
    setElevenlabsVoices(castRes.elevenlabs_voices || []);
    setModelCatalogs(castRes.model_catalogs || {});
    setLexiconEntries(lexRes.entries);
  }, []);

  const refreshVaultList = useCallback(async () => {
    const res = await api.listChapters();
    setChapters(res.chapters);
    setArchivedFrontmatter(res.archived_frontmatter);
    return res.chapters;
  }, []);

  const openChapter = useCallback(
    async (relPath: string, scratch = scratchMode) => {
      setIsLoadingChapter(true);
      setLastExport(null);
      try {
        const loaded = await api.loadChapter(relPath, scratch);
        setActiveChapter(loaded);
      } catch (err) {
        notify(`Load failed: ${(err as Error).message}`);
      } finally {
        setIsLoadingChapter(false);
      }
    },
    [notify, scratchMode]
  );

  useEffect(() => {
    void (async () => {
      await refreshCastAndLexicon();
      const list = await refreshVaultList();
      if (list.length > 0) {
        const ch1 = list.find((c) => c.filename.startsWith('01 ')) || list[0];
        await openChapter(ch1.rel_path, false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleToggleTheme = () => {
    const current = document.documentElement.getAttribute('data-theme');
    const effective =
      current || (window.matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
    const next = effective === 'light' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', next);
  };

  const totalClipsCount = Object.values(clipBank).reduce((acc, arr) => acc + arr.length, 0);

  return (
    <div className="studio-shell">
      {/* Left Obsidian Vault Navigator */}
      <aside className="vault-sidebar" aria-label="Obsidian Vault Chapters">
        <div className="brand-header">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h1 className="brand-title">YTSS Table-Read</h1>
            <button
              type="button"
              className="btn btn-sm"
              onClick={handleToggleTheme}
              title="Toggle Parchment / Obsidian Ink color scheme"
              aria-label="Toggle color scheme"
            >
              <SunMoon size={14} />
            </button>
          </div>
          <p className="brand-subtitle">Book One: The Absolved · Full-Cast Studio v2</p>
          {qwenGpu?.available && (
            <div className="gpu-status-pill">
              <Cpu size={11} />
              <span>
                {qwenGpu.device_name.replace('NVIDIA GeForce ', '')} · {totalClipsCount} Vocal Clips
              </span>
            </div>
          )}
        </div>

        <div className="sidebar-toolbar">
          <button
            id="btn-open-cast"
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setCastInitialTab('cast');
              setCastOpen(true);
            }}
          >
            <Users size={13} /> Cast ({castProfiles.length})
          </button>
          <button id="btn-open-lexicon" type="button" className="btn btn-sm" onClick={() => setLexiconOpen(true)}>
            <BookOpen size={13} /> Lexicon ({lexiconEntries.length})
          </button>
          <button
            id="btn-open-shootout"
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setCastInitialTab('shootout');
              setCastOpen(true);
            }}
          >
            <Mic2 size={13} /> Shootout
          </button>
          <button
            id="btn-open-director-bench"
            type="button"
            className="btn btn-sm btn-primary"
            onClick={() => setDirectorBenchOpen(true)}
            title="Open Phase 2 Scoped Director's Script, Exception-First QC Queue & Telemetry"
          >
            <Clapperboard size={13} /> Director
          </button>
          <button
            id="btn-open-literary-polish"
            type="button"
            className="btn btn-sm"
            onClick={() => setPolishOpen(true)}
            disabled={!activeChapter?.turns || activeChapter.turns.length === 0}
            title="Open Non-Destructive Frontier LLM Literary Clarity & Anti-Repetition Workbench"
          >
            <Feather size={13} /> Polish
          </button>
          <button
            id="btn-open-exp-lab"
            type="button"
            className="btn btn-sm"
            onClick={() => setExpLabOpen(true)}
            title="Open Phase 1 Blinded Affective Audition Queue & Calibrated Metrics"
          >
            <FlaskConical size={13} /> Exp Lab
          </button>
          <button id="btn-open-settings" type="button" className="btn btn-sm" onClick={() => setSettingsOpen(true)}>
            <Settings size={13} /> Settings
          </button>
        </div>

        <div className="chapter-list">
          {chapters.map((ch) => {
            const isActive = activeChapter?.rel_path === ch.rel_path || activeChapter?.filename === ch.filename;
            return (
              <button
                key={ch.rel_path}
                type="button"
                className={`chapter-item ${isActive ? 'is-active' : ''}`}
                onClick={() => void openChapter(ch.rel_path)}
              >
                <div className="chapter-item-top">
                  <span className="chapter-item-name">{ch.filename.replace(/\.md$/i, '')}</span>
                  <span className={`kind-tag ${ch.kind === 'prose' ? 'is-prose' : 'is-script'}`}>{ch.kind}</span>
                </div>
                <div className="chapter-item-meta">
                  <span>{ch.pov ? `POV: ${ch.pov.split(';')[0]}` : ch.status}</span>
                  <span>
                    {ch.kind === 'prose'
                      ? `${ch.words}w`
                      : `${ch.rendered_count}/${ch.turn_count} takes`}
                  </span>
                </div>
              </button>
            );
          })}

          {archivedFrontmatter.length > 0 && (
            <div style={{ marginTop: 10, borderTop: '1px solid var(--border-hairline)', paddingTop: 8 }}>
              <button
                type="button"
                className="btn btn-sm"
                style={{ width: '100%', justifyContent: 'flex-start', background: 'transparent', border: 0 }}
                onClick={() => setShowArchived((v) => !v)}
              >
                {showArchived ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                <span>Front Matter &amp; Prelude ({archivedFrontmatter.length})</span>
              </button>
              {showArchived &&
                archivedFrontmatter.map((ch) => {
                  const isActive = activeChapter?.rel_path === ch.rel_path || activeChapter?.filename === ch.filename;
                  return (
                    <button
                      key={ch.rel_path}
                      type="button"
                      className={`chapter-item ${isActive ? 'is-active' : ''}`}
                      onClick={() => void openChapter(ch.rel_path)}
                    >
                      <div className="chapter-item-top">
                        <span className="chapter-item-name">{ch.filename.replace(/\.md$/i, '')}</span>
                        <span className="kind-tag is-script">
                          {ch.rendered_count}/{ch.turn_count}
                        </span>
                      </div>
                    </button>
                  );
                })}
            </div>
          )}
        </div>
      </aside>

      {/* Main 3-Stage Studio Workspace */}
      <main className="studio-main">
        {/* Studio Stage Navigation Ribbon (shown whenever a script/webvtt chapter is open) */}
        {!isLoadingChapter && activeChapter && activeChapter.kind !== 'prose' && (
          <nav className="stage-ribbon" aria-label="Studio production stages">
            <div className="stage-tabs">
              <button
                id="tab-stage-workbench"
                type="button"
                className={`stage-tab ${studioStage === 'workbench' ? 'is-active' : ''}`}
                onClick={() => setStudioStage('workbench')}
              >
                <Feather size={14} />
                <span>1.5 Interjection-Stripping Workbench</span>
                <span className="stage-badge">{activeChapter.ledger?.items.length ?? 0}</span>
              </button>

              <button
                id="tab-stage-director"
                type="button"
                className={`stage-tab ${studioStage === 'director' ? 'is-active' : ''}`}
                onClick={() => setStudioStage('director')}
              >
                <ListMusic size={14} />
                <span>2. Script &amp; Voice Director</span>
                <span className="stage-badge">
                  {activeChapter.rendered_count ?? 0}/{activeChapter.turn_count ?? 0}
                </span>
              </button>

              <button
                id="tab-stage-timeline"
                type="button"
                className={`stage-tab ${studioStage === 'timeline' ? 'is-active' : ''}`}
                onClick={() => setStudioStage('timeline')}
              >
                <Sliders size={14} />
                <span>3. Multi-Track Timeline DAW</span>
                <span className="stage-badge">{activeChapter.timeline?.clips.length ?? 0} clips</span>
              </button>
            </div>

            <div style={{ fontSize: '0.74rem', fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>
              {activeChapter.filename}
            </div>
          </nav>
        )}

        {isLoadingChapter && (
          <div style={{ padding: 48, textAlign: 'center', color: 'var(--text-muted)' }}>
            Loading Obsidian note &amp; studio timeline…
          </div>
        )}

        {!isLoadingChapter && activeChapter?.kind === 'prose' && (
          <ProseConverterView
            chapter={activeChapter}
            isConverting={isConverting}
            onConvert={async (opts) => {
              setIsConverting(true);
              try {
                const converted = await api.convertProse({
                  rel_path: activeChapter.rel_path,
                  llm_backend: opts.llm_backend,
                  trim_bare_attributions: opts.trim_bare_attributions,
                  save_to_vault: opts.save_to_vault,
                  scratch_mode: scratchMode,
                });
                setActiveChapter(converted);
                setStudioStage('workbench');
                await refreshVaultList();
                notify(`Adapted ${converted.turn_count} ear-first turns (${converted.engine_used})`);
              } catch (err) {
                notify(`Adaptation failed: ${(err as Error).message}`);
              } finally {
                setIsConverting(false);
              }
            }}
          />
        )}

        {!isLoadingChapter && activeChapter && activeChapter.kind !== 'prose' && studioStage === 'workbench' && (
          <InterjectionWorkbench
            chapter={activeChapter}
            onApplyDecision={async ({ item_id, action, edited_narrator_text, folded_style_cue, save_to_vault }) => {
              if (!activeChapter.turns) return;
              try {
                const updated = await api.applyLedgerDecision({
                  filename: activeChapter.filename,
                  frontmatter: activeChapter.frontmatter,
                  turns: activeChapter.turns,
                  item_id,
                  action,
                  edited_narrator_text,
                  folded_style_cue,
                  save_to_vault,
                  scratch_mode: scratchMode,
                });
                setActiveChapter(updated);
                if (save_to_vault) {
                  await refreshVaultList();
                }
                notify(`Applied '${action}' to interjection (${updated.turn_count} turns)`);
              } catch (err) {
                notify(`Ledger update error: ${(err as Error).message}`);
              }
            }}
            onJumpToTurn={(turnIdx) => {
              setFocusTurnIndex(turnIdx);
              setStudioStage('director');
            }}
          />
        )}

        {!isLoadingChapter && activeChapter && activeChapter.kind !== 'prose' && studioStage === 'director' && (
          <TableReadDirector
            chapter={activeChapter}
            castProfiles={castProfiles}
            clipBank={clipBank}
            providersConfigured={providersConfigured}
            geminiVoices={geminiVoices}
            kokoroVoices={kokoroVoices}
            openaiVoices={openaiVoices}
            elevenlabsVoices={elevenlabsVoices}
            castRevision={castRevision}
            scratchMode={scratchMode}
            isBatchRendering={isBatchRendering}
            focusTurnIndex={focusTurnIndex}
            onToggleScratchMode={(nextScratch) => {
              setScratchMode(nextScratch);
              void openChapter(activeChapter.rel_path, nextScratch);
            }}
            onRenderTurn={async (turn, spinCount, forceNew, overrideProvider, overrideVoiceId) => {
              try {
                const res = await api.renderTurn({
                  filename: activeChapter.filename,
                  speaker: turn.canonical_speaker || turn.speaker,
                  clean_text: turn.clean_text,
                  spoken_with_tags: turn.spoken_with_tags,
                  style: turn.style,
                  content_hash: turn.content_hash,
                  preferred_clip_id: turn.preferred_clip_id,
                  override_provider: overrideProvider,
                  override_voice_id: overrideVoiceId,
                  scratch_mode: scratchMode,
                  spin_count: spinCount,
                  force_new: forceNew,
                });
                // Also sync timeline so newly rendered snippet immediately appears in Stage 3 DAW!
                const tlRes = await api.syncTimeline(activeChapter.rel_path, scratchMode, false);
                setActiveChapter((prev) => {
                  if (!prev || !prev.turns) return prev;
                  const updatedTurns = prev.turns.map((t) =>
                    t.index === turn.index ? { ...t, active_take: res.active_take, takes: res.takes } : t
                  );
                  const rendered = updatedTurns.filter((t) => Boolean(t.active_take)).length;
                  const dur = updatedTurns.reduce(
                    (acc, t) =>
                      t.active_take
                        ? acc + t.active_take.duration_sec + Math.max(-0.3, (t.post_pause_ms ?? 420) / 1000)
                        : acc,
                    0
                  );
                  return {
                    ...prev,
                    turns: updatedTurns,
                    rendered_count: rendered,
                    estimated_duration_sec: Number(dur.toFixed(2)),
                    timeline: tlRes.timeline,
                  };
                });
                notify(
                  spinCount > 1
                    ? `Spun 3 alternative takes for ${turn.canonical_speaker}`
                    : `Rendered ${turn.canonical_speaker} via ${res.active_take.provider} (${res.active_take.duration_sec}s)`
                );
                return res.active_take;
              } catch (err) {
                notify(`Synthesis error: ${(err as Error).message}`);
                return null;
              }
            }}
            onDeleteTake={async (turn, takeKey) => {
              try {
                const res = await api.deleteTake({
                  filename: activeChapter.filename,
                  content_hash: turn.content_hash,
                  take_key: takeKey,
                });
                const tlRes = await api.syncTimeline(activeChapter.rel_path, scratchMode, false);
                setActiveChapter((prev) => {
                  if (!prev || !prev.turns) return prev;
                  const updatedTurns = prev.turns.map((t) =>
                    t.index === turn.index ? { ...t, active_take: res.active_take, takes: res.takes } : t
                  );
                  const rendered = updatedTurns.filter((t) => Boolean(t.active_take)).length;
                  return {
                    ...prev,
                    turns: updatedTurns,
                    rendered_count: rendered,
                    timeline: tlRes.timeline,
                  };
                });
                notify('Removed take from line history');
              } catch (err) {
                notify(`Delete take error: ${(err as Error).message}`);
              }
            }}
            onSetCharacterDefaultEngine={async (profileId, provider, voiceId) => {
              const targetProf = castProfiles.find((p) => p.id === profileId);
              if (!targetProf) return;
              try {
                const mvPatch: Partial<CastProfile['master_voice']> = { provider };
                if (voiceId) {
                  if (provider === 'gemini_tts') mvPatch.gemini_voice = voiceId;
                  else if (provider === 'elevenlabs_tts') mvPatch.elevenlabs_voice_id = voiceId;
                  else if (provider === 'local_kokoro') mvPatch.voice_id = voiceId;
                  else if (provider === 'openai_tts') mvPatch.openai_voice = voiceId;
                }
                await api.updateCast(profileId, {
                  master_voice: { ...targetProf.master_voice, ...mvPatch },
                });
                await refreshCastAndLexicon();
                setCastRevision((r) => r + 1);
                notify(
                  `Locked ${provider}${voiceId ? ` (${voiceId})` : ''} as default for ${targetProf.display_name}`
                );
              } catch (err) {
                notify(`Update cast error: ${(err as Error).message}`);
              }
            }}
            onRenderBatch={async (startIndex, count) => {
              setIsBatchRendering(true);
              try {
                const updated = await api.renderBatch({
                  rel_path: activeChapter.rel_path,
                  start_index: startIndex,
                  count,
                  scratch_mode: scratchMode,
                });
                setActiveChapter(updated);
                await refreshVaultList();
                notify(
                  `Batch complete: ${updated.batch_summary.newly_rendered} newly synthesized, ${updated.batch_summary.cache_hits} cached`
                );
              } catch (err) {
                notify(`Batch error: ${(err as Error).message}`);
              } finally {
                setIsBatchRendering(false);
              }
            }}
            onUpdateTurnLocal={(idx, patch) => {
              setActiveChapter((prev) => {
                if (!prev || !prev.turns) return prev;
                const nextTurns: ScriptTurn[] = prev.turns.map((t) => (t.index === idx ? { ...t, ...patch } : t));
                return { ...prev, turns: nextTurns };
              });
            }}
            onPersistTurnOverride={async (turn, patch) => {
              await api.saveTurnOverride({
                filename: activeChapter.filename,
                content_hash: turn.content_hash,
                ...patch,
              });
              if ('preferred_clip_id' in patch) {
                notify('Reference sample updated — click "+ Take" to render with this vocal clip');
              } else if ('bus' in patch) {
                notify(`Routed line #${turn.index + 1} to ${String(patch.bus)} track for Stage 3 / Master Mix`);
              }
            }}
            onMutateTurns={async (op, turnIndex) => {
              if (!activeChapter.turns) return;
              const mutated = await api.mutateTurns({
                filename: activeChapter.filename,
                frontmatter: activeChapter.frontmatter,
                turns: activeChapter.turns,
                operation: op,
                turn_index: turnIndex,
                scratch_mode: scratchMode,
              });
              setActiveChapter(mutated);
              notify(`Updated script turns (${op.replace('_', ' ')})`);
            }}
            onSaveScriptToVault={async () => {
              if (!activeChapter.turns) return;
              const saved = await api.saveScript({
                filename: activeChapter.filename,
                frontmatter: activeChapter.frontmatter,
                turns: activeChapter.turns,
                scratch_mode: scratchMode,
              });
              setActiveChapter(saved);
              await refreshVaultList();
              notify(`Saved script markdown to ${saved.rel_path}`);
            }}
            onOpenExport={() => setExportOpen(true)}
          />
        )}

        {!isLoadingChapter &&
          activeChapter &&
          activeChapter.kind !== 'prose' &&
          studioStage === 'timeline' &&
          activeChapter.timeline && (
            <MultiTrackTimeline
              timeline={activeChapter.timeline}
              assets={activeChapter.chapter_assets}
              onSaveTimeline={async (nextTl) => {
                const res = await api.saveTimeline(activeChapter.filename, nextTl);
                setActiveChapter((prev) => (prev ? { ...prev, timeline: res.timeline } : prev));
              }}
              onRepackFromScript={async () => {
                const res = await api.syncTimeline(activeChapter.rel_path, scratchMode, true);
                setActiveChapter((prev) => (prev ? { ...prev, timeline: res.timeline } : prev));
                notify('Re-packed dialogue clip timing from script gap/overlap settings');
              }}
              onAddSceneAsset={async (asset, trackId, startSec) => {
                const res = await api.addTimelineAsset({
                  filename: activeChapter.filename,
                  asset,
                  track_id: trackId,
                  start_sec: startSec,
                });
                setActiveChapter((prev) => (prev ? { ...prev, timeline: res.timeline } : prev));
                notify(`Placed '${asset.label}' onto ${trackId} track at ${startSec.toFixed(1)}s`);
              }}
              onJumpToTurn={(turnIdx) => {
                setFocusTurnIndex(turnIdx);
                setStudioStage('director');
              }}
              onOpenExport={() => setExportOpen(true)}
              onNotify={notify}
            />
          )}
      </main>

      <CastStudioModal
        open={castOpen}
        onClose={() => setCastOpen(false)}
        profiles={castProfiles}
        clipBank={clipBank}
        providersConfigured={providersConfigured}
        qwenGpu={qwenGpu}
        kokoroVoices={kokoroVoices}
        geminiVoices={geminiVoices}
        openaiVoices={openaiVoices}
        elevenlabsVoices={elevenlabsVoices}
        modelCatalogs={modelCatalogs}
        initialTab={castInitialTab}
        onProfilesChanged={async () => {
          await refreshCastAndLexicon();
          setCastRevision((r) => r + 1);
          if (activeChapter?.rel_path) {
            const reloaded = await api.loadChapter(activeChapter.rel_path, scratchMode);
            setActiveChapter(reloaded);
          }
        }}
        onNotify={notify}
      />

      <LexiconModal
        open={lexiconOpen}
        onClose={() => setLexiconOpen(false)}
        entries={lexiconEntries}
        onEntriesChanged={setLexiconEntries}
        onNotify={notify}
      />

      <ExperimentLabModal
        open={expLabOpen}
        onClose={() => setExpLabOpen(false)}
        onNotify={notify}
      />

      <DirectorBenchModal
        open={directorBenchOpen}
        onClose={() => setDirectorBenchOpen(false)}
        onNotify={notify}
      />

      <LiteraryPolishModal
        open={polishOpen}
        onClose={() => setPolishOpen(false)}
        chapterTitle={activeChapter?.title || activeChapter?.filename || 'Chapter'}
        turns={activeChapter?.turns || []}
        onApplyTurnEdit={(turnIndex, newText) => {
          setActiveChapter((prev) => {
            if (!prev || !prev.turns) return prev;
            const nextTurns = prev.turns.map((t) =>
              t.index === turnIndex ? { ...t, clean_text: newText, spoken_with_tags: newText } : t
            );
            return { ...prev, turns: nextTurns };
          });
        }}
        onJumpToTurn={(turnIdx) => {
          setFocusTurnIndex(turnIdx);
          setStudioStage('director');
        }}
        onNotify={notify}
      />

      <ExportModal
        open={exportOpen}
        onClose={() => setExportOpen(false)}
        manifest={lastExport}
        isExporting={isExporting}
        onRunExport={async () => {
          if (!activeChapter) return;
          setIsExporting(true);
          try {
            const res = await api.exportChapter(activeChapter.rel_path, scratchMode, activeChapter.timeline);
            setLastExport(res.manifest);
            notify(`Bounced Master Mix + ${res.manifest.bandlab_stem_count} stems + Audacity .lof`);
          } catch (err) {
            notify(`Export error: ${(err as Error).message}`);
          } finally {
            setIsExporting(false);
          }
        }}
      />

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={async () => {
          await refreshCastAndLexicon();
          await refreshVaultList();
        }}
        onNotify={notify}
      />

      {toast && (
        <div className="status-toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  );
}

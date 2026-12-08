import { useCallback, useEffect, useState } from 'react';
import { BookOpen, ChevronDown, ChevronRight, Mic2, Settings, SunMoon, Users } from 'lucide-react';
import { api } from './api';
import { CastStudioModal } from './components/CastStudioModal';
import { ExportModal, SettingsModal } from './components/ExportAndSettingsModals';
import { LexiconModal } from './components/LexiconModal';
import { ProseConverterView } from './components/ProseConverterView';
import { TableReadDirector } from './components/TableReadDirector';
import type {
  CastProfile,
  ExportManifest,
  LexiconEntry,
  LoadedChapter,
  ScriptTurn,
  VaultChapterSummary,
} from './types';

export default function App() {
  const [chapters, setChapters] = useState<VaultChapterSummary[]>([]);
  const [archivedFrontmatter, setArchivedFrontmatter] = useState<VaultChapterSummary[]>([]);
  const [showArchived, setShowArchived] = useState<boolean>(false);

  const [activeChapter, setActiveChapter] = useState<LoadedChapter | null>(null);
  const [scratchMode, setScratchMode] = useState<boolean>(false);
  const [isLoadingChapter, setIsLoadingChapter] = useState<boolean>(false);
  const [isConverting, setIsConverting] = useState<boolean>(false);
  const [isBatchRendering, setIsBatchRendering] = useState<boolean>(false);

  const [castProfiles, setCastProfiles] = useState<CastProfile[]>([]);
  const [kokoroVoices, setKokoroVoices] = useState<string[]>([]);
  const [geminiVoices, setGeminiVoices] = useState<string[]>([]);
  const [openaiVoices, setOpenaiVoices] = useState<string[]>([]);
  const [lexiconEntries, setLexiconEntries] = useState<LexiconEntry[]>([]);

  const [castOpen, setCastOpen] = useState<boolean>(false);
  const [lexiconOpen, setLexiconOpen] = useState<boolean>(false);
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
    setKokoroVoices(castRes.kokoro_voices);
    setGeminiVoices(castRes.gemini_voices);
    setOpenaiVoices(castRes.openai_voices);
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
    const next = current === 'light' ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', next);
  };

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
          <p className="brand-subtitle">Book One: The Absolved · Full-Cast Studio</p>
        </div>

        <div className="sidebar-toolbar">
          <button id="btn-open-cast" type="button" className="btn btn-sm" onClick={() => setCastOpen(true)}>
            <Users size={13} /> Cast ({castProfiles.length})
          </button>
          <button id="btn-open-lexicon" type="button" className="btn btn-sm" onClick={() => setLexiconOpen(true)}>
            <BookOpen size={13} /> Lexicon ({lexiconEntries.length})
          </button>
          <button
            id="btn-open-shootout"
            type="button"
            className="btn btn-sm"
            onClick={() => setCastOpen(true)}
            style={{ gridColumn: 'span 1' }}
          >
            <Mic2 size={13} /> Shootout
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
                <span>Recorded Front Matter ({archivedFrontmatter.length} skipped)</span>
              </button>
              {showArchived &&
                archivedFrontmatter.map((ch) => (
                  <button
                    key={ch.rel_path}
                    type="button"
                    className="chapter-item"
                    style={{ opacity: 0.72 }}
                    onClick={() => void openChapter(ch.rel_path)}
                  >
                    <div className="chapter-item-top">
                      <span className="chapter-item-name">{ch.filename.replace(/\.md$/i, '')}</span>
                      <span className="kind-tag">done</span>
                    </div>
                  </button>
                ))}
            </div>
          )}
        </div>
      </aside>

      {/* Main Director / Prose Adaptation Stage */}
      <main className="studio-main">
        {isLoadingChapter && (
          <div style={{ padding: 48, textAlign: 'center', color: 'var(--text-muted)' }}>
            Loading Obsidian note…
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

        {!isLoadingChapter && activeChapter && activeChapter.kind !== 'prose' && (
          <TableReadDirector
            chapter={activeChapter}
            castProfiles={castProfiles}
            scratchMode={scratchMode}
            isBatchRendering={isBatchRendering}
            onToggleScratchMode={(nextScratch) => {
              setScratchMode(nextScratch);
              void openChapter(activeChapter.rel_path, nextScratch);
            }}
            onRenderTurn={async (turn, spinCount, forceNew) => {
              try {
                const res = await api.renderTurn({
                  filename: activeChapter.filename,
                  speaker: turn.canonical_speaker || turn.speaker,
                  clean_text: turn.clean_text,
                  spoken_with_tags: turn.spoken_with_tags,
                  style: turn.style,
                  content_hash: turn.content_hash,
                  scratch_mode: scratchMode,
                  spin_count: spinCount,
                  force_new: forceNew,
                });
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
                  };
                });
                notify(
                  spinCount > 1
                    ? `Spun 3 alternative takes for ${turn.canonical_speaker}`
                    : `Rendered ${turn.canonical_speaker} (${res.active_take.lufs} LUFS)`
                );
              } catch (err) {
                notify(`Synthesis error: ${(err as Error).message}`);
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
      </main>

      <CastStudioModal
        open={castOpen}
        onClose={() => setCastOpen(false)}
        profiles={castProfiles}
        kokoroVoices={kokoroVoices}
        geminiVoices={geminiVoices}
        openaiVoices={openaiVoices}
        onProfilesChanged={refreshCastAndLexicon}
        onNotify={notify}
      />

      <LexiconModal
        open={lexiconOpen}
        onClose={() => setLexiconOpen(false)}
        entries={lexiconEntries}
        onEntriesChanged={setLexiconEntries}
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
            const res = await api.exportChapter(activeChapter.rel_path, scratchMode);
            setLastExport(res.manifest);
            notify(`Exported ${res.manifest.bandlab_stem_count} BandLab stems + Audacity .lof to MEDIA_PATH`);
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

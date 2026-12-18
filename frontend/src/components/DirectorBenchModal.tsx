import { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clapperboard,
  Clock,
  Play,
  RefreshCw,
  Sliders,
  Volume2,
} from 'lucide-react';
import { api } from '../api';
import type {
  DirectorScriptDoc,
  DirectorUtterance,
  RoutingPolicyConfig,
} from '../types';
import { ModalDialog } from './ModalDialog';

interface DirectorBenchModalProps {
  open: boolean;
  onClose: () => void;
  onNotify: (msg: string) => void;
}

export function DirectorBenchModal({ open, onClose, onNotify }: DirectorBenchModalProps) {
  const [tab, setTab] = useState<'exceptions' | 'all' | 'routing'>('exceptions');
  const [loading, setLoading] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [scriptsList, setScriptsList] = useState<
    Array<{
      slug: string;
      title: string;
      utterance_count: number;
      rendered_count: number;
      open_gate1_flags: number;
      open_gate2_qc_flags: number;
      audio_duration_sec: number;
      master_mp3_url: string;
    }>
  >([]);
  const [selectedSlug, setSelectedSlug] = useState<string>('');
  const [doc, setDoc] = useState<DirectorScriptDoc | null>(null);
  const [policy, setPolicy] = useState<RoutingPolicyConfig | null>(null);
  const [prototypesByChar, setPrototypesByChar] = useState<
    Record<string, Array<{ prototype_id: string; label: string }>>
  >({});

  const [busyId, setBusyId] = useState<string | null>(null);
  const [rebouncing, setRebouncing] = useState<boolean>(false);
  const [playingKey, setPlayingKey] = useState<string | null>(null);

  // Idle-aware active human editing telemetry tracker
  const lastActivityMsRef = useRef<number>(Date.now());
  const pendingSecRef = useRef<number>(0);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const seqTimerRef = useRef<number | null>(null);

  const markActivity = useCallback(() => {
    lastActivityMsRef.current = Date.now();
  }, []);

  const stopAudio = useCallback(() => {
    if (seqTimerRef.current !== null) {
      window.clearTimeout(seqTimerRef.current);
      seqTimerRef.current = null;
    }
    if (audioRef.current) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
    }
    setPlayingKey(null);
  }, []);

  const loadBenchmark = useCallback(
    async (targetSlug?: string) => {
      markActivity();
      stopAudio();
      setLoading(true);
      setLoadError(null);
      try {
        const [listRes, polRes, protoRes] = await Promise.all([
          api.listDirectorScripts(),
          api.getRoutingPolicy(),
          api.getAffectPrototypes(),
        ]);
        setPolicy(polRes.policy);
        setPrototypesByChar(protoRes.by_character || {});
        const scripts = listRes.scripts || [];
        setScriptsList(scripts);
        if (scripts.length > 0) {
          const chosen =
            (targetSlug && scripts.find((s) => s.slug === targetSlug)) ||
            (selectedSlug && scripts.find((s) => s.slug === selectedSlug)) ||
            scripts[0];
          setSelectedSlug(chosen.slug);
          const loaded = await api.getDirectorScript(chosen.slug);
          setDoc(loaded);
        } else {
          setDoc(null);
        }
      } catch (err) {
        const msg = (err as Error).message || String(err);
        setLoadError(msg);
        onNotify(`Director's Script load error: ${msg}`);
      } finally {
        setLoading(false);
      }
    },
    [markActivity, onNotify, selectedSlug, stopAudio]
  );

  useEffect(() => {
    if (!open) {
      stopAudio();
      return;
    }
    void loadBenchmark();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // Tick idle-aware active editing timer every 5 seconds (only counts if user interacted within last 30s)
  useEffect(() => {
    if (!open || !doc?.slug) return;
    const slug = doc.slug;
    const iv = window.setInterval(() => {
      if (Date.now() - lastActivityMsRef.current < 30000) {
        pendingSecRef.current += 5;
        if (pendingSecRef.current >= 10) {
          const toSend = pendingSecRef.current;
          pendingSecRef.current = 0;
          void api.recordDirectorTelemetry(slug, toSend).then((res) => {
            setDoc((prev) => (prev ? { ...prev, telemetry: res.telemetry } : prev));
          });
        }
      }
    }, 5000);
    return () => {
      window.clearInterval(iv);
      if (pendingSecRef.current > 0) {
        const leftover = pendingSecRef.current;
        pendingSecRef.current = 0;
        void api.recordDirectorTelemetry(slug, leftover);
      }
    };
  }, [open, doc?.slug]);

  const playSingleUrl = (key: string, url: string) => {
    markActivity();
    if (playingKey === key) {
      stopAudio();
      return;
    }
    stopAudio();
    if (!audioRef.current) {
      audioRef.current = new Audio();
    }
    audioRef.current.onended = () => setPlayingKey(null);
    audioRef.current.src = url;
    setPlayingKey(key);
    void audioRef.current.play().catch(() => setPlayingKey(null));
  };

  const playInSurroundingContext = (uttIdx: number) => {
    if (!doc) return;
    markActivity();
    const key = `ctx_${uttIdx}`;
    if (playingKey === key) {
      stopAudio();
      return;
    }
    stopAudio();
    const slice = [doc.utterances[uttIdx - 1], doc.utterances[uttIdx], doc.utterances[uttIdx + 1]].filter(
      (u): u is DirectorUtterance => Boolean(u?.active_take)
    );
    if (slice.length === 0) return;

    if (!audioRef.current) {
      audioRef.current = new Audio();
    }
    setPlayingKey(key);

    let step = 0;
    const playStep = () => {
      if (step >= slice.length || !audioRef.current) {
        setPlayingKey(null);
        return;
      }
      const cur = slice[step];
      step += 1;
      audioRef.current.src = `/api/media/cache/${cur.active_take!.wav_filename}`;
      audioRef.current.onended = () => {
        const gap = Math.max(120, cur.intended_expression.deterministic.post_pause_ms || 400);
        seqTimerRef.current = window.setTimeout(playStep, gap);
      };
      void audioRef.current.play().catch(() => setPlayingKey(null));
    };
    playStep();
  };

  const handlePatchUtterance = async (utt: DirectorUtterance, patch: Record<string, unknown>, msg?: string) => {
    if (!doc) return;
    markActivity();
    setBusyId(utt.utterance_id);
    try {
      const res = await api.updateDirectorUtterance(doc.slug, utt.utterance_id, patch);
      setDoc((prev) =>
        prev
          ? {
              ...prev,
              telemetry: res.telemetry,
              utterances: prev.utterances.map((u) =>
                u.utterance_id === utt.utterance_id ? res.utterance : u
              ),
            }
          : prev
      );
      if (msg) onNotify(msg);
    } catch (err) {
      onNotify(`Update failed: ${(err as Error).message}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleRegenerateUtterance = async (utt: DirectorUtterance, payload: Record<string, unknown>) => {
    if (!doc) return;
    markActivity();
    setBusyId(utt.utterance_id);
    try {
      const res = await api.regenerateDirectorUtterance(doc.slug, utt.utterance_id, payload);
      setDoc((prev) =>
        prev
          ? {
              ...prev,
              telemetry: res.telemetry,
              utterances: prev.utterances.map((u) =>
                u.utterance_id === utt.utterance_id ? res.utterance : u
              ),
            }
          : prev
      );
      if (res.utterance.active_take) {
        playSingleUrl(
          `take_${res.utterance.utterance_id}`,
          `/api/media/cache/${res.utterance.active_take.wav_filename}`
        );
      }
      onNotify(`Regenerated #${utt.index + 1} (${res.utterance.active_take?.label || 'updated'})`);
    } catch (err) {
      onNotify(`Regenerate failed: ${(err as Error).message}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleRebounce = async () => {
    if (!doc) return;
    markActivity();
    setRebouncing(true);
    try {
      const res = await api.rebounceDirectorScript(doc.slug);
      setDoc(res.script);
      onNotify(`Re-bounced ${res.script.audio_duration_sec}s Master Mix!`);
    } catch (err) {
      onNotify(`Re-bounce error: ${(err as Error).message}`);
    } finally {
      setRebouncing(false);
    }
  };

  const utterances = doc?.utterances || [];
  const openExceptions = utterances.filter(
    (u) => (u.gate1_flag && !u.gate1_resolved) || (u.qc_flags.length > 0 && !u.qc_resolved)
  );
  const displayedUtterances = tab === 'exceptions' ? openExceptions : utterances;
  const tel = doc?.telemetry;

  return (
    <ModalDialog
      open={open}
      title="Phase 2 Director's Script, Exception-First Review & Prospective Telemetry"
      onClose={onClose}
      maxWidth="1220px"
    >
      <div onMouseMove={markActivity} onKeyDown={markActivity} onClick={markActivity}>
        {/* Chapter Selector Bar */}
        {scriptsList.length > 0 && (
          <div
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: 10,
              marginBottom: 10,
              flexWrap: 'wrap',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1 }}>
              <span style={{ fontSize: '0.78rem', fontWeight: 600 }}>Chapter / Run:</span>
              <select
                className="select-input"
                style={{ minWidth: 340, fontSize: '0.8rem' }}
                value={doc?.slug || selectedSlug}
                onChange={(e) => void loadBenchmark(e.target.value)}
              >
                {scriptsList.map((s) => {
                  const openCnt = (s.open_gate1_flags || 0) + (s.open_gate2_qc_flags || 0);
                  const durMin = ((s.audio_duration_sec || 0) / 60).toFixed(1);
                  return (
                    <option key={s.slug} value={s.slug}>
                      {s.title} ({s.rendered_count}/{s.utterance_count} takes · {durMin}m · {openCnt} open flags)
                    </option>
                  );
                })}
              </select>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => void loadBenchmark(doc?.slug || selectedSlug)}
              title="Refresh chapter list and live render progress"
            >
              <RefreshCw size={12} /> Refresh List
            </button>
          </div>
        )}

        {/* Top Productivity Telemetry & Master Mix Bar */}
        {doc && tel && (
          <div
            style={{
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '10px 14px',
              marginBottom: 12,
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              flexWrap: 'wrap',
              gap: 10,
            }}
          >
            <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: '0.76rem', fontFamily: 'var(--font-mono)' }}>
              <span>
                <Clock size={12} style={{ verticalAlign: 'middle', marginRight: 4, color: 'var(--gold)' }} />
                Active Review: <strong>{(tel.active_human_editing_sec / 60).toFixed(1)}m</strong> /{' '}
                <strong>{(doc.audio_duration_sec / 60).toFixed(1)}m</strong> audio (
                <strong>{tel.editing_min_per_audio_min.toFixed(2)}x</strong> ratio)
              </span>
              <span>
                1st-Pass Accepted:{' '}
                <strong style={{ color: 'var(--gold)' }}>
                  {(tel.first_pass_acceptance_rate * 100).toFixed(1)}%
                </strong>{' '}
                ({tel.first_pass_accepted_count}/{tel.total_utterances})
              </span>
              <span>
                Regens: <strong>{tel.total_regenerations}</strong>
              </span>
              <span>
                QC Confirmed: <strong>{tel.qc_true_positive_count || 0}</strong> · False Positives:{' '}
                <strong>{tel.qc_false_positive_count}</strong> / {tel.gate2_initial_qc_flags}
              </span>
            </div>

            <div style={{ display: 'flex', gap: 8 }}>
              {doc.master_mp3_url && (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => playSingleUrl('master_mix', doc.master_mp3_url)}
                >
                  <Play size={12} />
                  {playingKey === 'master_mix'
                    ? 'Stop Scene Mix'
                    : `Play Full Benchmark Mix (${(doc.audio_duration_sec / 60).toFixed(1)}m)`}
                </button>
              )}
              <button
                type="button"
                className="btn btn-sm"
                disabled={rebouncing}
                onClick={() => void handleRebounce()}
              >
                <RefreshCw size={12} /> {rebouncing ? 'Bouncing…' : 'Re-Bounce Mix'}
              </button>
            </div>
          </div>
        )}

        {/* Mode Switcher */}
        <div
          className="control-row"
          style={{
            justifyContent: 'space-between',
            borderBottom: '1px solid var(--border-hairline)',
            paddingBottom: 10,
            marginBottom: 12,
          }}
        >
          <div className="mode-switch">
            <button
              type="button"
              className={tab === 'exceptions' ? 'is-selected' : ''}
              onClick={() => setTab('exceptions')}
            >
              <AlertTriangle size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              1. Flagged Exceptions Queue ({openExceptions.length} open / {utterances.length} total)
            </button>
            <button
              type="button"
              className={tab === 'all' ? 'is-selected' : ''}
              onClick={() => setTab('all')}
            >
              <Clapperboard size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              2. Full Scoped Director&apos;s Script ({utterances.length})
            </button>
            <button
              type="button"
              className={tab === 'routing' ? 'is-selected' : ''}
              onClick={() => setTab('routing')}
            >
              <Sliders size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
              3. Configurable Routing Policy &amp; Rule Stats
            </button>
          </div>

          {doc && (
            <span style={{ fontSize: '0.72rem', fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>
              LLM: {doc.inference_provenance.llm_model} · Policy: {doc.inference_provenance.routing_policy_version}
            </span>
          )}
        </div>

        {loading && (
          <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
            Loading Phase 2 Director&apos;s Script…
          </div>
        )}

        {!loading && loadError && (
          <div
            style={{
              padding: 24,
              textAlign: 'center',
              background: 'rgba(200, 100, 82, 0.14)',
              border: '1px solid rgba(200, 100, 82, 0.4)',
              borderRadius: 'var(--radius-md)',
              marginBottom: 12,
            }}
          >
            <div style={{ marginBottom: 10, fontWeight: 600 }}>
              Could not load Director&apos;s Script: {loadError}
            </div>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => void loadBenchmark()}>
              <RefreshCw size={12} /> Reload Benchmark
            </button>
          </div>
        )}

        {!loading && !loadError && !doc && (
          <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
            <div style={{ marginBottom: 10 }}>
              No Director&apos;s Script loaded yet. Click Reload Benchmark to fetch the completed run.
            </div>
            <button type="button" className="btn btn-sm btn-primary" onClick={() => void loadBenchmark()}>
              <RefreshCw size={12} /> Reload Benchmark
            </button>
          </div>
        )}

        {/* TAB 1 & 2: Exception Queue or Full Scoped Director's Script */}
        {!loading && doc && (tab === 'exceptions' || tab === 'all') && (
          <div style={{ maxHeight: '64vh', overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10, paddingRight: 4 }}>
            {tab === 'exceptions' && openExceptions.length === 0 && (
              <div
                style={{
                  padding: 32,
                  textAlign: 'center',
                  background: 'var(--bg-surface)',
                  borderRadius: 'var(--radius-md)',
                  border: '1px solid var(--border-hairline)',
                }}
              >
                <CheckCircle2 size={22} style={{ color: 'var(--gold)', marginBottom: 6 }} />
                <div>All Gate 1 editorial &amp; Gate 2 advisory QC exceptions have been reviewed!</div>
              </div>
            )}

            {displayedUtterances.map((utt) => {
              const sceneObj = doc.scenes.find((s) => s.scene_id === utt.scene_id);
              const isBusy = busyId === utt.utterance_id;
              const charProtos = prototypesByChar[utt.character_id] || [];
              const ao = utt.acoustic_observation || {};
              const rp = utt.routing_plan || {};

              return (
                <div
                  key={utt.utterance_id}
                  style={{
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border-hairline)',
                    borderRadius: 'var(--radius-md)',
                    padding: '12px 14px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 8,
                  }}
                >
                  {/* Top Metadata & Scope Provenance Row */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                      <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.72rem', color: 'var(--text-muted)' }}>
                        #{utt.index + 1}
                      </span>
                      <strong style={{ color: utt.speaker_color, fontSize: '0.86rem' }}>{utt.speaker}</strong>
                      <span className="bus-chip fx_internal">{utt.narrative_mode}</span>
                      <span style={{ fontSize: '0.7rem', fontFamily: 'var(--font-mono)', color: 'var(--text-muted)' }}>
                        Rule: {String(rp.rule_triggered || rp.engine)}
                      </span>
                      {sceneObj && (
                        <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                          · Scene {sceneObj.panel_index + 1} ({sceneObj.dominant_tension.slice(0, 38)})
                        </span>
                      )}
                    </div>

                    {/* Contextual & Single Audition Controls */}
                    <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                      {utt.active_take && (
                        <>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() =>
                              playSingleUrl(
                                `take_${utt.utterance_id}`,
                                `/api/media/cache/${utt.active_take!.wav_filename}`
                              )
                            }
                          >
                            <Play size={11} />
                            {playingKey === `take_${utt.utterance_id}`
                              ? 'Stop'
                              : `${utt.active_take.label} (${utt.active_take.duration_sec.toFixed(1)}s)`}
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => playInSurroundingContext(utt.index)}
                            title="Audition Prev -> Current -> Next lines with exact post-pause timing"
                          >
                            <Volume2 size={11} />
                            {playingKey === `ctx_${utt.index}` ? 'Stop Context' : 'Play in Context'}
                          </button>
                        </>
                      )}
                    </div>
                  </div>

                  {/* Gate 1 / Gate 2 Exception Banners with 1-Click Resolution */}
                  {utt.gate1_flag && !utt.gate1_resolved && (
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '6px 10px',
                        borderRadius: 4,
                        background: 'rgba(201, 154, 69, 0.14)',
                        fontSize: '0.75rem',
                      }}
                    >
                      <span>
                        <strong>Gate 1 Editorial Check:</strong> {utt.gate1_reason || 'Ambiguous literary boundary'}
                      </span>
                      <div style={{ display: 'flex', gap: 6 }}>
                        {utt.narrative_mode === 'free_indirect_discourse' && utt.speaker === 'NARRATOR' && (
                          <button
                            type="button"
                            className="btn btn-sm"
                            disabled={isBusy}
                            onClick={async () => {
                              await handlePatchUtterance(utt, {
                                speaker: 'SKYE',
                                narrative_mode: 'explicit_internal_monologue',
                                bus: 'fx_internal',
                                gate1_resolved: true,
                              });
                              await handleRegenerateUtterance(utt, {
                                override_engine: 'gemini_tts',
                                reason: 'fid_to_internal_monologue',
                              });
                            }}
                          >
                            Switch to Skye (Internal Thought) &amp; Render
                          </button>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm btn-primary"
                          disabled={isBusy}
                          onClick={() =>
                            void handlePatchUtterance(utt, { gate1_resolved: true }, `Approved #${utt.index + 1}`)
                          }
                        >
                          <CheckCircle2 size={11} /> Approve As-Is
                        </button>
                      </div>
                    </div>
                  )}

                  {utt.qc_flags.length > 0 && !utt.qc_resolved && (
                    <div
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '6px 10px',
                        borderRadius: 4,
                        background: 'rgba(200, 100, 82, 0.16)',
                        fontSize: '0.75rem',
                      }}
                    >
                      <span>
                        <strong>Gate 2 Advisory QC:</strong>{' '}
                        {utt.qc_flags.map((f) => `${f.code} (${f.detail})`).join(' · ')}
                      </span>
                      <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={isBusy}
                          onClick={() =>
                            void handlePatchUtterance(
                              utt,
                              { qc_resolution_kind: 'false_positive' },
                              `Logged QC flag on #${utt.index + 1} as False Positive`
                            )
                          }
                        >
                          ✓ Sounds Good (False Positive)
                        </button>
                        <button
                          type="button"
                          className={utt.regeneration_count > 0 ? 'btn btn-sm btn-primary' : 'btn btn-sm'}
                          disabled={isBusy}
                          onClick={() =>
                            void handlePatchUtterance(
                              utt,
                              { qc_resolution_kind: 'true_positive_fixed' },
                              `Confirmed defect resolved on #${utt.index + 1}`
                            )
                          }
                          title="Mark that a real defect existed and has now been resolved (or accept current take)"
                        >
                          ✓ Accept Fix (Confirmed Defect)
                        </button>
                        <button
                          type="button"
                          className={utt.regeneration_count > 0 ? 'btn btn-sm' : 'btn btn-sm btn-primary'}
                          disabled={isBusy}
                          onClick={() => void handleRegenerateUtterance(utt, { reason: 'qc_anomaly_retry' })}
                        >
                          <RefreshCw size={11} /> Retry Seed
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Affective State -> Regulation -> Acting Direction Summary */}
                  <div style={{ fontSize: '0.73rem', color: 'var(--text-secondary)', display: 'flex', gap: 12, flexWrap: 'wrap' }}>
                    <span>
                      <strong>Internal Affect:</strong> arousal={utt.internal_affect.arousal || '—'}, neg=
                      {utt.internal_affect.negative_affect || '—'}, pos={utt.internal_affect.positive_affect || '—'}{' '}
                      {utt.internal_affect.discrete_emotions?.length
                        ? `[${utt.internal_affect.discrete_emotions.join(', ')}]`
                        : ''}
                    </span>
                    <span>
                      <strong>Regulation:</strong> {utt.expressive_regulation.strategy || '—'} (concealment:{' '}
                      {utt.expressive_regulation.emotional_concealment || '—'})
                    </span>
                    {ao.wavlm_calibrated_zscore != null && (
                      <span style={{ fontFamily: 'var(--font-mono)' }}>
                        WavLM z={Number(ao.wavlm_calibrated_zscore) >= 0 ? '+' : ''}
                        {Number(ao.wavlm_calibrated_zscore).toFixed(2)}σ · WER=
                        {(Number(ao.whisper_wer || 0) * 100).toFixed(0)}%
                      </span>
                    )}
                  </div>

                  {/* Editable Acting Direction + Deterministic Pause Text */}
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.8fr', gap: 8 }}>
                    <input
                      type="text"
                      className="text-input"
                      style={{ fontSize: '0.76rem' }}
                      value={utt.intended_expression.interpretive.acting_direction}
                      onChange={(e) => {
                        const val = e.target.value;
                        setDoc((prev) =>
                          prev
                            ? {
                                ...prev,
                                utterances: prev.utterances.map((u) =>
                                  u.utterance_id === utt.utterance_id
                                    ? {
                                        ...u,
                                        intended_expression: {
                                          ...u.intended_expression,
                                          interpretive: { ...u.intended_expression.interpretive, acting_direction: val },
                                        },
                                      }
                                    : u
                                ),
                              }
                            : prev
                        );
                      }}
                      onBlur={(e) => void handlePatchUtterance(utt, { acting_direction: e.target.value })}
                    />
                    <input
                      type="text"
                      className="text-input"
                      style={{ fontSize: '0.8rem' }}
                      value={utt.spoken_with_pauses}
                      title="Spoken text with deterministic <short pause> / <pause> breaks"
                      onChange={(e) => {
                        const val = e.target.value;
                        setDoc((prev) =>
                          prev
                            ? {
                                ...prev,
                                utterances: prev.utterances.map((u) =>
                                  u.utterance_id === utt.utterance_id ? { ...u, spoken_with_pauses: val } : u
                                ),
                              }
                            : prev
                        );
                      }}
                      onBlur={(e) => void handlePatchUtterance(utt, { spoken_with_pauses: e.target.value })}
                    />
                  </div>

                  {/* Selective Controls: Pause Slider + Prototype / Config B-vs-C / Engine Escalation */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, fontSize: '0.72rem' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                      <span>Post-Pause: {utt.intended_expression.deterministic.post_pause_ms}ms</span>
                      <input
                        type="range"
                        min={100}
                        max={1400}
                        step={30}
                        value={utt.intended_expression.deterministic.post_pause_ms}
                        onChange={(e) => {
                          const ms = Number(e.target.value);
                          setDoc((prev) =>
                            prev
                              ? {
                                  ...prev,
                                  utterances: prev.utterances.map((u) =>
                                    u.utterance_id === utt.utterance_id
                                      ? {
                                          ...u,
                                          intended_expression: {
                                            ...u.intended_expression,
                                            deterministic: { ...u.intended_expression.deterministic, post_pause_ms: ms },
                                          },
                                        }
                                      : u
                                  ),
                                }
                              : prev
                          );
                        }}
                        onMouseUp={(e) =>
                          void handlePatchUtterance(utt, {
                            post_pause_ms: Number((e.target as HTMLInputElement).value),
                          })
                        }
                      />
                    </div>

                    <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                      {charProtos.length > 0 && (
                        <select
                          className="select-input"
                          style={{ fontSize: '0.7rem', padding: '2px 6px' }}
                          disabled={isBusy}
                          value={String(rp.prototype_id || '')}
                          onChange={(e) =>
                            void handleRegenerateUtterance(utt, {
                              override_prototype_id: e.target.value,
                              reason: 'prototype_swap',
                            })
                          }
                        >
                          {charProtos.map((p) => (
                            <option key={p.prototype_id} value={p.prototype_id}>
                              Proto: {p.label}
                            </option>
                          ))}
                        </select>
                      )}

                      {rp.engine === 'qwen_clone' && utt.speaker !== 'NARRATOR' && (
                        <select
                          className="select-input"
                          style={{ fontSize: '0.7rem', padding: '2px 6px' }}
                          disabled={isBusy}
                          value={String(rp.conditioning_mode || 'cfgC_hybrid_centroid')}
                          onChange={(e) =>
                            void handleRegenerateUtterance(utt, {
                              override_conditioning_mode: e.target.value,
                              reason: 'conditioning_mode_override',
                            })
                          }
                        >
                          <option value="cfgC_hybrid_centroid">Cfg-C (Fixed Centroid + ICL)</option>
                          <option value="cfgB_full_prototype">Cfg-B (Full Prototype Switch)</option>
                        </select>
                      )}

                      {utt.speaker === 'NARRATOR' && (
                        <select
                          className="select-input"
                          style={{ fontSize: '0.7rem', padding: '2px 6px' }}
                          disabled={isBusy}
                          value={
                            String(rp.conditioning_mode || '').includes('promo')
                              ? 'frontmatter_promo'
                              : 'literary_measured'
                          }
                          onChange={(e) =>
                            void handleRegenerateUtterance(utt, {
                              narrator_anchor_mode: e.target.value,
                              reason: 'narrator_anchor_compare',
                            })
                          }
                        >
                          <option value="literary_measured">Anchor: Ch.1 Slow Literary (2.07 wps)</option>
                          <option value="frontmatter_promo">Anchor: 0.0 Front-Matter Promo</option>
                        </select>
                      )}

                      <button
                        type="button"
                        className="btn btn-sm"
                        disabled={isBusy}
                        onClick={() => void handleRegenerateUtterance(utt, { reason: 'manual_spin' })}
                      >
                        <RefreshCw size={11} /> {isBusy ? 'Rendering…' : 'Re-Render'}
                      </button>

                      {rp.engine !== 'elevenlabs_tts' && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          disabled={isBusy}
                          onClick={() =>
                            void handleRegenerateUtterance(utt, {
                              override_engine: 'elevenlabs_tts',
                              reason: 'engine_escalation_elevenlabs',
                            })
                          }
                          title="Escalate this single utterance to ElevenLabs v4"
                        >
                          → ElevenLabs v4
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {/* TAB 3: Configurable Provisional Routing Policy & Per-Rule Telemetry */}
        {!loading && policy && tab === 'routing' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div
              style={{
                background: 'var(--bg-surface)',
                border: '1px solid var(--border-hairline)',
                borderRadius: 'var(--radius-md)',
                padding: '14px 16px',
                display: 'grid',
                gridTemplateColumns: '1fr 1fr 1fr',
                gap: 14,
              }}
            >
              <label className="field-label">
                <span>General Qwen Default Mode</span>
                <select
                  className="select-input"
                  value={policy.qwen_default_mode}
                  onChange={async (e) => {
                    const next = {
                      ...policy,
                      qwen_default_mode: e.target.value as RoutingPolicyConfig['qwen_default_mode'],
                    };
                    const res = await api.saveRoutingPolicy(next);
                    setPolicy(res.policy);
                    onNotify('Updated general Qwen routing default');
                  }}
                >
                  <option value="cfgC_hybrid_centroid">Config C — Fixed Centroid + Prototype ICL</option>
                  <option value="cfgB_full_prototype">Config B — Full Prototype Switch</option>
                  <option value="cfgA_fixed_baseline">Config A — Fixed Single Baseline</option>
                </select>
              </label>

              <label className="field-label">
                <span>Low-Register Menace / Intimacy Mode</span>
                <select
                  className="select-input"
                  value={policy.qwen_low_register_mode}
                  onChange={async (e) => {
                    const next = {
                      ...policy,
                      qwen_low_register_mode: e.target.value as RoutingPolicyConfig['qwen_low_register_mode'],
                    };
                    const res = await api.saveRoutingPolicy(next);
                    setPolicy(res.policy);
                    onNotify('Updated low-register menace/intimacy routing rule');
                  }}
                >
                  <option value="cfgB_full_prototype">Config B — Full Prototype Switch</option>
                  <option value="alpha_blend">50/50 Centroid Interpolation (α = 0.50)</option>
                  <option value="cfgC_hybrid_centroid">Config C — Fixed Centroid + Prototype ICL</option>
                </select>
              </label>

              <label className="field-label">
                <span>Narrator Reference Anchor</span>
                <select
                  className="select-input"
                  value={policy.narrator_anchor_mode}
                  onChange={async (e) => {
                    const next = {
                      ...policy,
                      narrator_anchor_mode: e.target.value as RoutingPolicyConfig['narrator_anchor_mode'],
                    };
                    const res = await api.saveRoutingPolicy(next);
                    setPolicy(res.policy);
                    onNotify('Updated Narrator reference anchor mode');
                  }}
                >
                  <option value="literary_measured">Ch.1 Slow Literary Narration (2.07 wps)</option>
                  <option value="frontmatter_promo">0.0 Front-Matter Promo Read</option>
                </select>
              </label>

              <label className="field-label">
                <span>Skye Gemini Loudness Trim ({policy.gemini_loudness_trim_db.toFixed(1)} dB)</span>
                <input
                  type="range"
                  min={-4.0}
                  max={1.0}
                  step={0.2}
                  value={policy.gemini_loudness_trim_db}
                  onChange={(e) => setPolicy({ ...policy, gemini_loudness_trim_db: Number(e.target.value) })}
                  onMouseUp={async () => {
                    const res = await api.saveRoutingPolicy(policy);
                    setPolicy(res.policy);
                    onNotify(`Saved Gemini loudness trim (${res.policy.gemini_loudness_trim_db.toFixed(1)} dB)`);
                  }}
                />
              </label>
            </div>

            {tel?.by_routing_rule && (
              <div
                style={{
                  background: 'var(--bg-surface)',
                  border: '1px solid var(--border-hairline)',
                  borderRadius: 'var(--radius-md)',
                  padding: '12px 16px',
                }}
              >
                <h4 style={{ margin: '0 0 8px', fontSize: '0.86rem' }}>
                  Prospective Acceptance &amp; QC Breakdown by Routing Rule
                </h4>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.75rem', fontFamily: 'var(--font-mono)' }}>
                  <thead>
                    <tr style={{ borderBottom: '1px solid var(--border-hairline)', textAlign: 'left', color: 'var(--text-muted)' }}>
                      <th style={{ padding: '6px 8px' }}>Routing Rule</th>
                      <th style={{ padding: '6px 8px' }}>Utterances</th>
                      <th style={{ padding: '6px 8px' }}>QC Flagged</th>
                      <th style={{ padding: '6px 8px' }}>False Positives</th>
                      <th style={{ padding: '6px 8px' }}>Regenerated</th>
                      <th style={{ padding: '6px 8px' }}>1st-Pass Acceptance</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(tel.by_routing_rule).map(([rule, st]) => {
                      const acc = ((st.utterances - st.regenerated) / Math.max(1, st.utterances)) * 100;
                      return (
                        <tr key={rule} style={{ borderBottom: '1px solid var(--border-hairline)' }}>
                          <td style={{ padding: '6px 8px', fontWeight: 600 }}>{rule}</td>
                          <td style={{ padding: '6px 8px' }}>{st.utterances}</td>
                          <td style={{ padding: '6px 8px' }}>{st.qc_flagged}</td>
                          <td style={{ padding: '6px 8px' }}>{st.false_positives}</td>
                          <td style={{ padding: '6px 8px' }}>{st.regenerated}</td>
                          <td style={{ padding: '6px 8px', color: 'var(--gold)' }}>{acc.toFixed(1)}%</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

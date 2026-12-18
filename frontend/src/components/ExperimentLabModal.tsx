import { useEffect, useRef, useState } from 'react';
import {
  BarChart3,
  CheckCircle2,
  Eye,
  EyeOff,
  FlaskConical,
  Play,
  Save,
  Star,
  Volume2,
} from 'lucide-react';
import { api } from '../api';
import type {
  BlindedAuditionTrial,
  ExperimentManifest,
  PerceptualSampleScore,
  TrialPerceptualRating,
} from '../types';
import { ModalDialog } from './ModalDialog';

interface ExperimentLabModalProps {
  open: boolean;
  onClose: () => void;
  onNotify: (msg: string) => void;
}

export function ExperimentLabModal({ open, onClose, onNotify }: ExperimentLabModalProps) {
  const [tab, setTab] = useState<'blinded' | 'acoustics'>('blinded');
  const [loading, setLoading] = useState<boolean>(false);
  const [manifest, setManifest] = useState<ExperimentManifest | null>(null);
  const [selectedTrialIdx, setSelectedTrialIdx] = useState<number>(0);
  const [revealCurrentTrial, setRevealCurrentTrial] = useState<boolean>(false);
  const [playingKey, setPlayingKey] = useState<string | null>(null);

  const [draftRating, setDraftRating] = useState<TrialPerceptualRating>({
    by_sample: {},
    notes: '',
  });
  const [saving, setSaving] = useState<boolean>(false);

  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    if (!open) {
      if (audioRef.current) {
        audioRef.current.pause();
      }
      setPlayingKey(null);
      return;
    }
    setLoading(true);
    void (async () => {
      try {
        const listRes = await api.listExperiments();
        if (listRes.experiments.length > 0) {
          const loaded = await api.getExperiment(listRes.experiments[0].experiment_id);
          setManifest(loaded);
          setSelectedTrialIdx(0);
        } else {
          setManifest(null);
        }
      } catch (err) {
        onNotify(`Experiment load error: ${(err as Error).message}`);
      } finally {
        setLoading(false);
      }
    })();
  }, [open, onNotify]);

  const trials: BlindedAuditionTrial[] = manifest?.blinded_trials || [];
  const activeTrial = trials[selectedTrialIdx] || null;
  const savedRatings = manifest?.perceptual_ratings || {};

  useEffect(() => {
    if (!activeTrial) return;
    setRevealCurrentTrial(false);
    const existing = savedRatings[activeTrial.trial_id];
    if (existing) {
      setDraftRating({
        preferred_sample_id: existing.preferred_sample_id,
        preferred_blind_label: existing.preferred_blind_label,
        by_sample: { ...(existing.by_sample || {}) },
        notes: existing.notes || '',
      });
    } else {
      setDraftRating({ by_sample: {}, notes: '' });
    }
  }, [activeTrial?.trial_id, manifest?.experiment_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const playUrl = (key: string, url: string) => {
    if (!audioRef.current) {
      audioRef.current = new Audio();
      audioRef.current.onended = () => setPlayingKey(null);
    }
    if (playingKey === key) {
      audioRef.current.pause();
      audioRef.current.currentTime = 0;
      setPlayingKey(null);
      return;
    }
    audioRef.current.pause();
    audioRef.current.src = url;
    setPlayingKey(key);
    void audioRef.current.play().catch(() => setPlayingKey(null));
  };

  const updateSampleScore = (sampleId: string, patch: Partial<PerceptualSampleScore>) => {
    setDraftRating((prev) => ({
      ...prev,
      by_sample: {
        ...prev.by_sample,
        [sampleId]: {
          ...(prev.by_sample[sampleId] || {}),
          ...patch,
        },
      },
    }));
  };

  const handleSaveRating = async (advanceNext = false) => {
    if (!manifest || !activeTrial) return;
    setSaving(true);
    try {
      const res = await api.saveExperimentRating(manifest.experiment_id, activeTrial.trial_id, draftRating);
      setManifest((prev) => (prev ? { ...prev, perceptual_ratings: res.perceptual_ratings } : prev));
      onNotify(`Saved perceptual rating for ${activeTrial.display_speaker}`);
      if (advanceNext && selectedTrialIdx + 1 < trials.length) {
        setSelectedTrialIdx((i) => i + 1);
      }
    } catch (err) {
      onNotify(`Save rating failed: ${(err as Error).message}`);
    } finally {
      setSaving(false);
    }
  };

  const ratedCount = trials.filter((t) => Boolean(savedRatings[t.trial_id])).length;

  return (
    <ModalDialog
      open={open}
      title="Affective Performance & Narrator Lab — Blinded Audition Queue & Calibrated Metrics"
      onClose={onClose}
      maxWidth="1180px"
    >
      {/* Top Mode Switcher: Strictly separates Perceptual Judgments (Layer 6) from Acoustic Observations (Layer 5) */}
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
            className={tab === 'blinded' ? 'is-selected' : ''}
            onClick={() => setTab('blinded')}
          >
            <FlaskConical size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
            1. Blinded Perceptual Queue ({ratedCount}/{trials.length} rated)
          </button>
          <button
            type="button"
            className={tab === 'acoustics' ? 'is-selected' : ''}
            onClick={() => setTab('acoustics')}
          >
            <BarChart3 size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
            2. Held-Out Speaker Calibration &amp; Acoustic Metrics ({manifest?.samples.length || 0} WAVs)
          </button>
        </div>

        {manifest && tab === 'blinded' && activeTrial && (
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => setRevealCurrentTrial((v) => !v)}
            title="Reveal hidden synthesis condition labels for this trial (recommend rating blindly first!)"
          >
            {revealCurrentTrial ? <EyeOff size={13} /> : <Eye size={13} />}
            {revealCurrentTrial ? 'Hide Condition Labels' : 'Unblind This Trial'}
          </button>
        )}
      </div>

      {loading && (
        <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
          Loading Phase 1 experimental manifest…
        </div>
      )}

      {!loading && !manifest && (
        <div style={{ padding: 36, textAlign: 'center', color: 'var(--text-muted)' }}>
          No completed experiment manifest found in <code>tyss-media/experiments/</code> yet.
        </div>
      )}

      {!loading && manifest && tab === 'blinded' && activeTrial && (
        <div style={{ display: 'grid', gridTemplateColumns: '285px 1fr', gap: 16, minHeight: 500 }}>
          {/* Left Curated Trial List */}
          <div
            style={{
              borderRight: '1px solid var(--border-hairline)',
              paddingRight: 12,
              maxHeight: '66vh',
              overflowY: 'auto',
              display: 'flex',
              flexDirection: 'column',
              gap: 5,
            }}
          >
            {trials.map((tr, idx) => {
              const isRated = Boolean(savedRatings[tr.trial_id]);
              const isCurr = idx === selectedTrialIdx;
              return (
                <button
                  key={tr.trial_id}
                  type="button"
                  onClick={() => setSelectedTrialIdx(idx)}
                  style={{
                    textAlign: 'left',
                    padding: '8px 10px',
                    borderRadius: 'var(--radius-sm)',
                    border: isCurr ? '1px solid var(--gold)' : '1px solid var(--border-hairline)',
                    background: isCurr ? 'var(--bg-elevated)' : 'var(--bg-surface)',
                    cursor: 'pointer',
                    color: 'var(--text-primary)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.76rem', fontWeight: 600 }}>
                    <span>
                      #{idx + 1} · {tr.display_speaker}
                    </span>
                    {isRated && <CheckCircle2 size={13} style={{ color: 'var(--sage, #5ea89c)' }} />}
                  </div>
                  <div style={{ fontSize: '0.68rem', color: 'var(--text-muted)', marginTop: 2 }}>
                    {tr.target_prototype_label || tr.section.replace(/^\d+\.\s*/, '')}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right Active Blinded Trial Card */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div
              style={{
                background: 'var(--bg-surface)',
                border: '1px solid var(--border-hairline)',
                borderRadius: 'var(--radius-md)',
                padding: '12px 16px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                <div>
                  <span className="bus-chip fx_internal" style={{ marginRight: 8 }}>
                    {activeTrial.section}
                  </span>
                  <strong style={{ fontSize: '0.96rem' }}>{activeTrial.display_speaker}</strong>
                  {activeTrial.target_prototype_label && (
                    <span style={{ marginLeft: 8, fontSize: '0.82rem', color: 'var(--gold)' }}>
                      → Target: {activeTrial.target_prototype_label}
                    </span>
                  )}
                </div>
                {activeTrial.reference_clip_rel_path && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() =>
                      playUrl(
                        `ref_${activeTrial.trial_id}`,
                        `/api/media/scene-asset?rel=${encodeURIComponent(activeTrial.reference_clip_rel_path!)}`
                      )
                    }
                  >
                    <Volume2 size={12} />
                    {playingKey === `ref_${activeTrial.trial_id}` ? 'Stop BG3 Ref' : 'Hear Target BG3 Ref Clip'}
                  </button>
                )}
              </div>

              <p style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', margin: '6px 0 8px' }}>
                {activeTrial.context_note}
              </p>

              <blockquote
                style={{
                  margin: 0,
                  padding: '8px 12px',
                  borderLeft: '3px solid var(--gold)',
                  background: 'var(--bg-elevated)',
                  fontStyle: 'italic',
                  fontSize: '0.88rem',
                }}
              >
                “{activeTrial.target_text}”
              </blockquote>
            </div>

            {/* Shuffled Blinded Candidate Cards */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: `repeat(${activeTrial.options.length}, 1fr)`,
                gap: 12,
              }}
            >
              {activeTrial.options.map((opt) => {
                const streamUrl = `/api/media/experiments/${manifest.experiment_id}/${opt.rel_wav_path}`;
                const playId = `opt_${opt.sample_id}`;
                const isWinner = draftRating.preferred_sample_id === opt.sample_id;
                const sc = draftRating.by_sample[opt.sample_id] || {};

                return (
                  <div
                    key={opt.sample_id}
                    style={{
                      background: 'var(--bg-surface)',
                      border: isWinner ? '1.5px solid var(--gold)' : '1px solid var(--border-hairline)',
                      borderRadius: 'var(--radius-md)',
                      padding: '12px',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: 10,
                    }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong style={{ fontSize: '0.9rem' }}>{opt.blind_label}</strong>
                      <button
                        type="button"
                        className={`btn btn-sm ${isWinner ? 'btn-primary' : ''}`}
                        onClick={() =>
                          setDraftRating((prev) => ({
                            ...prev,
                            preferred_sample_id: opt.sample_id,
                            preferred_blind_label: opt.blind_label,
                          }))
                        }
                      >
                        <Star size={12} /> {isWinner ? 'Preferred' : 'Pick Best'}
                      </button>
                    </div>

                    {revealCurrentTrial && (
                      <div
                        style={{
                          fontSize: '0.72rem',
                          padding: '4px 8px',
                          borderRadius: 4,
                          background: 'rgba(201, 154, 69, 0.14)',
                          color: 'var(--gold)',
                          fontFamily: 'var(--font-mono)',
                        }}
                      >
                        {opt.hidden_condition_label}
                      </div>
                    )}

                    <button
                      type="button"
                      className="btn"
                      style={{ width: '100%', justifyContent: 'center', padding: '8px 10px' }}
                      onClick={() => playUrl(playId, streamUrl)}
                    >
                      <Play size={14} /> {playingKey === playId ? `Stop ${opt.blind_label}` : `Play ${opt.blind_label} (Seed 202)`}
                    </button>

                    {opt.alt_seed_wavs.length > 1 && (
                      <div style={{ display: 'flex', gap: 4, alignItems: 'center', fontSize: '0.68rem', color: 'var(--text-muted)' }}>
                        <span>Seeds:</span>
                        {opt.alt_seed_wavs.map((sw, sIdx) => {
                          const sk = `seed_${opt.sample_id}_${sIdx}`;
                          return (
                            <button
                              key={sk}
                              type="button"
                              className="btn btn-sm"
                              style={{ padding: '2px 6px', fontSize: '0.66rem' }}
                              onClick={() =>
                                playUrl(sk, `/api/media/experiments/${manifest.experiment_id}/${sw}`)
                              }
                            >
                              {playingKey === sk ? '■' : `s${manifest.seeds[sIdx] || sIdx + 1}`}
                            </button>
                          );
                        })}
                      </div>
                    )}

                    {/* Perceptual Construct Ratings (1..5) */}
                    {(
                      [
                        ['vocal_identity_1_5', 'Vocal Identity (1–5)'],
                        ['expressive_fidelity_1_5', 'Target Affect Fit (1–5)'],
                        ['naturalness_1_5', 'Naturalness / Flow (1–5)'],
                      ] as const
                    ).map(([field, label]) => (
                      <div key={field} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.73rem' }}>
                        <span style={{ color: 'var(--text-secondary)' }}>{label}</span>
                        <div style={{ display: 'flex', gap: 3 }}>
                          {[1, 2, 3, 4, 5].map((n) => (
                            <button
                              key={n}
                              type="button"
                              className="btn btn-sm"
                              style={{
                                padding: '2px 6px',
                                fontSize: '0.7rem',
                                borderColor: sc[field] === n ? 'var(--gold)' : undefined,
                                background: sc[field] === n ? 'rgba(201,154,69,0.22)' : undefined,
                              }}
                              onClick={() => updateSampleScore(opt.sample_id, { [field]: n })}
                            >
                              {n}
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}

                    <label style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.72rem' }}>
                      <span style={{ color: 'var(--text-secondary)' }}>Perceived Expression</span>
                      <select
                        className="select-input"
                        style={{ fontSize: '0.7rem', padding: '2px 6px', width: 135 }}
                        value={sc.perceived_authenticity || ''}
                        onChange={(e) =>
                          updateSampleScore(opt.sample_id, {
                            perceived_authenticity: e.target.value as PerceptualSampleScore['perceived_authenticity'],
                          })
                        }
                      >
                        <option value="">— optional —</option>
                        <option value="genuine">Genuine affect</option>
                        <option value="masked_concealed">Masked / Concealed</option>
                        <option value="ambiguous">Ambiguous</option>
                      </select>
                    </label>
                  </div>
                );
              })}
            </div>

            {/* Notes + Save / Next */}
            <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
              <input
                type="text"
                className="text-input"
                style={{ flex: 1 }}
                placeholder="Optional listener notes (e.g., artifacts, emotional nuance, British vowel shift)…"
                value={draftRating.notes || ''}
                onChange={(e) => setDraftRating((prev) => ({ ...prev, notes: e.target.value }))}
              />
              <button
                type="button"
                className="btn"
                disabled={saving}
                onClick={() => void handleSaveRating(false)}
              >
                <Save size={13} /> Save
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={saving}
                onClick={() => void handleSaveRating(true)}
              >
                <Save size={13} /> Save &amp; Next Trial →
              </button>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: Calibrated Speaker Distributions & Objective Layer-5 Acoustic Summary */}
      {!loading && manifest && tab === 'acoustics' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16, maxHeight: '68vh', overflowY: 'auto' }}>
          <div
            style={{
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 16px',
            }}
          >
            <h4 style={{ margin: '0 0 8px', fontSize: '0.88rem' }}>
              Held-Out Human BG3 Vocal Variability Baselines (<code>WavLM-Base-Plus-SV</code> Out-of-Sample Calibration)
            </h4>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.76rem', fontFamily: 'var(--font-mono)' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-hairline)', textAlign: 'left', color: 'var(--text-muted)' }}>
                  <th style={{ padding: '6px 8px' }}>Character</th>
                  <th style={{ padding: '6px 8px' }}>Held-Out Clips</th>
                  <th style={{ padding: '6px 8px' }}>Human Within Mean ± SD</th>
                  <th style={{ padding: '6px 8px' }}>Human P10 – P90</th>
                  <th style={{ padding: '6px 8px' }}>Between-Actor Mean</th>
                  <th style={{ padding: '6px 8px' }}>Separability d&apos;</th>
                </tr>
              </thead>
              <tbody>
                {Object.values(manifest.held_out_speaker_calibrations || {}).map((cal) => (
                  <tr key={cal.character_id} style={{ borderBottom: '1px solid var(--border-hairline)' }}>
                    <td style={{ padding: '6px 8px', fontWeight: 600 }}>{cal.character_id}</td>
                    <td style={{ padding: '6px 8px' }}>{cal.held_out_clip_count}</td>
                    <td style={{ padding: '6px 8px' }}>
                      {cal.within_char_mean.toFixed(4)} ± {cal.within_char_std.toFixed(4)}
                    </td>
                    <td style={{ padding: '6px 8px' }}>
                      [{cal.within_char_p10.toFixed(4)}, {cal.within_char_p90.toFixed(4)}]
                    </td>
                    <td style={{ padding: '6px 8px' }}>{cal.between_char_mean.toFixed(4)}</td>
                    <td style={{ padding: '6px 8px', color: 'var(--gold)' }}>{cal.separability_dprime.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div
            style={{
              background: 'var(--bg-surface)',
              border: '1px solid var(--border-hairline)',
              borderRadius: 'var(--radius-md)',
              padding: '12px 16px',
            }}
          >
            <h4 style={{ margin: '0 0 8px', fontSize: '0.88rem' }}>
              Objective Acoustic, Intelligibility &amp; Calibrated Identity Summary by Condition
            </h4>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.75rem', fontFamily: 'var(--font-mono)' }}>
              <thead>
                <tr style={{ borderBottom: '1px solid var(--border-hairline)', textAlign: 'left', color: 'var(--text-muted)' }}>
                  <th style={{ padding: '6px 8px' }}>Block :: Condition</th>
                  <th style={{ padding: '6px 8px' }}>N</th>
                  <th style={{ padding: '6px 8px' }}>Whisper WER</th>
                  <th style={{ padding: '6px 8px' }}>Max Mid-Pause (ms)</th>
                  <th style={{ padding: '6px 8px' }}>WavLM Cosine</th>
                  <th style={{ padding: '6px 8px' }}>Human Z-Score</th>
                  <th style={{ padding: '6px 8px' }}>% ≥ Human P10</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(manifest.condition_aggregates || {}).map(([key, ag]) => (
                  <tr key={key} style={{ borderBottom: '1px solid var(--border-hairline)' }}>
                    <td style={{ padding: '6px 8px', fontWeight: 600 }}>{key}</td>
                    <td style={{ padding: '6px 8px' }}>{ag.n}</td>
                    <td style={{ padding: '6px 8px' }}>{(ag.mean_whisper_wer * 100).toFixed(1)}%</td>
                    <td style={{ padding: '6px 8px' }}>{ag.mean_max_internal_pause_ms.toFixed(0)} ms</td>
                    <td style={{ padding: '6px 8px' }}>
                      {ag.mean_wavlm_cosine != null ? `${ag.mean_wavlm_cosine.toFixed(4)} ± ${(ag.sd_wavlm_cosine || 0).toFixed(4)}` : '—'}
                    </td>
                    <td style={{ padding: '6px 8px' }}>
                      {ag.mean_calibrated_zscore != null ? `${ag.mean_calibrated_zscore >= 0 ? '+' : ''}${ag.mean_calibrated_zscore.toFixed(2)}σ` : '—'}
                    </td>
                    <td style={{ padding: '6px 8px', color: 'var(--gold)' }}>
                      {ag.pct_within_human_p10 != null ? `${ag.pct_within_human_p10.toFixed(1)}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </ModalDialog>
  );
}

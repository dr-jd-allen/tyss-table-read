import { useMemo, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  CornerDownRight,
  Feather,
  GitMerge,
  Scissors,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import type { InterjectionAction, InterjectionLedgerItem, LoadedChapter } from '../types';

interface InterjectionWorkbenchProps {
  chapter: LoadedChapter;
  onApplyDecision: (params: {
    item_id: string;
    action: InterjectionAction;
    edited_narrator_text?: string;
    folded_style_cue?: string;
    save_to_vault: boolean;
  }) => Promise<void>;
  onJumpToTurn: (turnIndex: number) => void;
}

export function InterjectionWorkbench({
  chapter,
  onApplyDecision,
  onJumpToTurn,
}: InterjectionWorkbenchProps) {
  const ledger = chapter.ledger;
  const items = ledger?.items || [];

  const [filter, setFilter] = useState<'all' | 'kept' | 'stripped' | 'canon'>('all');
  const [search, setSearch] = useState<string>('');
  const [autoSaveVault, setAutoSaveVault] = useState<boolean>(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [draftNarrator, setDraftNarrator] = useState<Record<string, string>>({});
  const [draftStyleCue, setDraftStyleCue] = useState<Record<string, string>>({});

  const filteredItems = useMemo(() => {
    return items.filter((it) => {
      if (filter === 'kept' && it.action !== 'keep_narrator') return false;
      if (filter === 'stripped' && !['strip_merge', 'strip_split', 'fold_style'].includes(it.action)) {
        return false;
      }
      if (filter === 'canon' && it.kind !== 'canon_alignment') return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        const hay = `${it.speaker_before} ${it.quote_before} ${it.original_clause} ${it.edited_narrator_text} ${it.quote_after} ${it.rationale || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [items, filter, search]);

  const handleDecision = async (item: InterjectionLedgerItem, action: InterjectionAction) => {
    setBusyId(item.id);
    try {
      await onApplyDecision({
        item_id: item.id,
        action,
        edited_narrator_text: draftNarrator[item.id] ?? item.edited_narrator_text,
        folded_style_cue: draftStyleCue[item.id] ?? item.folded_style_cue,
        save_to_vault: autoSaveVault,
      });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="workbench-wrap">
      <div className="workbench-banner">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, flexWrap: 'wrap' }}>
          <div>
            <h2 style={{ margin: 0, fontFamily: 'var(--font-serif)', fontSize: '1.38rem' }}>
              Stage 1.5 — Narrative Interjection-Stripping &amp; Editorial Ledger
            </h2>
            <p style={{ margin: '4px 0 0', fontSize: '0.83rem', color: 'var(--text-secondary)', maxWidth: 740 }}>
              Audit every mid-dialogue prose interjection, bare speech tag (&ldquo;Skye said&rdquo;), physical blocking
              bridge (<code>[Interjecting]</code>), and Canon Lock alignment before rendering. Toggle any beat to{' '}
              <strong>Strip &amp; Merge</strong>, <strong>Fold into [Style]</strong>, or <strong>Keep on NARRATOR</strong>.
            </p>
            {ledger?.summary_note && (
              <div style={{ marginTop: 6, fontSize: '0.77rem', color: 'var(--accent)', fontFamily: 'var(--font-mono)' }}>
                {ledger.summary_note}
              </div>
            )}
          </div>

          <div className="ledger-stats-row">
            <div className="stat-pill">
              <span className="stat-num">{ledger?.stats.total ?? items.length}</span>
              <span className="stat-lbl">Audited Beats</span>
            </div>
            <div className="stat-pill is-verdigris">
              <span className="stat-num">{ledger?.stats.stripped ?? 0}</span>
              <span className="stat-lbl">Stripped / Folded</span>
            </div>
            <div className="stat-pill is-brass">
              <span className="stat-num">{ledger?.stats.kept_narrator ?? 0}</span>
              <span className="stat-lbl">Kept [Interjecting]</span>
            </div>
            {(ledger?.stats.canon_fixes ?? 0) > 0 && (
              <div className="stat-pill is-cinnabar">
                <span className="stat-num">{ledger?.stats.canon_fixes}</span>
                <span className="stat-lbl">Canon Rulings</span>
              </div>
            )}
          </div>
        </div>

        <div
          className="control-row"
          style={{
            justifyContent: 'space-between',
            borderTop: '1px solid var(--border-hairline)',
            paddingTop: 10,
            marginTop: 4,
          }}
        >
          <div className="control-row">
            <div className="mode-switch" role="group" aria-label="Filter interjection ledger">
              <button
                type="button"
                className={filter === 'all' ? 'is-selected' : ''}
                onClick={() => setFilter('all')}
              >
                All ({items.length})
              </button>
              <button
                type="button"
                className={filter === 'kept' ? 'is-selected' : ''}
                onClick={() => setFilter('kept')}
              >
                Kept on Narrator ({items.filter((x) => x.action === 'keep_narrator').length})
              </button>
              <button
                type="button"
                className={filter === 'stripped' ? 'is-selected' : ''}
                onClick={() => setFilter('stripped')}
              >
                Stripped / Style-Folded (
                {items.filter((x) => ['strip_merge', 'strip_split', 'fold_style'].includes(x.action)).length})
              </button>
              {items.some((x) => x.kind === 'canon_alignment') && (
                <button
                  type="button"
                  className={filter === 'canon' ? 'is-selected' : ''}
                  onClick={() => setFilter('canon')}
                >
                  Canon Lock Rulings ({items.filter((x) => x.kind === 'canon_alignment').length})
                </button>
              )}
            </div>

            <input
              type="search"
              className="text-input"
              style={{ width: 230, padding: '5px 10px', fontSize: '0.79rem' }}
              placeholder="Filter by speaker or phrase…"
              aria-label="Filter interjection cards"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: '0.78rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={autoSaveVault}
              onChange={(e) => setAutoSaveVault(e.target.checked)}
            />
            <span>Persist toggles immediately to `.md` script</span>
          </label>
        </div>
      </div>

      {filteredItems.length === 0 ? (
        <div className="panel-card" style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 36 }}>
          No interjection or editorial items match the current filter for {chapter.filename}.
        </div>
      ) : (
        <div className="ledger-list">
          {filteredItems.map((item) => {
            const isBusy = busyId === item.id;
            const narrVal = draftNarrator[item.id] ?? item.edited_narrator_text ?? item.original_clause;
            const cueVal = draftStyleCue[item.id] ?? item.folded_style_cue ?? '';
            const canMergeSameSpk = Boolean(
              item.speaker_before && item.speaker_before === item.speaker_after && item.speaker_before !== 'NARRATOR'
            );

            return (
              <article key={item.id} className={`ledger-card is-${item.action}`}>
                <div className="ledger-card-main">
                  {/* Context Before */}
                  {item.quote_before && (
                    <div className="ledger-quote-line">
                      <span className="ledger-spk-tag">{item.speaker_before || 'DIALOGUE'}</span>
                      <span className="ledger-quote-txt">&ldquo;{item.quote_before}&rdquo;</span>
                    </div>
                  )}

                  {/* Highlighted Interjection / Editorial Clause */}
                  <div className="ledger-bridge-box">
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                      <span className="kind-tag" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                        {item.kind === 'canon_alignment' ? (
                          <>
                            <ShieldCheck size={12} /> CANON LOCK ALIGNMENT
                          </>
                        ) : (
                          <>
                            <Feather size={12} /> {item.kind.replace(/_/g, ' ').toUpperCase()}
                          </>
                        )}
                      </span>
                      {item.rationale && (
                        <span style={{ fontSize: '0.73rem', color: 'var(--text-muted)' }}>{item.rationale}</span>
                      )}
                    </div>

                    {item.kind === 'canon_alignment' ? (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
                        <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', textDecoration: 'line-through' }}>
                          Draft prose: {item.original_clause}
                        </div>
                        <div style={{ fontSize: '0.92rem', fontFamily: 'var(--font-serif)', color: 'var(--verdigris)' }}>
                          Canon script: {item.edited_narrator_text}
                        </div>
                      </div>
                    ) : (
                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 220px', gap: 8, marginTop: 6 }}>
                        <input
                          type="text"
                          className="text-input"
                          style={{ fontFamily: 'var(--font-serif)', fontSize: '0.95rem' }}
                          aria-label="Editable narrator interjection text"
                          value={narrVal}
                          onChange={(e) => setDraftNarrator((prev) => ({ ...prev, [item.id]: e.target.value }))}
                        />
                        <input
                          type="text"
                          className="text-input mono-input"
                          style={{ fontSize: '0.75rem', color: 'var(--accent)' }}
                          placeholder="[Style] cue if folded…"
                          aria-label="Style cue when folded into character acting note"
                          value={cueVal}
                          onChange={(e) => setDraftStyleCue((prev) => ({ ...prev, [item.id]: e.target.value }))}
                        />
                      </div>
                    )}
                  </div>

                  {/* Context After */}
                  {item.quote_after && (
                    <div className="ledger-quote-line">
                      <CornerDownRight size={13} style={{ color: 'var(--text-muted)', flexShrink: 0 }} />
                      <span className="ledger-spk-tag">{item.speaker_after || 'DIALOGUE'}</span>
                      <span className="ledger-quote-txt">&ldquo;{item.quote_after}&rdquo;</span>
                    </div>
                  )}
                </div>

                {/* Action Column */}
                <div className="ledger-actions-col">
                  {item.kind === 'canon_alignment' ? (
                    <span className="bus-chip fx_internal" style={{ alignSelf: 'flex-end' }}>
                      <CheckCircle2 size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                      Applied per Canon Lock.md
                    </span>
                  ) : (
                    <>
                      <button
                        type="button"
                        disabled={isBusy}
                        className={`btn btn-sm ${item.action === 'keep_narrator' ? 'btn-primary' : ''}`}
                        onClick={() => void handleDecision(item, 'keep_narrator')}
                        title="Keep spoken on NARRATOR [Interjecting] (updates inline edits too)"
                      >
                        Keep on NARRATOR
                      </button>

                      {canMergeSameSpk && (
                        <button
                          type="button"
                          disabled={isBusy}
                          className={`btn btn-sm ${item.action === 'strip_merge' ? 'btn-verdigris' : ''}`}
                          onClick={() => void handleDecision(item, 'strip_merge')}
                          title="Strip narrator interruption and join both character halves into one continuous turn"
                        >
                          <GitMerge size={12} /> Strip &amp; Merge
                        </button>
                      )}

                      <button
                        type="button"
                        disabled={isBusy}
                        className={`btn btn-sm ${item.action === 'strip_split' ? 'btn-verdigris' : ''}`}
                        onClick={() => void handleDecision(item, 'strip_split')}
                        title="Strip narrator interjection while keeping adjacent dialogue turns separate"
                      >
                        <Scissors size={12} /> Strip (Keep Split)
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        className={`btn btn-sm ${item.action === 'fold_style' ? 'btn-verdigris' : ''}`}
                        onClick={() => void handleDecision(item, 'fold_style')}
                        title="Strip prose clause and fold its vocal manner cue into the character's [Style] direction"
                      >
                        <Sparkles size={12} /> Fold into [Style]
                      </button>
                    </>
                  )}

                  <button
                    type="button"
                    className="btn btn-sm"
                    style={{ marginTop: 'auto', opacity: 0.85 }}
                    onClick={() => onJumpToTurn(Math.max(0, item.turn_index_hint))}
                  >
                    Turn #{item.turn_index_hint + 1} <ArrowRight size={12} />
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

import { useEffect, useState } from 'react';
import { Check, Feather, Sparkles, X } from 'lucide-react';
import { api } from '../api';
import type { ScriptTurn } from '../types';
import { ModalDialog } from './ModalDialog';

interface LiteraryPolishModalProps {
  open: boolean;
  onClose: () => void;
  chapterTitle: string;
  turns: ScriptTurn[];
  onApplyTurnEdit: (turnIndex: number, newText: string) => void;
  onJumpToTurn: (turnIndex: number) => void;
  onNotify: (msg: string) => void;
}

export function LiteraryPolishModal({
  open,
  onClose,
  chapterTitle,
  turns,
  onApplyTurnEdit,
  onJumpToTurn,
  onNotify,
}: LiteraryPolishModalProps) {
  const [auditBusy, setAuditBusy] = useState(false);
  const [llmBusy, setLlmBusy] = useState(false);
  const [llmModel, setLlmModel] = useState('gemini-3.8-flash');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [auditData, setAuditData] = useState<{
    total_words: number;
    echo_count: number;
    echoes: Array<{
      turn_index: number;
      prev_turn_index: number;
      speaker: string;
      word: string;
      prev_word: string;
      distance_words: number;
      turn_text: string;
    }>;
    crutch_words: Array<{ word: string; count: number; per_1k_words: number }>;
    repeated_phrases: Array<{ phrase: string; count: number }>;
  } | null>(null);

  const [editorialSummary, setEditorialSummary] = useState('');
  const [suggestions, setSuggestions] = useState<
    Array<{
      turn_index: number;
      speaker: string;
      issue_kind: string;
      focus_term: string;
      original_text: string;
      suggested_text: string;
      rationale: string;
      applied?: boolean;
      dismissed?: boolean;
    }>
  >([]);

  useEffect(() => {
    if (open && turns.length > 0) {
      setErrorMsg(null);
      setAuditBusy(true);
      void api
        .auditChapterRepetition(turns, 60)
        .then((res) => setAuditData(res))
        .catch((err) => setErrorMsg((err as Error).message))
        .finally(() => setAuditBusy(false));
    }
  }, [open, chapterTitle]); // eslint-disable-line react-hooks/exhaustive-deps

  const handleRunLlmPolish = async () => {
    if (turns.length === 0) return;
    setLlmBusy(true);
    setErrorMsg(null);
    try {
      const res = await api.proposeLiteraryPolish(turns, llmModel, 16);
      setEditorialSummary(res.editorial_summary || '');
      setSuggestions(res.suggestions || []);
      onNotify(`Generated ${res.suggestions.length} surgical ear-first revision suggestions`);
    } catch (err) {
      setErrorMsg((err as Error).message);
    } finally {
      setLlmBusy(false);
    }
  };

  return (
    <ModalDialog
      open={open}
      title={`Literary Clarity & Anti-Repetition Workbench — ${chapterTitle}`}
      onClose={onClose}
      maxWidth="1040px"
    >
      <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
        <div
          style={{
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-strong)',
            borderRadius: 'var(--radius-md)',
            padding: '12px 15px',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: 12,
            flexWrap: 'wrap',
          }}
        >
          <div style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', maxWidth: 620 }}>
            <strong>Non-Destructive Ear-First Polish:</strong> Identifies close-proximity lexical echoes (&le;60 words),
            repeated somatic tics, and breathless clauses before audio rendering. Canonical prose in{' '}
            <code>Novel - The Absolved</code> is never modified.
          </div>

          <div className="control-row">
            <select
              className="select-input"
              value={llmModel}
              onChange={(e) => setLlmModel(e.target.value)}
              aria-label="Frontier Editorial LLM"
            >
              <option value="gemini-3.8-flash">Gemini 3.8 Flash (Fast Ear-First Pass)</option>
              <option value="gemini-2.5-pro">Gemini 2.5 Pro (Deep Literary Pass)</option>
            </select>
            <button
              type="button"
              className="btn btn-primary"
              disabled={llmBusy || turns.length === 0}
              onClick={() => void handleRunLlmPolish()}
            >
              <Sparkles size={13} /> {llmBusy ? 'Analyzing Prose…' : 'Propose Surgical Revisions'}
            </button>
          </div>
        </div>

        {errorMsg && (
          <div style={{ padding: '10px 12px', background: 'rgba(200,80,60,0.12)', color: 'var(--cinnabar)', borderRadius: 6, fontSize: '0.8rem' }}>
            {errorMsg}
          </div>
        )}

        {auditData && (
          <div style={{ display: 'grid', gridTemplateColumns: '1.1fr 1fr', gap: 12 }}>
            <div
              style={{
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-hairline)',
                borderRadius: 'var(--radius-sm)',
                padding: '10px 12px',
              }}
            >
              <div style={{ fontWeight: 600, fontSize: '0.8rem', marginBottom: 6 }}>
                Close-Proximity Lexical Echoes ({auditData.echo_count} detected in {auditData.total_words} words)
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5, maxHeight: 155, overflowY: 'auto' }}>
                {auditData.echoes.slice(0, 18).map((ec, i) => (
                  <div
                    key={i}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      fontSize: '0.75rem',
                      padding: '4px 6px',
                      background: 'var(--bg-surface)',
                      borderRadius: 4,
                    }}
                  >
                    <span>
                      <strong>&ldquo;{ec.prev_word}&rdquo; &rarr; &ldquo;{ec.word}&rdquo;</strong> ({ec.distance_words}w apart · Turn #{ec.turn_index + 1})
                    </span>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        onJumpToTurn(ec.turn_index);
                        onClose();
                      }}
                    >
                      Jump
                    </button>
                  </div>
                ))}
              </div>
            </div>

            <div
              style={{
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-hairline)',
                borderRadius: 'var(--radius-sm)',
                padding: '10px 12px',
              }}
            >
              <div style={{ fontWeight: 600, fontSize: '0.8rem', marginBottom: 6 }}>
                Chapter Crutch-Word &amp; Somatic Density
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 155, overflowY: 'auto' }}>
                {auditData.crutch_words.map((cw) => (
                  <span
                    key={cw.word}
                    className="kind-tag"
                    style={{ fontSize: '0.73rem', padding: '3px 8px' }}
                    title={`${cw.per_1k_words} per 1,000 words`}
                  >
                    {cw.word}: <strong>{cw.count}&times;</strong> ({cw.per_1k_words}/1k)
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}

        {editorialSummary && (
          <div style={{ fontSize: '0.82rem', color: 'var(--text-secondary)', fontStyle: 'italic', padding: '4px 2px' }}>
            <Feather size={13} style={{ verticalAlign: 'middle', marginRight: 6 }} />
            {editorialSummary}
          </div>
        )}

        {suggestions.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, maxHeight: 360, overflowY: 'auto' }}>
            {suggestions
              .filter((s) => !s.dismissed)
              .map((s, idx) => (
                <div
                  key={`${s.turn_index}-${idx}`}
                  style={{
                    background: 'var(--bg-elevated)',
                    border: s.applied ? '1px solid var(--verdigris)' : '1px solid var(--border-hairline)',
                    borderRadius: 'var(--radius-sm)',
                    padding: '11px 14px',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: 8,
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                      <strong>Turn #{s.turn_index + 1} · {s.speaker}</strong>
                      <span className="kind-tag">{s.issue_kind.replace(/_/g, ' ')}</span>
                      {s.focus_term && <code style={{ fontSize: '0.74rem' }}>{s.focus_term}</code>}
                    </div>
                    <div className="control-row">
                      <button
                        type="button"
                        className={`btn btn-sm ${s.applied ? 'btn-verdigris' : 'btn-primary'}`}
                        disabled={s.applied}
                        onClick={() => {
                          onApplyTurnEdit(s.turn_index, s.suggested_text);
                          setSuggestions((prev) =>
                            prev.map((item, j) => (j === idx ? { ...item, applied: true } : item))
                          );
                          onNotify(`Applied polish to Turn #${s.turn_index + 1} (click Save Script in Stage 2 to persist)`);
                        }}
                      >
                        <Check size={12} /> {s.applied ? 'Applied' : 'Accept Edit'}
                      </button>
                      {!s.applied && (
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() =>
                            setSuggestions((prev) =>
                              prev.map((item, j) => (j === idx ? { ...item, dismissed: true } : item))
                            )
                          }
                        >
                          <X size={12} /> Dismiss
                        </button>
                      )}
                    </div>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10, fontFamily: 'var(--font-serif)', fontSize: '0.9rem' }}>
                    <div style={{ padding: '8px 10px', background: 'var(--bg-surface)', borderRadius: 4, opacity: 0.85 }}>
                      <div style={{ fontSize: '0.68rem', fontFamily: 'var(--font-sans)', color: 'var(--text-muted)', marginBottom: 3 }}>
                        CURRENT LINE
                      </div>
                      {s.original_text}
                    </div>
                    <div style={{ padding: '8px 10px', background: 'var(--bg-surface)', borderRadius: 4, borderLeft: '3px solid var(--verdigris)' }}>
                      <div style={{ fontSize: '0.68rem', fontFamily: 'var(--font-sans)', color: 'var(--verdigris)', marginBottom: 3 }}>
                        SUGGESTED EAR-FIRST REVISION
                      </div>
                      {s.suggested_text}
                    </div>
                  </div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{s.rationale}</div>
                </div>
              ))}
          </div>
        )}

        {auditBusy && (
          <div style={{ textAlign: 'center', padding: 14, fontSize: '0.82rem', color: 'var(--text-muted)' }}>
            Scanning chapter lexical echoes…
          </div>
        )}
      </div>
    </ModalDialog>
  );
}

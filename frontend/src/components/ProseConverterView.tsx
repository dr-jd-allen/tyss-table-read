import { useState } from 'react';
import { Sparkles, Wand2 } from 'lucide-react';
import type { LoadedChapter } from '../types';

interface ProseConverterViewProps {
  chapter: LoadedChapter;
  isConverting: boolean;
  onConvert: (opts: { llm_backend: string; trim_bare_attributions: boolean; save_to_vault: boolean }) => void;
}

export function ProseConverterView({ chapter, isConverting, onConvert }: ProseConverterViewProps) {
  const [llmBackend, setLlmBackend] = useState<string>('auto');
  const [trimBare, setTrimBare] = useState<boolean>(true);
  const [saveToVault, setSaveToVault] = useState<boolean>(true);

  const panels = chapter.panels || [];

  return (
    <div className="converter-wrap">
      <div className="converter-banner">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 16, flexWrap: 'wrap' }}>
          <div>
            <h2 style={{ margin: 0, fontFamily: 'var(--font-serif)', fontSize: '1.45rem' }}>
              Stage 1 — Ear-First Prose-to-Script Adaptation
            </h2>
            <p style={{ margin: '5px 0 0', fontSize: '0.85rem', color: 'var(--text-secondary)', maxWidth: 680 }}>
              <strong>{chapter.filename}</strong> is currently canonical/draft literary prose ({panels.length}{' '}
              {panels.length === 1 ? 'panel' : 'panels'}). Adapt it into a speaker-tagged table-read script with{' '}
              <code>[internal]</code> POV thoughts, <code>[telepathic]</code> routing, childhood flashback variants,
              and radio-drama attribution trimming.
            </p>
          </div>

          <button
            id="btn-convert-prose"
            type="button"
            className="btn btn-primary"
            disabled={isConverting}
            onClick={() =>
              onConvert({
                llm_backend: llmBackend,
                trim_bare_attributions: trimBare,
                save_to_vault: saveToVault,
              })
            }
          >
            <Wand2 size={15} />
            {isConverting ? 'Adapting Chapter Script…' : 'Adapt to Ear-First Table-Read Script'}
          </button>
        </div>

        <div className="control-row" style={{ paddingTop: 6, borderTop: '1px solid var(--border-hairline)', gap: 18 }}>
          <label className="field-label" style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
            <span>Adaptation Engine:</span>
            <select
              id="select-llm-backend"
              className="select-input"
              value={llmBackend}
              onChange={(e) => setLlmBackend(e.target.value)}
            >
              <option value="auto">Auto (Best Configured LLM → YTSS Rule Engine)</option>
              <option value="smart_rule_engine">YTSS Deterministic Ear-First Engine (Instant / Offline)</option>
              <option value="claude">Claude (Anthropic API + Vault Context)</option>
              <option value="gemini">Gemini 4 (Interactions API + Vault Context)</option>
              <option value="openai">OpenAI GPT-4o (+ Vault Context)</option>
              <option value="local_llm">Local Ollama / LM Studio (`spinwheel-pc`)</option>
            </select>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: '0.81rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={trimBare}
              onChange={(e) => setTrimBare(e.target.checked)}
            />
            <span>Ear-first radio-drama trim (drop bare &ldquo;Skye said&rdquo; tags, fold tone into [Style])</span>
          </label>

          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: '0.81rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={saveToVault}
              onChange={(e) => setSaveToVault(e.target.checked)}
            />
            <span>Write adapted `.md` to `05_Scenes/Audiobook scripts - The Absolved/`</span>
          </label>
        </div>
      </div>

      {panels.map((panel) => (
        <section key={panel.panel_index} className="panel-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <span className="kind-tag is-prose">Panel {panel.panel_index + 1}</span>
              <span style={{ fontSize: '0.82rem', fontWeight: 600 }}>POV: {panel.pov}</span>
              {panel.flashback_variant && (
                <span className="bus-chip fx_internal">
                  <Sparkles size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  Flashback Variant: {panel.flashback_variant}
                </span>
              )}
            </div>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: '0.75rem', color: 'var(--text-muted)' }}>
              {panel.word_count} words
            </span>
          </div>
          <div className="panel-prose-preview">{panel.prose}</div>
        </section>
      ))}
    </div>
  );
}

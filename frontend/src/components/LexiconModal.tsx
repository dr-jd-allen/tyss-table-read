import { useState } from 'react';
import { Plus, Trash2, Volume2 } from 'lucide-react';
import { api } from '../api';
import type { LexiconEntry } from '../types';
import { ModalDialog } from './ModalDialog';

interface LexiconModalProps {
  open: boolean;
  onClose: () => void;
  entries: LexiconEntry[];
  onEntriesChanged: (entries: LexiconEntry[]) => void;
  onNotify: (msg: string) => void;
}

export function LexiconModal({ open, onClose, entries, onEntriesChanged, onNotify }: LexiconModalProps) {
  const [newTerm, setNewTerm] = useState('');
  const [newPhonetic, setNewPhonetic] = useState('');
  const [newIpa, setNewIpa] = useState('');
  const [testingId, setTestingId] = useState<string | null>(null);

  const handlePreview = async (entry: { id?: string; term: string; phonetic: string }) => {
    const key = entry.id || entry.term;
    setTestingId(key);
    try {
      const res = await api.previewLexiconWord(entry.term, entry.phonetic);
      const audio = new Audio(`/api/media/cache/${res.take.wav_filename}`);
      void audio.play();
    } catch (err) {
      onNotify(`Preview failed: ${(err as Error).message}`);
    } finally {
      setTestingId(null);
    }
  };

  return (
    <ModalDialog
      open={open}
      title="Forgotten Realms, Githyanki & OC Pronunciation Lexicon"
      onClose={onClose}
      maxWidth="920px"
    >
      <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--text-secondary)' }}>
        Non-destructive phonetic overrides: your Obsidian <code>.md</code> scripts remain cleanly spelled (
        <em>Faerûn</em>, <em>Eleah Lovari</em>, <em>crèche K&apos;liir</em>, <em>zalantar</em>), while enabled phonetics
        substitute strictly inside outbound TTS payloads.
      </p>

      <div
        style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr 140px auto',
          gap: 8,
          alignItems: 'end',
          background: 'var(--bg-elevated)',
          padding: 12,
          borderRadius: 'var(--radius-md)',
        }}
      >
        <label className="field-label">
          <span>Term in Markdown</span>
          <input
            type="text"
            className="text-input"
            placeholder="e.g. Elturel"
            value={newTerm}
            onChange={(e) => setNewTerm(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>Phonetic Reading</span>
          <input
            type="text"
            className="text-input mono-input"
            placeholder="e.g. El-tuh-rel"
            value={newPhonetic}
            onChange={(e) => setNewPhonetic(e.target.value)}
          />
        </label>
        <label className="field-label">
          <span>IPA (Optional)</span>
          <input
            type="text"
            className="text-input mono-input"
            placeholder="ɛltəˈrɛl"
            value={newIpa}
            onChange={(e) => setNewIpa(e.target.value)}
          />
        </label>
        <button
          type="button"
          className="btn btn-primary"
          disabled={!newTerm.trim() || !newPhonetic.trim()}
          onClick={async () => {
            const res = await api.upsertLexicon({
              term: newTerm.trim(),
              phonetic: newPhonetic.trim(),
              ipa: newIpa.trim(),
              category: 'Custom Lore',
              notes: '',
              variants: [],
              enabled: true,
            });
            onEntriesChanged(res.entries);
            setNewTerm('');
            setNewPhonetic('');
            setNewIpa('');
            onNotify('Added lexicon rule');
          }}
        >
          <Plus size={14} /> Add Rule
        </button>
      </div>

      <table className="data-table">
        <thead>
          <tr>
            <th>On</th>
            <th>Canonical Spelling</th>
            <th>TTS Phonetic Substitution</th>
            <th>Category</th>
            <th>Test / Actions</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <tr key={entry.id}>
              <td>
                <input
                  type="checkbox"
                  checked={entry.enabled}
                  aria-label={`Enable phonetic substitution for ${entry.term}`}
                  onChange={async (e) => {
                    const res = await api.upsertLexicon({ ...entry, enabled: e.target.checked });
                    onEntriesChanged(res.entries);
                  }}
                />
              </td>
              <td style={{ fontWeight: 600 }}>{entry.term}</td>
              <td>
                <input
                  type="text"
                  className="text-input mono-input"
                  style={{ width: '100%', padding: '4px 7px', fontSize: '0.79rem' }}
                  value={entry.phonetic}
                  onChange={(e) => {
                    const val = e.target.value;
                    const updated = entries.map((x) =>
                      x.id === entry.id ? { ...x, phonetic: val } : x
                    );
                    onEntriesChanged(updated);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') {
                      e.currentTarget.blur();
                    }
                  }}
                  onBlur={async (e) => {
                    const nextPhonetic = e.currentTarget.value.trim();
                    if (!nextPhonetic) return;
                    const res = await api.upsertLexicon({ ...entry, phonetic: nextPhonetic });
                    onEntriesChanged(res.entries);
                    onNotify(`Saved phonetic '${nextPhonetic}' for ${entry.term}`);
                  }}
                />
              </td>
              <td style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{entry.category}</td>
              <td>
                <div className="control-row">
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={testingId === entry.id}
                    onClick={() => void handlePreview(entry)}
                  >
                    <Volume2 size={12} /> {testingId === entry.id ? '…' : 'Audition'}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    aria-label={`Delete ${entry.term}`}
                    onClick={async () => {
                      const res = await api.deleteLexicon(entry.id);
                      onEntriesChanged(res.entries);
                    }}
                  >
                    <Trash2 size={12} />
                  </button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </ModalDialog>
  );
}

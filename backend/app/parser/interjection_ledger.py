from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from app.audio.take_cache import slugify_chapter
from app.parser.prose_adapter import SPEECH_VERB_STYLES
from app.parser.script_md import compute_turn_hash


def _infer_style_fold(clause: str) -> str:
    low = clause.lower()
    for needle, sty in SPEECH_VERB_STYLES:
        if needle in low:
            return sty
    if any(w in low for w in ("quiet", "soft", "low", "murmur", "mutter")):
        return "quiet, murmured"
    if any(w in low for w in ("sharp", "snap", "bite", "flat")):
        return "clipped, sharp"
    if any(w in low for w in ("smile", "dry", "light")):
        return "dry, wryly understated"
    return "measured, expressive"


class InterjectionLedgerStore:
    """
    Stage 1.5 — Intermediate Interjection-Stripping & Editorial Workbench Ledger.
    Persists per-chapter editorial & interjection decisions in MEDIA_PATH/ledgers/<slug>.json
    so JD can audit, filter, restore, strip, merge, or fold narrative interjections at any time.
    """

    def __init__(self, media_path: Path):
        self.media_path = media_path
        self.ledgers_dir = media_path / "ledgers"
        self.ledgers_dir.mkdir(parents=True, exist_ok=True)

    def ledger_path(self, filename: str) -> Path:
        slug = slugify_chapter(filename)
        return self.ledgers_dir / f"{slug}.json"

    def load_or_build_for_script(self, parsed_chapter: dict[str, Any]) -> dict[str, Any]:
        filename = parsed_chapter["filename"]
        path = self.ledger_path(filename)
        turns = parsed_chapter.get("turns", [])

        existing: dict[str, Any] | None = None
        if path.exists():
            try:
                existing = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                existing = None

        # Discover live narrator bridges / interjections inside current script turns
        discovered = self._discover_live_interjections(turns)

        if existing and isinstance(existing.get("items"), list):
            # Merge pre-logged stripped attributions / canon fixes with live script bridges
            by_id: dict[str, dict[str, Any]] = {it["id"]: it for it in existing["items"]}
            ordered_ids: list[str] = [it["id"] for it in existing["items"]]
            for d in discovered:
                if d["id"] not in by_id:
                    by_id[d["id"]] = d
                    ordered_ids.append(d["id"])
                else:
                    # Refresh live turn_index_hint & surrounding context while preserving user action
                    prev = by_id[d["id"]]
                    prev["turn_index_hint"] = d["turn_index_hint"]
                    prev["quote_before"] = d["quote_before"] or prev.get("quote_before", "")
                    prev["quote_after"] = d["quote_after"] or prev.get("quote_after", "")
                    prev["speaker_before"] = d["speaker_before"] or prev.get("speaker_before", "")
                    prev["speaker_after"] = d["speaker_after"] or prev.get("speaker_after", "")

            items = [by_id[i] for i in ordered_ids if i in by_id]
            items.sort(key=lambda x: (int(x.get("turn_index_hint", 9999)), x["id"]))
            ledger = {
                "slug": slugify_chapter(filename),
                "filename": filename,
                "title": parsed_chapter.get("title") or Path(filename).stem,
                "summary_note": existing.get("summary_note", ""),
                "stats": self._compute_stats(items),
                "items": items,
            }
            self.save_ledger(filename, ledger)
            return ledger

        ledger = {
            "slug": slugify_chapter(filename),
            "filename": filename,
            "title": parsed_chapter.get("title") or Path(filename).stem,
            "summary_note": "Auto-extracted mid-dialogue narrator interjections and blocking bridges.",
            "stats": self._compute_stats(discovered),
            "items": discovered,
        }
        self.save_ledger(filename, ledger)
        return ledger

    def save_ledger(self, filename: str, ledger: dict[str, Any]) -> dict[str, Any]:
        ledger["slug"] = slugify_chapter(filename)
        ledger["filename"] = filename
        ledger["stats"] = self._compute_stats(ledger.get("items", []))
        self.ledger_path(filename).write_text(
            json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        return ledger

    def _compute_stats(self, items: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "total": len(items),
            "stripped": sum(1 for x in items if x.get("action") in ("strip_merge", "strip_split", "fold_style")),
            "kept_narrator": sum(1 for x in items if x.get("action") == "keep_narrator"),
            "canon_fixes": sum(1 for x in items if x.get("kind") == "canon_alignment"),
        }

    def _discover_live_interjections(self, turns: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Scan script turns for:
        1. Explicit **NARRATOR**: [Interjecting...] lines (as in JD's Ch. 1 v1.4)
        2. Short (< 26 words) **NARRATOR** beats sandwiched directly between non-narrator dialogue turns
        """
        found: list[dict[str, Any]] = []
        for idx, t in enumerate(turns):
            if t.get("speaker") != "NARRATOR" or t.get("is_heading"):
                continue

            style_low = (t.get("style") or "").lower()
            txt = (t.get("clean_text") or "").strip()
            word_count = len(txt.split())

            prev_t = turns[idx - 1] if idx > 0 else None
            next_t = turns[idx + 1] if idx + 1 < len(turns) else None
            between_dialogue = bool(
                prev_t
                and next_t
                and prev_t.get("speaker") != "NARRATOR"
                and next_t.get("speaker") != "NARRATOR"
            )
            is_explicit_interject = "interject" in style_low

            if not is_explicit_interject and not (between_dialogue and word_count <= 28):
                continue

            spk_before = prev_t["speaker"] if prev_t else ""
            spk_after = next_t["speaker"] if next_t else ""
            q_before = prev_t["clean_text"][:140] if prev_t else ""
            q_after = next_t["clean_text"][:140] if next_t else ""

            key_raw = f"{spk_before}|{txt[:90]}|{spk_after}"
            item_id = "ij_" + hashlib.sha256(key_raw.encode("utf-8")).hexdigest()[:10]
            kind = "interjecting_bridge" if is_explicit_interject else "blocking_beat"

            found.append(
                {
                    "id": item_id,
                    "kind": kind,
                    "action": "keep_narrator",
                    "speaker_before": spk_before,
                    "quote_before": q_before,
                    "original_clause": txt,
                    "edited_narrator_text": txt,
                    "folded_style_cue": _infer_style_fold(txt),
                    "speaker_after": spk_after,
                    "quote_after": q_after,
                    "same_speaker_wrap": bool(spk_before and spk_before == spk_after),
                    "turn_index_hint": idx,
                    "rationale": (
                        "Marked [Interjecting] bridge in script; carries physical action or beat timing."
                        if is_explicit_interject
                        else "Short mid-dialogue narrator blocking beat between character turns."
                    ),
                }
            )
        return found

    def apply_decision_to_turns(
        self,
        filename: str,
        turns: list[dict[str, Any]],
        item_id: str,
        new_action: str,
        edited_narrator_text: str | None = None,
        folded_style_cue: str | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """
        Apply a Stage 1.5 user decision ('keep_narrator', 'strip_merge', 'strip_split', 'fold_style')
        directly to the chapter's turns list and persist the updated ledger!
        """
        path = self.ledger_path(filename)
        if not path.exists():
            raise ValueError(f"Ledger not initialized for {filename}")
        ledger = json.loads(path.read_text(encoding="utf-8"))
        items = ledger.get("items", [])
        target_item = next((it for it in items if it["id"] == item_id), None)
        if not target_item:
            raise ValueError(f"Ledger item not found: {item_id}")

        old_action = target_item.get("action", "keep_narrator")
        if edited_narrator_text is not None:
            target_item["edited_narrator_text"] = edited_narrator_text.strip()
        if folded_style_cue is not None:
            target_item["folded_style_cue"] = folded_style_cue.strip()

        narr_text = target_item.get("edited_narrator_text") or target_item.get("original_clause", "")
        new_turns = [dict(t) for t in turns]

        # Locate matching narrator turn if currently present in turns
        match_idx: int | None = None
        orig_clause = (target_item.get("original_clause") or "").strip().lower()
        edit_clause = narr_text.strip().lower()
        hint = int(target_item.get("turn_index_hint", 0))

        candidates: list[tuple[int, int]] = []
        for i, t in enumerate(new_turns):
            if t.get("speaker") == "NARRATOR":
                ct_low = (t.get("clean_text") or "").strip().lower()
                if ct_low and (ct_low == orig_clause or ct_low == edit_clause or orig_clause[:36] in ct_low):
                    candidates.append((abs(i - hint), i))
        if candidates:
            candidates.sort(key=lambda x: x[0])
            match_idx = candidates[0][1]

        if new_action == "keep_narrator":
            if match_idx is not None:
                # Update narrator text in place
                t_upd = new_turns[match_idx]
                t_upd["clean_text"] = narr_text
                t_upd["spoken_with_tags"] = narr_text
                if "interject" not in (t_upd.get("style") or "").lower():
                    t_upd["style"] = f"Interjecting; {t_upd.get('style', 'measured')}"
                t_upd["content_hash"] = compute_turn_hash("NARRATOR", narr_text, t_upd["style"])
            else:
                # Re-insert narrator bridge near quote_before / turn_index_hint!
                insert_at = min(max(0, hint), len(new_turns))
                qb = (target_item.get("quote_before") or "").strip()[:38].lower()
                if qb:
                    for i, t in enumerate(new_turns):
                        if qb in (t.get("clean_text") or "").lower():
                            # If previously strip_merged, split at quote_after if possible!
                            qa = (target_item.get("quote_after") or "").strip()[:32]
                            full_ct = t.get("clean_text") or ""
                            if qa and qa in full_ct and full_ct.index(qa) > 8:
                                pos = full_ct.index(qa)
                                left_txt = full_ct[:pos].strip()
                                right_txt = full_ct[pos:].strip()
                                t["clean_text"] = left_txt
                                t["spoken_with_tags"] = left_txt
                                t["content_hash"] = compute_turn_hash(t["speaker"], left_txt, t["style"])
                                right_turn = dict(t)
                                right_turn["clean_text"] = right_txt
                                right_turn["spoken_with_tags"] = right_txt
                                right_turn["content_hash"] = compute_turn_hash(
                                    right_turn["speaker"], right_txt, right_turn["style"]
                                )
                                new_turns.insert(i + 1, right_turn)
                            insert_at = i + 1
                            break

                style_str = "Interjecting; brisk narrative beat"
                chash = compute_turn_hash("NARRATOR", narr_text, style_str)
                new_turns.insert(
                    insert_at,
                    {
                        "index": insert_at,
                        "turn_id": f"t{insert_at:04d}_{chash[:8]}",
                        "content_hash": chash,
                        "speaker": "NARRATOR",
                        "raw_speaker": "NARRATOR",
                        "style": style_str,
                        "spoken_with_tags": narr_text,
                        "clean_text": narr_text,
                        "post_pause_ms": 340,
                        "bus": "dialogue",
                        "is_interruption": False,
                        "is_heading": False,
                        "raw_markdown": f"**NARRATOR**: [{style_str}] {narr_text}",
                    },
                )

        elif new_action in ("strip_merge", "strip_split", "fold_style"):
            cue = target_item.get("folded_style_cue") or _infer_style_fold(narr_text)
            if match_idx is not None:
                prev_i = match_idx - 1
                next_i = match_idx + 1
                if new_action == "fold_style":
                    # Fold style cue into next speaker (or previous speaker) before removing narrator beat
                    target_spk_idx = (
                        next_i
                        if (next_i < len(new_turns) and new_turns[next_i]["speaker"] != "NARRATOR")
                        else (prev_i if prev_i >= 0 else None)
                    )
                    if target_spk_idx is not None and cue:
                        st_curr = new_turns[target_spk_idx].get("style", "")
                        if cue.lower() not in st_curr.lower():
                            new_turns[target_spk_idx]["style"] = f"{st_curr}; {cue}".strip("; ")

                if (
                    new_action == "strip_merge"
                    and prev_i >= 0
                    and next_i < len(new_turns)
                    and new_turns[prev_i]["speaker"] == new_turns[next_i]["speaker"]
                    and new_turns[prev_i]["speaker"] != "NARRATOR"
                ):
                    # Merge left + right speech turns of the same character cleanly!
                    left_t = new_turns[prev_i]
                    right_t = new_turns[next_i]
                    merged_clean = f"{left_t['clean_text'].rstrip()} {right_t['clean_text'].lstrip()}".strip()
                    merged_tagged = (
                        f"{left_t.get('spoken_with_tags', left_t['clean_text']).rstrip()} <short pause> "
                        f"{right_t.get('spoken_with_tags', right_t['clean_text']).lstrip()}"
                    ).strip()
                    left_t["clean_text"] = merged_clean
                    left_t["spoken_with_tags"] = merged_tagged
                    left_t["post_pause_ms"] = right_t.get("post_pause_ms", 420)
                    left_t["content_hash"] = compute_turn_hash(left_t["speaker"], merged_clean, left_t["style"])
                    # Delete narrator turn and right turn
                    del new_turns[match_idx : next_i + 1]
                else:
                    # Remove only the narrator interjection turn, keeping adjacent turns split
                    del new_turns[match_idx]
            elif new_action == "fold_style" and old_action != "fold_style":
                # Already stripped; apply style fold to matching quote turn
                qb = (target_item.get("quote_before") or target_item.get("quote_after") or "").strip()[:36].lower()
                if qb and cue:
                    for t in new_turns:
                        if qb in (t.get("clean_text") or "").lower():
                            if cue.lower() not in (t.get("style") or "").lower():
                                t["style"] = f"{t.get('style', '')}; {cue}".strip("; ")
                            break

        # Re-index turns cleanly
        for idx_new, t in enumerate(new_turns):
            t["index"] = idx_new
            ch = compute_turn_hash(t["speaker"], t["clean_text"], t.get("style", ""))
            t["content_hash"] = ch
            t["turn_id"] = f"t{idx_new:04d}_{ch[:8]}"

        target_item["action"] = new_action
        self.save_ledger(filename, ledger)
        return new_turns, ledger

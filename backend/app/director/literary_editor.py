from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from google import genai
from google.genai import types

STOPWORDS_AND_NAMES = {
    "about", "above", "across", "after", "again", "against", "almost", "along", "already",
    "although", "always", "among", "another", "around", "because", "before", "behind",
    "below", "beneath", "beside", "between", "beyond", "could", "couldn", "didn", "doesn",
    "doing", "during", "either", "enough", "every", "everything", "first", "found", "going",
    "having", "herself", "himself", "however", "inside", "instead", "itself", "leave",
    "might", "myself", "neither", "never", "nothing", "often", "other", "others", "outside",
    "perhaps", "quite", "rather", "really", "right", "second", "seemed", "several", "shall",
    "should", "shouldn", "since", "something", "sometimes", "still", "their", "theirs",
    "them", "themselves", "themself", "there", "these", "thing", "things", "think",
    "though", "three", "through", "toward", "towards", "under", "until", "where", "whether",
    "which", "while", "without", "would", "wouldn", "yourself",
    # Canon character & lore names (exempt from lexical echo warnings)
    "skye", "skylark", "amakiir", "eleah", "lovari", "astarion", "ancunin", "shadowheart",
    "jenevelle", "laezel", "gale", "dekarios", "wyll", "ravengard", "karlach", "gortash",
    "enver", "mordecai", "zevlor", "aradin", "halsin", "kagha", "viconia", "raphael",
    "mizora", "elminster", "accretus", "baldur", "waterdeep", "elturel", "chionthar",
    "faerun", "selune", "mystra", "vlaakith", "illithid", "tadpole", "tiefling", "githyanki",
}

CRUTCH_AND_SOMATIC_WORDS = (
    "suddenly", "slightly", "almost", "quietly", "softly", "barely", "merely", "simply",
    "just", "gaze", "eyes", "breath", "exhaled", "inhaled", "nodded", "shrugged",
    "murmured", "whispered", "flickered", "silence", "shadow", "shadows", "moment",
    "throat", "jaw", "knuckles", "stared", "glanced",
)

POLISH_JSON_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "editorial_summary": {"type": "STRING"},
        "suggestions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "turn_index": {"type": "INTEGER"},
                    "issue_kind": {
                        "type": "STRING",
                        "enum": [
                            "lexical_echo",
                            "cadence_clarity",
                            "overused_tic",
                            "redundant_attribution",
                        ],
                    },
                    "focus_term": {"type": "STRING"},
                    "original_text": {"type": "STRING"},
                    "suggested_text": {"type": "STRING"},
                    "rationale": {"type": "STRING"},
                },
                "required": [
                    "turn_index",
                    "issue_kind",
                    "focus_term",
                    "original_text",
                    "suggested_text",
                    "rationale",
                ],
            },
        },
    },
    "required": ["editorial_summary", "suggestions"],
}


def _light_stem(word: str) -> str:
    w = word.lower().strip("'-")
    for suf in ("ingly", "edly", "ness", "ment", "tion", "ing", "ied", "ies", "ed", "ly", "es", "s"):
        if len(w) >= len(suf) + 4 and w.endswith(suf):
            if suf == "ied":
                return w[:-3] + "y"
            if suf == "ies":
                return w[:-3] + "y"
            return w[: -len(suf)]
    return w


def audit_chapter_repetition_and_echoes(
    turns: list[dict[str, Any]],
    echo_window_words: int = 60,
) -> dict[str, Any]:
    """
    Deterministic, zero-cost Ear-First Literary Radar:
      1) Sliding-window lexical echo detector (repeated content stems within `echo_window_words`)
      2) Chapter-wide crutch word & somatic cliché density table
      3) Repeated 3-word phrases across the chapter
    """
    token_stream: list[tuple[str, str, int, str]] = []  # (surface, stem, turn_idx, speaker)
    word_counter: Counter[str] = Counter()
    trigram_counter: Counter[str] = Counter()
    total_words = 0

    for t in turns:
        t_idx = int(t.get("index", 0))
        spk = str(t.get("speaker") or "NARRATOR")
        txt = str(t.get("clean_text") or "")
        words = re.findall(r"[A-Za-zÀ-ÿ']+", txt)
        total_words += len(words)
        low_words = [w.lower().strip("'") for w in words if len(w.strip("'")) >= 2]
        for lw in low_words:
            word_counter[lw] += 1

        for i in range(len(low_words) - 2):
            tri = low_words[i : i + 3]
            if sum(1 for x in tri if x not in STOPWORDS_AND_NAMES and len(x) >= 4) >= 2:
                trigram_counter[" ".join(tri)] += 1

        for w in words:
            clean_w = w.lower().strip("'")
            if len(clean_w) < 5 or clean_w in STOPWORDS_AND_NAMES:
                token_stream.append((w, "", t_idx, spk))
            else:
                token_stream.append((w, _light_stem(clean_w), t_idx, spk))

    # 1. Sliding-window echo detection
    echoes: list[dict[str, Any]] = []
    last_seen: dict[str, tuple[int, int, str]] = {}  # stem -> (stream_pos, turn_idx, surface)
    seen_turn_stem: set[tuple[int, str]] = set()

    for pos, (surf, stem, t_idx, spk) in enumerate(token_stream):
        if not stem or len(stem) < 4:
            continue
        prev = last_seen.get(stem)
        if prev is not None:
            prev_pos, prev_turn_idx, prev_surf = prev
            dist = pos - prev_pos
            if 3 <= dist <= echo_window_words and (t_idx, stem) not in seen_turn_stem:
                seen_turn_stem.add((t_idx, stem))
                turn_txt = str(turns[t_idx].get("clean_text", "")) if t_idx < len(turns) else ""
                echoes.append(
                    {
                        "turn_index": t_idx,
                        "prev_turn_index": prev_turn_idx,
                        "speaker": spk,
                        "word": surf,
                        "prev_word": prev_surf,
                        "stem": stem,
                        "distance_words": dist,
                        "turn_text": turn_txt,
                    }
                )
        last_seen[stem] = (pos, t_idx, surf)

    echoes.sort(key=lambda e: (e["distance_words"], e["turn_index"]))

    # 2. Crutch & somatic tic density
    denom_k = max(0.2, total_words / 1000.0)
    crutch_report = []
    for cw in CRUTCH_AND_SOMATIC_WORDS:
        cnt = word_counter.get(cw, 0)
        if cnt >= 3:
            crutch_report.append(
                {
                    "word": cw,
                    "count": cnt,
                    "per_1k_words": round(cnt / denom_k, 2),
                }
            )
    crutch_report.sort(key=lambda x: (-x["count"], x["word"]))

    # 3. Repeated trigrams (count >= 3)
    repeated_phrases = [
        {"phrase": phr, "count": cnt}
        for phr, cnt in trigram_counter.most_common(18)
        if cnt >= 3
    ]

    return {
        "total_words": total_words,
        "turn_count": len(turns),
        "echo_count": len(echoes),
        "echoes": echoes[:45],
        "crutch_words": crutch_report[:20],
        "repeated_phrases": repeated_phrases,
    }


def propose_llm_ear_first_revisions(
    turns: list[dict[str, Any]],
    settings: dict[str, Any],
    llm_model: str = "gemini-3.8-flash",
    max_suggestions: int = 16,
) -> dict[str, Any]:
    """
    Run a non-destructive Frontier LLM Literary & Ear-First Clarity Pass over a chapter's turns,
    focusing on close-proximity lexical echoes, breathless syntax that trips TTS cadence, and
    overused somatic beats while strictly preserving authorial voice, lore, British spelling,
    and Skye Amakiir's they/them/themself pronouns.
    """
    audit = audit_chapter_repetition_and_echoes(turns)
    api_key = settings.get("gemini_api_key", "")
    if not api_key:
        raise ValueError("GEMINI_API_KEY is required for Frontier LLM Literary Polish.")

    # Select candidate turns around top lexical echoes + unusually dense/long sentences
    candidate_indices: list[int] = []
    for e in audit["echoes"][:24]:
        for idx in (e["prev_turn_index"], e["turn_index"]):
            if 0 <= idx < len(turns) and idx not in candidate_indices:
                candidate_indices.append(idx)
    for t in turns:
        idx = int(t.get("index", 0))
        if len(str(t.get("clean_text", ""))) > 290 and idx not in candidate_indices:
            candidate_indices.append(idx)
        if len(candidate_indices) >= 42:
            break
    candidate_indices.sort()

    excerpt_lines: list[str] = []
    for idx in candidate_indices:
        # Include 1 preceding turn for echo context if not already included
        if idx > 0 and (idx - 1) not in candidate_indices:
            pt = turns[idx - 1]
            excerpt_lines.append(f"[Context Turn #{idx - 1} | {pt.get('speaker')}]: {pt.get('clean_text')}")
        ct = turns[idx]
        excerpt_lines.append(f"[Editable Turn #{idx} | {ct.get('speaker')}]: {ct.get('clean_text')}")

    top_crutches = ", ".join(f"'{c['word']}' ({c['count']}x)" for c in audit["crutch_words"][:10])
    sys_prompt = (
        "You are a senior literary audiobook editor polishing 'The Year of Three Ships Sailing — Book One: The Absolved' "
        "for spoken full-cast performance.\n\n"
        "YOUR GOAL:\n"
        f"- Propose up to {max_suggestions} high-value, surgical line edits on `[Editable Turn #N]` lines ONLY where a real "
        "spoken-ear improvement exists: (1) eliminating jarring close-proximity word echoes ('lexical_echo'), "
        "(2) untangling breathless or ambiguous clauses so TTS prosody lands cleanly ('cadence_clarity'), "
        "(3) varying overused somatic clichés ('overused_tic'), or (4) trimming clumsy spoken attributions ('redundant_attribution').\n"
        "- DO NOT rewrite lines just for the sake of rewriting! Keep 90%+ of each sentence's words intact—swap only the echoed word "
        "or tighten the exact clunky phrase so the author's dark-fantasy literary voice remains unmistakably theirs.\n"
        "- STRICT INVARIANTS:\n"
        "  1. Preserve British English spelling (colour, armour, practised, grey, travelling).\n"
        "  2. Skye Amakiir uses `they/them/themself/their` exclusively—NEVER introduce gendered pronouns for Skye.\n"
        "  3. Preserve all Forgotten Realms / Baldur's Gate 3 proper nouns and Githyanki/Elven terms verbatim.\n"
        "  4. `original_text` must match the turn's current text, and `suggested_text` must be the complete drop-in turn text."
    )

    user_prompt = (
        f"Chapter Overused Words Summary: {top_crutches or 'None notable'}\n\n"
        "Candidate Passages:\n" + "\n".join(excerpt_lines)
    )

    client = genai.Client(api_key=api_key)
    resp = client.models.generate_content(
        model=llm_model,
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=sys_prompt,
            response_mime_type="application/json",
            response_schema=POLISH_JSON_SCHEMA,
            temperature=0.25,
        ),
    )
    parsed = json.loads(resp.text or "{}")
    valid_suggestions: list[dict[str, Any]] = []
    for s in parsed.get("suggestions", []):
        t_idx = int(s.get("turn_index", -1))
        if 0 <= t_idx < len(turns):
            actual_txt = str(turns[t_idx].get("clean_text", "")).strip()
            sugg_txt = str(s.get("suggested_text", "")).strip()
            if sugg_txt and sugg_txt != actual_txt:
                valid_suggestions.append(
                    {
                        "turn_index": t_idx,
                        "speaker": turns[t_idx].get("speaker", "NARRATOR"),
                        "issue_kind": s.get("issue_kind", "lexical_echo"),
                        "focus_term": s.get("focus_term", ""),
                        "original_text": actual_txt,
                        "suggested_text": sugg_txt,
                        "rationale": s.get("rationale", ""),
                    }
                )

    return {
        "model": llm_model,
        "editorial_summary": parsed.get("editorial_summary", ""),
        "suggestions": valid_suggestions[:max_suggestions],
        "audit": audit,
    }

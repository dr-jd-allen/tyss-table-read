from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import yaml


FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---\r?\n?", re.DOTALL)

# Matches "**SPEAKER**:", "**SPEAKER (Setting)**:", "**THE TOME {robust)**:", "**THE WANTING (Creative):**"
SPEAKER_LINE_RE = re.compile(
    r"^\*\*([A-Za-z0-9'’ \-_\(\)\{\}]+?)\*\*\s*(?:\(([^)]*)\))?\s*:\s*(.*)$"
)
# Inside bold colon variant: "**THE WANTING (Creative):** rest"
SPEAKER_INSIDE_BOLD_RE = re.compile(
    r"^\*\*([A-Za-z0-9'’ \-_\(\)\{\}]+?):\*\*\s*(.*)$"
)
# Heading speaker announcement: "# NARRATOR (Robust): [Slow] Title", "### NARRATOR [Compelling] Text", or "## [Strong emphasis] Part One..."
HEADING_RE = re.compile(r"^(#{1,4})\s+(.*)$")
HEADING_SPEAKER_RE = re.compile(
    r"^([A-Z][A-Za-z0-9'’ \-_\(\)\{\}]*?)(?:\s*:\s*|\s+(?=\[))(.*)$"
)

# Bracket tags like [Contextualizing; sensory] or malformed [Pause[]
BRACKET_TAG_RE = re.compile(r"\[([^\[\]]+?)\](?:\[\])?")


def _json_safe_meta(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe_meta(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe_meta(x) for x in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def parse_frontmatter(raw_md: str) -> tuple[dict[str, Any], str]:
    m = FRONTMATTER_RE.match(raw_md)
    if not m:
        return {}, raw_md
    yaml_block = m.group(1)
    body = raw_md[m.end() :]
    try:
        meta = yaml.safe_load(yaml_block) or {}
        if not isinstance(meta, dict):
            meta = {}
        meta = _json_safe_meta(meta)
    except Exception:
        meta = {}
    return meta, body


def detect_note_kind(raw_md: str, rel_path: str = "") -> str:
    """Classify note by actual content into 'webvtt', 'script', or 'prose'."""
    meta, body = parse_frontmatter(raw_md)
    if "WEBVTT" in body[:600] and "<v " in body:
        return "webvtt"

    speaker_hits = 0
    for line in body.splitlines()[:140]:
        s = line.strip()
        if SPEAKER_LINE_RE.match(s) or SPEAKER_INSIDE_BOLD_RE.match(s):
            speaker_hits += 1
        elif s.startswith("#") and "NARRATOR" in s.upper():
            speaker_hits += 1
    if speaker_hits >= 2:
        return "script"
    return "prose"


def is_frontmatter_or_prelude(meta: dict[str, Any], filename: str) -> bool:
    name = Path(filename).name
    if name.startswith(("0.0 ", "0.5 ")):
        return True
    try:
        order = float(meta.get("order", 99))
        if order < 1.0:
            return True
    except (TypeError, ValueError):
        pass
    try:
        ch = float(meta.get("chapter_number", 99))
        if ch < 1.0:
            return True
    except (TypeError, ValueError):
        pass
    return False


def _classify_pause_tag(tag_lower: str) -> int | None:
    """Return pause duration in milliseconds if tag is a pause/beat directive, else None."""
    t = tag_lower.strip()
    if "pause" not in t and t not in ("beat", "short beat", "long beat", "trails off", "trails off pensively"):
        return None
    if "long" in t or "dramatic" in t or "reflective" in t:
        return 1150
    if "short" in t:
        return 340
    if "trails off" in t:
        return 750
    return 650


def _classify_bus(style_str: str) -> str:
    low = style_str.lower()
    if any(k in low for k in ("telepath", "psychic", "mind-link", "illithid", "inside skye")):
        return "fx_telepathy"
    if any(k in low for k in ("internal", "unspoken", "inner thought", "memory echo", "recalled")):
        return "fx_internal"
    return "dialogue"


def _extract_style_and_text(raw_content: str, is_narrator: bool) -> dict[str, Any]:
    """
    Separate leading sustained [Style] tags, inline point-in-time [short pause]/[sigh] cues,
    trailing [Pause] duration, and clean verbatim spoken text.
    """
    text = raw_content.strip()
    # Fix minor vault typos such as [Pause[]
    text = text.replace("[Pause[]", "[Pause]")

    leading_styles: list[str] = []
    while text.startswith("["):
        m = re.match(r"^\[([^\[\]]+?)\]\s*", text)
        if not m:
            break
        tag_val = m.group(1).strip()
        if _classify_pause_tag(tag_val.lower()) is not None and leading_styles:
            # Keep inline pause if we already pulled a style
            break
        if _classify_pause_tag(tag_val.lower()) is None:
            leading_styles.append(tag_val)
            text = text[m.end() :].lstrip()
        else:
            break

    # Check trailing pause tags
    post_pause_ms = 380 if not is_narrator else 480
    while text.endswith("]"):
        m = re.search(r"\s*\[([^\[\]]+?)\]$", text)
        if not m:
            break
        tag_val = m.group(1).strip()
        p_ms = _classify_pause_tag(tag_val.lower())
        if p_ms is not None:
            post_pause_ms = p_ms
            text = text[: m.start()].rstrip()
        elif tag_val.lower() in ("clicking tongue", "sigh", "sighs", "gasp", "laugh", "laughs", "chuckle"):
            # Keep vocal burst tag converted to angle bracket
            text = text[: m.start()].rstrip() + f" <{tag_val.lower()}>"
            break
        else:
            break

    # Inspect remaining inline [tags]: convert pauses/bursts to <...> for Gemini TTS & clean pauses for local/OpenAI,
    # and pull mid-sentence acting style shifts into style notes instead of speaking them aloud!
    inline_styles: list[str] = []

    def _replace_inline_bracket(match: re.Match[str]) -> str:
        val = match.group(1).strip()
        low = val.lower()
        p_ms = _classify_pause_tag(low)
        if p_ms is not None:
            if p_ms >= 1000:
                return " <long pause> "
            if p_ms <= 400:
                return " <short pause> "
            return " <pause> "
        for burst in ("sigh", "gasp", "laugh", "chuckle", "cough", "shudder", "groan"):
            if burst in low:
                inline_styles.append(val)
                return f" <{burst}> "
        # Otherwise it's a mid-line acting note like [emphatically] or [sarcastically]
        inline_styles.append(val)
        return " "

    processed = BRACKET_TAG_RE.sub(_replace_inline_bracket, text)
    processed = re.sub(r"\s{2,}", " ", processed).strip()

    # For non-narrator character dialogue, strip outer wrapping smart/straight quotes
    if not is_narrator:
        if (processed.startswith("“") and processed.endswith("”")) or (
            processed.startswith('"') and processed.endswith('"')
        ):
            # Only strip outer quotes if there isn't an unquoted narrator bridge inside
            inner = processed[1:-1].strip()
            if "”" not in inner and '"' not in inner:
                processed = inner

    # Strip markdown bold/italic asterisks for spoken synthesis while keeping word emphasis readable
    clean_spoken = re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", processed).strip()

    all_styles = leading_styles + [s for s in inline_styles if s.lower() not in ("emphasis", "emphatic", "slight emphasis")]
    style_joined = "; ".join(all_styles) if all_styles else ("narrative, measured" if is_narrator else "natural, in-character")

    is_interruption = (
        any("interrupt" in s.lower() for s in all_styles)
        or clean_spoken.startswith("—")
        or clean_spoken.startswith("--")
    )

    return {
        "style": style_joined,
        "spoken_with_tags": re.sub(r"\*{1,3}([^*]+)\*{1,3}", r"\1", processed).strip(),
        "clean_text": re.sub(r"\s*<[^>]+>\s*", " ", clean_spoken).strip(),
        "post_pause_ms": post_pause_ms,
        "bus": _classify_bus(style_joined),
        "is_interruption": is_interruption,
    }


def compute_turn_hash(speaker: str, clean_text: str, style: str) -> str:
    norm = f"{speaker.upper().strip()}|{style.lower().strip()}|{re.sub(r'\\s+', ' ', clean_text.strip())}"
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def parse_script_markdown(raw_md: str, filename: str = "script.md") -> dict[str, Any]:
    kind = detect_note_kind(raw_md, filename)
    if kind == "webvtt":
        return parse_webvtt_markdown(raw_md, filename)

    meta, body = parse_frontmatter(raw_md)
    turns: list[dict[str, Any]] = []
    last_speaker: str | None = None

    for raw_line in body.splitlines():
        line = raw_line.strip()
        if not line or line == "---" or line.startswith(">") or line == "(no newline at end of file)":
            continue

        # Check markdown headings (spoken title cards / legal boilerplate)
        hm = HEADING_RE.match(line)
        if hm:
            h_content = hm.group(2).strip()
            hsm = HEADING_SPEAKER_RE.match(h_content)
            if hsm and (
                hsm.group(1).upper().startswith("NARRATOR")
                or hsm.group(1).upper().startswith("THE ")
                or hsm.group(1).isupper()
            ):
                raw_spk = re.sub(
                    r"\s*[\(\{](robust|natural|creative)[\)\}]\s*",
                    "",
                    hsm.group(1),
                    flags=re.IGNORECASE,
                ).strip()
                rest = hsm.group(2).strip()
            else:
                raw_spk = "NARRATOR"
                rest = h_content
            parsed = _extract_style_and_text(rest, is_narrator=raw_spk.upper().startswith("NARRATOR"))
            if parsed["clean_text"]:
                turns.append(
                    _make_turn(
                        index=len(turns),
                        raw_speaker=raw_spk,
                        raw_line=line,
                        parsed=parsed,
                        is_heading=True,
                    )
                )
                last_speaker = raw_spk
            continue

        # Check **SPEAKER**: or **SPEAKER:**
        sm = SPEAKER_INSIDE_BOLD_RE.match(line)
        raw_spk = None
        rest = ""
        if sm:
            raw_spk = sm.group(1).strip()
            rest = sm.group(2).strip()
        else:
            sm2 = SPEAKER_LINE_RE.match(line)
            if sm2:
                raw_spk = sm2.group(1).strip()
                extra_paren = sm2.group(2)
                if extra_paren and "continued" not in extra_paren.lower():
                    raw_spk = f"{raw_spk} ({extra_paren.strip()})"
                rest = sm2.group(3).strip()

        if raw_spk:
            # Normalize typos like "THE TOME {robust)" -> "THE TOME"
            raw_spk_clean = re.sub(r"\s*[\(\{](robust|natural|creative)[\)\}]\s*", "", raw_spk, flags=re.IGNORECASE).strip()
            is_narr = raw_spk_clean.upper().startswith("NARRATOR")
            parsed = _extract_style_and_text(rest, is_narrator=is_narr)
            if parsed["clean_text"]:
                turns.append(
                    _make_turn(
                        index=len(turns),
                        raw_speaker=raw_spk_clean,
                        raw_line=line,
                        parsed=parsed,
                        is_heading=False,
                    )
                )
            last_speaker = raw_spk_clean
            continue

        # Continuation paragraph under active speaker (e.g. Ch. 1 line 196 or 0.5 multi-paragraph monologues)
        if last_speaker:
            is_narr = last_speaker.upper().startswith("NARRATOR")
            parsed = _extract_style_and_text(line, is_narrator=is_narr)
            if parsed["clean_text"]:
                turns.append(
                    _make_turn(
                        index=len(turns),
                        raw_speaker=last_speaker,
                        raw_line=line,
                        parsed=parsed,
                        is_heading=False,
                    )
                )

    # Apply automatic negative overlap on previous turn when a turn is marked is_interruption
    for i in range(1, len(turns)):
        if turns[i]["is_interruption"]:
            turns[i - 1]["post_pause_ms"] = -180

    speakers_seen: list[str] = []
    for t in turns:
        if t["speaker"] not in speakers_seen:
            speakers_seen.append(t["speaker"])

    return {
        "filename": filename,
        "kind": "script",
        "is_frontmatter_archived": is_frontmatter_or_prelude(meta, filename),
        "frontmatter": meta,
        "title": meta.get("title") or Path(filename).stem,
        "chapter_number": meta.get("chapter_number"),
        "pov": meta.get("pov"),
        "score": meta.get("score"),
        "score_begin": meta.get("score_begin"),
        "score_end": meta.get("score_end"),
        "speakers": speakers_seen,
        "turn_count": len(turns),
        "turns": turns,
    }


def parse_webvtt_markdown(raw_md: str, filename: str = "vtt.md") -> dict[str, Any]:
    """Import ElevenLabs WEBVTT exports (e.g. '1.1 - the Rendition.md') and coalesce word chunks into turns."""
    meta, body = parse_frontmatter(raw_md)
    cue_re = re.compile(
        r"(\d{2}:\d{2}:\d{2}\.\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2}\.\d{3})\s*\r?\n<v\s+([^>]+)>(.*?)(?=\r?\n\r?\n|\Z)",
        re.DOTALL,
    )
    coalesced: list[tuple[str, str]] = []
    for m in cue_re.finditer(body):
        spk = m.group(3).strip()
        txt = re.sub(r"<break[^>]*/>", " [Pause] ", m.group(4))
        txt = re.sub(r"</?break[^>]*>", " ", txt)
        txt = re.sub(r"\s+", " ", txt).strip()
        if coalesced and coalesced[-1][0] == spk and not txt.startswith("["):
            coalesced[-1] = (spk, f"{coalesced[-1][1]} {txt}".strip())
        else:
            coalesced.append((spk, txt))

    turns: list[dict[str, Any]] = []
    for spk, txt in coalesced:
        is_narr = spk.upper().startswith("NARRATOR")
        parsed = _extract_style_and_text(txt, is_narrator=is_narr)
        if parsed["clean_text"]:
            turns.append(_make_turn(len(turns), spk, f"**{spk}**: {txt}", parsed, False))

    speakers_seen = list(dict.fromkeys(t["speaker"] for t in turns))
    return {
        "filename": filename,
        "kind": "webvtt",
        "is_frontmatter_archived": is_frontmatter_or_prelude(meta, filename),
        "frontmatter": meta,
        "title": meta.get("title") or Path(filename).stem,
        "chapter_number": meta.get("chapter_number"),
        "pov": meta.get("pov"),
        "speakers": speakers_seen,
        "turn_count": len(turns),
        "turns": turns,
    }


def _make_turn(
    index: int,
    raw_speaker: str,
    raw_line: str,
    parsed: dict[str, Any],
    is_heading: bool,
) -> dict[str, Any]:
    spk = raw_speaker.upper().replace("’", "'").strip()
    if spk.startswith("NARRATOR"):
        spk = "NARRATOR"
    return {
        "index": index,
        "turn_id": f"t{index:04d}_{compute_turn_hash(spk, parsed['clean_text'], parsed['style'])[:8]}",
        "content_hash": compute_turn_hash(spk, parsed["clean_text"], parsed["style"]),
        "speaker": spk,
        "raw_speaker": raw_speaker,
        "style": parsed["style"],
        "spoken_with_tags": parsed["spoken_with_tags"],
        "clean_text": parsed["clean_text"],
        "post_pause_ms": parsed["post_pause_ms"],
        "bus": parsed["bus"],
        "is_interruption": parsed["is_interruption"],
        "is_heading": is_heading,
        "raw_markdown": raw_line,
    }


def serialize_turns_to_markdown(frontmatter: dict[str, Any], turns: list[dict[str, Any]]) -> str:
    """Serialize edited turns cleanly back into YTSS Obsidian script markdown."""
    meta_out = dict(frontmatter)
    meta_out["source"] = "YTSS Table-Read Studio — ear-first audiobook script"
    yaml_str = yaml.safe_dump(meta_out, sort_keys=False, allow_unicode=True).strip()

    lines: list[str] = ["---", yaml_str, "---", ""]
    for t in turns:
        spk = t["speaker"]
        style_part = f"[{t['style']}] " if t.get("style") else ""
        pause_ms = int(t.get("post_pause_ms", 450))
        pause_suffix = ""
        if pause_ms >= 1000:
            pause_suffix = " [Long pause]"
        elif pause_ms >= 600:
            pause_suffix = " [Pause]"
        elif 200 <= pause_ms <= 360:
            pause_suffix = " [Short pause]"

        txt = t.get("clean_text", "").strip()
        if t.get("is_heading"):
            lines.append(f"## {style_part}{txt}{pause_suffix}")
        elif spk == "NARRATOR":
            lines.append(f"**NARRATOR**: {style_part}{txt}{pause_suffix}")
        elif t.get("bus") == "fx_internal":
            lines.append(f"**{spk}**: {style_part}*{txt}*{pause_suffix}")
        else:
            lines.append(f"**{spk}**: {style_part}“{txt}”{pause_suffix}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"

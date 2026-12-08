from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from app.parser.script_md import parse_frontmatter, parse_script_markdown, serialize_turns_to_markdown


KNOWN_SPEAKER_CUES: list[tuple[str, list[str]]] = [
    ("GORTASH", ["gortash", "councillor", "enver"]),
    ("RHYS AMAKIIR", ["rhys", "lord rhys", "their father", "dark elf"]),
    ("REYN AMAKIIR", ["reyn", "lady reyn", "lady amakiir", "their mother"]),
    ("SHADOWHEART", ["shadowheart", "the cleric", "half-elf cleric"]),
    ("LAE'ZEL", ["lae'zel", "lae’zel", "the gith", "githyanki"]),
    ("ASTARION", ["astarion", "pale elf", "the elf", "vampire"]),
    ("GALE", ["gale", "wizard of waterdeep"]),
    ("WYLL", ["wyll", "ravengard", "the blade"]),
    ("KARLACH", ["karlach", "cliffgate"]),
    ("ELEAH", ["eleah", "lovari", "sorceress"]),
    ("MORDECAI", ["mordecai", "archivist"]),
    ("MINDFLAYER", ["mindflayer", "mind flayer", "illithid", "squelched"]),
    ("KAGHA", ["kagha", "first druid"]),
    ("ZEVLOR", ["zevlor"]),
    ("SKYE", ["skye", "amakiir", "skylark"]),
]

BARE_ATTRIBUTION_RE = re.compile(
    r"^(?:[A-Z][A-Za-z'’ ]+|he|she|they)\s+"
    r"(?:said|replied|asked|answered|added|continued|offered|responded|murmured|muttered|croaked|pleaded|stammered|conceded|instructed)\s*[.,]?$",
    re.IGNORECASE,
)

SPEECH_VERB_STYLES: list[tuple[str, str]] = [
    ("stammer", "stammering, hesitant"),
    ("croak", "raspy, dry croak"),
    ("plead", "pleading, urgent"),
    ("squelch", "telepathic; wet, hypnotic croon"),
    ("hiss", "hissing, sharp"),
    ("whisper", "whispered, intimate"),
    ("chuckle", "low, incredulous chuckle"),
    ("scoff", "scoffing, sardonic"),
    ("snarl", "snarling, fierce"),
    ("shudder", "trembling, unnerved"),
    ("concede", "measured, diplomatic"),
    ("instruct", "gruff, unspoken emotion"),
    ("bellow", "raw agony"),
]


def split_prose_into_panels(raw_md: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Split a prose chapter note into reviewable scene panels by --- horizontal dividers."""
    meta, body = parse_frontmatter(raw_md)
    cleaned_lines: list[str] = []
    in_callout = False
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("> [!"):
            in_callout = True
            continue
        if in_callout:
            if s.startswith(">"):
                continue
            in_callout = False
        cleaned_lines.append(line)

    cleaned_body = "\n".join(cleaned_lines).strip()
    raw_panels = re.split(r"\n\s*---\s*\n", cleaned_body)
    pov_list = [p.strip() for p in str(meta.get("pov", "Skye")).split(";") if p.strip()]

    panels: list[dict[str, Any]] = []
    for idx, p_text in enumerate(raw_panels):
        p_stripped = p_text.strip()
        if not p_stripped:
            continue
        panel_pov = _infer_panel_pov(p_stripped, pov_list, idx)
        is_flashback = _detect_flashback_context(p_stripped, meta)
        panels.append(
            {
                "panel_index": idx,
                "pov": panel_pov,
                "flashback_variant": is_flashback,
                "word_count": len(p_stripped.split()),
                "prose": p_stripped,
            }
        )
    return meta, panels


def _infer_panel_pov(panel_text: str, pov_list: list[str], idx: int) -> str:
    first_para = panel_text.split("\n\n")[0][:300].lower()
    for candidate, cues in KNOWN_SPEAKER_CUES:
        if any(p.lower() in candidate.lower() or candidate.lower() in p.lower() for p in pov_list):
            if any(c in first_para for c in cues):
                return candidate
    if idx < len(pov_list):
        up = pov_list[idx].upper()
        return "SKYE" if "SKYE" in up else up
    return "SKYE" if not pov_list else pov_list[0].upper()


def _detect_flashback_context(panel_text: str, meta: dict[str, Any]) -> str | None:
    low = panel_text[:900].lower()
    if "barely sixteen" in low or "amakiir estate glittered" in low:
        return "SKYE (AGE 16)"
    if "wyll was ten" in low:
        return "WYLL (AGE 10)"
    if "they were a child again" in low and "accretus" in low:
        return "SKYE (CHILD)"
    return None


def _detect_speaker_from_context(
    context_text: str,
    prev_para: str,
    last_dialogue_speaker: str | None,
    active_pov: str,
    flashback_variant: str | None,
) -> tuple[str, str]:
    """Infer speaker and acting style from surrounding attribution clause."""
    ctx_low = context_text.lower()

    # Infer delivery style from speech verbs or adjectives
    inferred_style = "natural, expressive"
    for needle, sty in SPEECH_VERB_STYLES:
        if needle in ctx_low:
            inferred_style = sty
            break
    if "neutral tone" in ctx_low:
        inferred_style = "guarded, forced neutrality"
    elif "condescension" in ctx_low:
        inferred_style = "unctuous, dripping with condescension"
    elif "defiance" in ctx_low:
        inferred_style = "steady, quiet defiance"
    elif "acerbit" in ctx_low:
        inferred_style = "dry, acerbic rasp"

    # Explicit named entity in attribution clause
    for spk, cues in KNOWN_SPEAKER_CUES:
        for cue in cues:
            if re.search(rf"\b{re.escape(cue)}\b", ctx_low):
                chosen = flashback_variant if (spk == "SKYE" and flashback_variant and "SKYE" in flashback_variant) else spk
                return chosen, inferred_style

    # Pronoun clues when Skye (they/them) speaks vs gendered interlocutor (he/she)
    if re.search(r"\b(they|their|themself)\b", ctx_low) and active_pov == "SKYE":
        return (flashback_variant or "SKYE"), inferred_style

    # Look back at previous paragraph for speaker introduction, or alternate conversational turn
    prev_low = prev_para.lower()
    candidates_in_prev = [
        spk for spk, cues in KNOWN_SPEAKER_CUES if any(re.search(rf"\b{re.escape(c)}\b", prev_low) for c in cues)
    ]
    active_skye = flashback_variant or active_pov
    if last_dialogue_speaker:
        other_candidates = [c for c in candidates_in_prev if c != last_dialogue_speaker]
        if other_candidates:
            c0 = other_candidates[0]
            return (flashback_variant if c0 == "SKYE" and flashback_variant else c0), inferred_style
        if last_dialogue_speaker != active_skye:
            return active_skye, inferred_style

    if candidates_in_prev:
        c0 = candidates_in_prev[0]
        return (flashback_variant if c0 == "SKYE" and flashback_variant else c0), inferred_style

    return active_skye, inferred_style


def deterministic_ear_first_convert(
    raw_md: str,
    filename: str,
    trim_bare_attributions: bool = True,
) -> dict[str, Any]:
    """
    Zero-key deterministic NLP Ear-First Radio-Drama Converter tailored for YTSS prose:
    - Preserves title headings as Narrator announcements
    - Segments quoted dialogue onto character voices and trims bare "Skye said" tags
    - Routes ***bold-italic*** telepathy to DREAM GUARDIAN [Telepathic]
    - Routes standalone *italicized thoughts* to POV [Internal] or recalled speaker [Memory echo]
    - Keeps mid-sentence *italicized indirect quotes* seamlessly with NARRATOR
    """
    meta, panels = split_prose_into_panels(raw_md)
    script_lines: list[str] = []

    book_title = meta.get("book", "The Absolved")
    ch_num = meta.get("chapter_number", "")
    ch_title = meta.get("title") or Path(filename).stem
    if ch_num:
        script_lines.append(f"## [Weighty; measured] Chapter {ch_num}: {ch_title} [Long pause]")
        script_lines.append("")

    quote_split_re = re.compile(r"(“[^”]+”|\"[^\"]+\")")

    for panel in panels:
        pov = panel["pov"]
        fb_variant = panel["flashback_variant"]
        pov_style = {
            "KARLACH": "Grounded, wry, visceral",
            "SHADOWHEART": "Guarded, liturgical, quiet tension",
            "ASTARION": "Sardonic, nocturnal, razor-sharp",
            "WYLL": "Earnest, atmospheric, restrained",
            "KAGHA": "Austere, taut, sylvan",
        }.get(pov, "Contextualizing; sensory; dark-fantasy literary")

        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", panel["prose"]) if p.strip()]
        last_speaker: str | None = None
        prev_para = ""

        for para in paragraphs:
            # Skip duplicate markdown chapter headings
            if para.startswith("#"):
                h_txt = para.lstrip("#").strip()
                if h_txt.lower() in (ch_title.lower(), f"chapter {ch_num}: {ch_title}".lower()) or "book one" in h_txt.lower():
                    continue

            # Detect childhood flashback trigger inside a single-panel chapter (e.g., Ch. 4 Accretus study)
            if "they were a child again" in para.lower() and "accretus" in para.lower():
                fb_variant = "SKYE (CHILD)"
            elif "sang in skye" in para.lower() and fb_variant == "SKYE (CHILD)":
                fb_variant = None

            # 1. Check ***bold-italic*** telepathy (e.g. Ch. 3 Dream Guardian)
            if "***" in para:
                parts = re.split(r"(\*\*\*[^*]+\*\*\*)", para)
                for pt in parts:
                    pt_s = pt.strip()
                    if not pt_s:
                        continue
                    if pt_s.startswith("***") and pt_s.endswith("***"):
                        inner = pt_s.strip("*").strip()
                        script_lines.append(f"**DREAM GUARDIAN**: [Telepathic; calm, ancient authority] *{inner}* [Pause]")
                    else:
                        script_lines.append(f"**NARRATOR**: [{pov_style}] {pt_s}")
                script_lines.append("")
                prev_para = para
                continue

            # 2. Check standalone italicized paragraph (*Find the others.* or *You like them. Don't you?*)
            whole_italic = re.match(r"^\*([^*]+)\*\s*(.*)$", para)
            if whole_italic and "“" not in para and '"' not in para:
                thought_txt = whole_italic.group(1).strip()
                tail_txt = whole_italic.group(2).strip()
                # Is it a recalled quote from another speaker ("she had said" / "given as a comfort" / question to POV)?
                if any(k in tail_txt.lower() for k in ("she had said", "he had said", "given that as a comfort", "nobody knew that")):
                    echo_spk = "SKYE" if "nobody knew that" in tail_txt.lower() else pov
                    script_lines.append(f"**{echo_spk}**: [Memory echo; intimate] *{thought_txt}* [Short pause]")
                    if tail_txt and not (trim_bare_attributions and BARE_ATTRIBUTION_RE.match(tail_txt)):
                        script_lines.append(f"**NARRATOR**: [{pov_style}] {tail_txt}")
                elif "told themself" in tail_txt.lower() or not tail_txt:
                    spk_voice = fb_variant or pov
                    script_lines.append(f"**{spk_voice}**: [Internal; unspoken] *{thought_txt}* [Pause]")
                    if tail_txt and not trim_bare_attributions:
                        script_lines.append(f"**NARRATOR**: [{pov_style}] {tail_txt}")
                else:
                    # Emphasis opener inside narration (e.g. "*Eleah.* Grief crashed over Skye...")
                    script_lines.append(f"**{fb_variant or pov}**: [Internal; pained whisper] *{thought_txt}* [Short pause]")
                    script_lines.append(f"**NARRATOR**: [{pov_style}] {tail_txt}")
                script_lines.append("")
                prev_para = para
                continue

            # 3. Paragraph with spoken quotes (“...” or "...")
            if "“" in para or '"' in para:
                tokens = [t.strip() for t in quote_split_re.split(para) if t.strip()]
                non_quote_ctx = " ".join(t for t in tokens if not (t.startswith(("“", '"'))))
                spk, sty = _detect_speaker_from_context(
                    non_quote_ctx, prev_para, last_speaker, pov, fb_variant
                )
                if spk == "MINDFLAYER":
                    sty = f"Telepathic; {sty}"
                for tok in tokens:
                    if tok.startswith(("“", '"')) and tok.endswith(("”", '"')):
                        spoken = tok[1:-1].strip()
                        pause_cue = "[Pause]" if spoken.endswith(("?", "...", "…", "!")) else "[Short pause]"
                        script_lines.append(f"**{spk}**: [{sty}] “{spoken}” {pause_cue}")
                        last_speaker = spk
                    else:
                        # Ear-first trim: drop bare "Skye said," / "she croaked." while keeping genuine descriptive action!
                        cleaned_beat = tok.strip(" ,—")
                        if not cleaned_beat:
                            continue
                        if trim_bare_attributions and BARE_ATTRIBUTION_RE.match(cleaned_beat):
                            continue
                        if len(cleaned_beat.split()) <= 3 and any(
                            v in cleaned_beat.lower() for v in ("said", "asked", "replied", "croaked", "pleaded", "conceded")
                        ) and trim_bare_attributions:
                            continue
                        # Ensure beat starts capitalized and ends cleanly
                        beat_out = cleaned_beat[0].upper() + cleaned_beat[1:]
                        if beat_out[-1] not in ".!?…:":
                            beat_out += "."
                        script_lines.append(f"**NARRATOR**: [{pov_style}] {beat_out}")
                script_lines.append("")
                prev_para = para
                continue

            # 4. Pure third-person narration (note: mid-sentence *italicized indirect quotes* stay smoothly on NARRATOR!)
            script_lines.append(f"**NARRATOR**: [{pov_style}] {para} [Pause]")
            script_lines.append("")
            prev_para = para

    out_meta = dict(meta)
    out_meta["source"] = f"YTSS Table-Read Studio — Ear-First Adaptation from {filename}"
    body_md = "\n".join(script_lines)
    full_md = f"---\n{ _safe_yaml(out_meta) }\n---\n\n{body_md.strip()}\n"
    parsed = parse_script_markdown(full_md, filename)
    parsed["adapted_markdown"] = full_md
    parsed["panels"] = panels
    parsed["engine_used"] = "smart_rule_engine"
    return parsed


def _safe_yaml(meta: dict[str, Any]) -> str:
    import yaml

    return yaml.safe_dump(meta, sort_keys=False, allow_unicode=True).strip()


def build_vault_context_prompt(vault_path: Path, prose_text: str) -> str:
    """Gather CLAUDE.md rules and relevant 02_Characters/*.md profiles for LLM Stage-1 adaptation."""
    claude_rules = ""
    claude_md = vault_path / "CLAUDE.md"
    if claude_md.exists():
        claude_rules = "\n".join(claude_md.read_text(encoding="utf-8", errors="ignore").splitlines()[:18])

    char_notes: list[str] = []
    chars_dir = vault_path / "02_Characters"
    if chars_dir.exists():
        low_prose = prose_text.lower()
        for cf in sorted(chars_dir.glob("*.md")):
            if "Index" in cf.name or "Template" in cf.name:
                continue
            first_token = cf.stem.split()[0].lower().replace("’", "'")
            if first_token in low_prose:
                snippet = cf.read_text(encoding="utf-8", errors="ignore")[:700]
                char_notes.append(f"### {cf.stem}\n{snippet}")

    return (
        "You are adapting a chapter of 'The Year of Three Ships Sailing — Book One: The Absolved' "
        "into an ear-first full-cast table-read audiobook script in Obsidian Markdown.\n\n"
        "MANDATORY RULES:\n"
        "1. Format every spoken turn strictly as: **SPEAKER**: [Acting style; subtext] Text [Pause]\n"
        "2. Use **NARRATOR** for third-person descriptive prose, subtly matching tone to the panel's POV.\n"
        "3. EAR-FIRST RADIO-DRAMA TRIM: Drop redundant bare dialogue attributions ('Skye said', 'she replied') "
        "when distinct character voices make the speaker unmistakable; fold speech-manner verbs ('hissed', 'stammered') "
        "into the character's [Style] tag, while keeping rich physical/sensory action beats on **NARRATOR**.\n"
        "4. Direct italicized POV thoughts become **POV_CHARACTER**: [Internal; unspoken] *thought*\n"
        "5. Telepathy (***...*** or mindflayer psychic speech) includes 'Telepathic;' inside [Style].\n"
        "6. Mid-sentence italicized memory clauses stay unbroken inside **NARRATOR**; standalone recalled lines "
        "use the original speaker with [Memory echo; ...].\n"
        "7. For childhood flashbacks (e.g. 16-year-old Skye, childhood Skye, 10-year-old Wyll), tag speaker as "
        "**SKYE (AGE 16)**, **SKYE (CHILD)**, **WYLL (AGE 10)**, etc.\n"
        f"\nVAULT CANON RULES:\n{claude_rules}\n\nCHARACTER SHEETS:\n" + "\n\n".join(char_notes[:6])
    )


async def convert_prose_to_script(
    raw_md: str,
    filename: str,
    vault_path: Path,
    settings: dict[str, Any],
    llm_backend: str = "auto",
    trim_bare_attributions: bool = True,
) -> dict[str, Any]:
    """
    Convert prose chapter markdown into an ear-first table-read script using the requested LLM
    (claude, gemini, openai, local_llm) with automatic graceful fallback to the deterministic NLP rule engine.
    """
    meta, panels = split_prose_into_panels(raw_md)
    sys_prompt = build_vault_context_prompt(vault_path, raw_md)

    chosen = llm_backend
    if chosen == "auto":
        if settings.get("gemini_api_key"):
            chosen = "gemini"
        elif settings.get("anthropic_api_key"):
            chosen = "claude"
        elif settings.get("openai_api_key"):
            chosen = "openai"
        else:
            chosen = "smart_rule_engine"

    if chosen == "smart_rule_engine":
        return deterministic_ear_first_convert(raw_md, filename, trim_bare_attributions)

    adapted_panels: list[str] = []
    llm_error: str | None = None

    try:
        for panel in panels:
            user_prompt = (
                f"Adapt Panel {panel['panel_index'] + 1} (POV: {panel['pov']}, "
                f"Flashback Variant: {panel['flashback_variant'] or 'None'}, "
                f"Trim bare dialogue tags: {trim_bare_attributions}). "
                "Output ONLY the Markdown speaker turn lines (**SPEAKER**: [Style] ...), no YAML frontmatter or commentary:\n\n"
                f"{panel['prose']}"
            )
            if chosen == "gemini":
                from google import genai

                client = genai.Client(api_key=settings["gemini_api_key"])
                interaction = client.interactions.create(
                    model=settings.get("gemini_llm_model", "gemini-4-hydrogen"),
                    system_instruction=sys_prompt,
                    input=user_prompt,
                )
                adapted_panels.append((interaction.output_text or "").strip())
            elif chosen == "claude":
                import anthropic

                aclient = anthropic.AsyncAnthropic(api_key=settings["anthropic_api_key"])
                msg = await aclient.messages.create(
                    model=settings.get("anthropic_llm_model", "claude-sonnet-4-5"),
                    max_tokens=4096,
                    system=sys_prompt,
                    messages=[{"role": "user", "content": user_prompt}],
                )
                adapted_panels.append(msg.content[0].text.strip())
            elif chosen in ("openai", "local_llm"):
                from openai import AsyncOpenAI

                base_url = settings["local_llm_base_url"] if chosen == "local_llm" else None
                api_key = "local" if chosen == "local_llm" else settings["openai_api_key"]
                model_name = (
                    settings["local_llm_model"]
                    if chosen == "local_llm"
                    else settings.get("openai_llm_model", "gpt-4o")
                )
                oclient = AsyncOpenAI(api_key=api_key, base_url=base_url)
                resp = await oclient.chat.completions.create(
                    model=model_name,
                    messages=[
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                )
                adapted_panels.append((resp.choices[0].message.content or "").strip())
    except Exception as exc:
        llm_error = f"{chosen} unavailable ({exc}); used built-in YTSS Ear-First Rule Engine."
        result = deterministic_ear_first_convert(raw_md, filename, trim_bare_attributions)
        result["llm_fallback_notice"] = llm_error
        return result

    out_meta = dict(meta)
    out_meta["source"] = f"YTSS Table-Read Studio — Ear-First Adaptation ({chosen})"
    ch_num = meta.get("chapter_number", "")
    ch_title = meta.get("title") or Path(filename).stem
    header = f"## [Weighty; measured] Chapter {ch_num}: {ch_title} [Long pause]\n\n" if ch_num else ""
    full_md = f"---\n{_safe_yaml(out_meta)}\n---\n\n{header}" + "\n\n".join(adapted_panels).strip() + "\n"
    parsed = parse_script_markdown(full_md, filename)
    parsed["adapted_markdown"] = full_md
    parsed["panels"] = panels
    parsed["engine_used"] = chosen
    return parsed

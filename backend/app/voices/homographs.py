from __future__ import annotations

import re

# Nouns/adjectives that follow adjective 'minute' (/maɪˈnjuːt/ = tiny, subtle)
_MINUTE_ADJ_FOLLOWERS = {
    "relaxation", "shift", "shifts", "detail", "details", "fraction", "fractions",
    "tremor", "tremors", "change", "changes", "crack", "cracks", "flaw", "flaws",
    "adjustment", "adjustments", "trace", "traces", "movement", "movements",
    "amount", "amounts", "degree", "degrees", "particle", "particles",
    "variation", "variations", "hesitation", "pause", "flicker", "twitch",
    "gesture", "difference", "differences", "sign", "signs", "muscle", "muscles",
    "sound", "sounds", "drop", "drops", "inspection", "examination", "precision",
    "care", "scrutiny", "alteration", "fracture", "vibrations", "vibration",
    "imperfection", "imperfections", "portion", "portions", "fragment", "fragments",
}

_MINUTE_TIME_PRECEDERS = re.compile(
    r"\b(?:for\s+a|nearly\s+a|part\s+of\s+a|half\s+a|wait\s+a|just\s+a|in\s+a|"
    r"one|last|next|every\s+single|another|each\s+passing)\s+$",
    flags=re.IGNORECASE,
)


def _match_case(word: str, replacement: str) -> str:
    if word.isupper():
        return replacement.upper()
    if word and word[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


def disambiguate_homographs_for_tts(text: str, provider: str = "qwen_clone") -> tuple[str, list[str]]:
    """
    Contextually disambiguate English heterographs (e.g., 'minute' = tiny vs 60s,
    'wound' = coiled/walked vs injury, 'tear' = rip vs weep, 'bow' = waist bow vs archery,
    'lead' = metal vs guide) strictly for outbound local TTS synthesis payloads.
    Never modifies canonical manuscript or UI display text.
    """
    if not text or not provider.startswith(("qwen", "local_kokoro")):
        return text, []

    applied: list[str] = []
    out = text

    # 1. minutely -> mynewtly (/maɪˈnjuːtli/)
    pat_minutely = re.compile(r"\b(minutely)\b", flags=re.IGNORECASE)
    if pat_minutely.search(out):
        out = pat_minutely.sub(lambda m: _match_case(m.group(1), "mynewtly"), out)
        applied.append("minutely->mynewtly")

    # 2. minute (/maɪˈnjuːt/ = tiny/subtle vs /ˈmɪnɪt/ = 60 seconds)
    pat_minute = re.compile(r"\b(minute)\s+([A-Za-z]+)\b", flags=re.IGNORECASE)

    def _repl_minute(m: re.Match[str]) -> str:
        w_min = m.group(1)
        w_next = m.group(2).lower()
        prefix = out[: m.start()]
        if _MINUTE_TIME_PRECEDERS.search(prefix):
            return m.group(0)
        if w_next in _MINUTE_ADJ_FOLLOWERS:
            if "minute(adj)->mynewt" not in applied:
                applied.append("minute(adj)->mynewt")
            return f"{_match_case(w_min, 'mynewt')} {m.group(2)}"
        return m.group(0)

    out = pat_minute.sub(_repl_minute, out)

    # Also handle predicative adjective 'minute' ("the difference was minute", "so minute as to be")
    pat_minute_pred = re.compile(
        r"\b(so|too|very|almost\s+imperceptibly|exceedingly|remarkably|infinitely)\s+(minute)\b",
        flags=re.IGNORECASE,
    )
    if pat_minute_pred.search(out):
        out = pat_minute_pred.sub(lambda m: f"{m.group(1)} {_match_case(m.group(2), 'mynewt')}", out)
        if "minute(adj)->mynewt" not in applied:
            applied.append("minute(adj)->mynewt")

    # 3. wound (/waʊnd/ = past of wind vs /wuːnd/ = injury)
    pat_wound_dir = re.compile(
        r"\b(wound)\s+(up|down|around|round|through|along|across|tight|tightly|tighter|"
        r"its\s+way|his\s+way|her\s+way|their\s+way)\b",
        flags=re.IGNORECASE,
    )
    if pat_wound_dir.search(out):
        out = pat_wound_dir.sub(lambda m: f"{_match_case(m.group(1), 'wownd')} {m.group(2)}", out)
        applied.append("wound(verb)->wownd")

    # 4. tear / tears (/tɛər/ = rip vs /tɪər/ = weeping)
    pat_tear_rip = re.compile(
        r"\b(to|will|would|could|can|cannot|can't|can’t|might|shall|should|must|did|didn't|didn’t|"
        r"do|don't|don’t)\s+(tear)\b",
        flags=re.IGNORECASE,
    )
    if pat_tear_rip.search(out):
        out = pat_tear_rip.sub(lambda m: f"{m.group(1)} {_match_case(m.group(2), 'tair')}", out)
        applied.append("tear(rip)->tair")

    pat_tear_part = re.compile(
        r"\b(tear|tears)\s+(apart|away|open|down|through|into|off|free|loose)\b",
        flags=re.IGNORECASE,
    )
    if pat_tear_part.search(out):
        def _repl_tp(m: re.Match[str]) -> str:
            w = m.group(1)
            rep = "tairs" if w.lower().endswith("s") else "tair"
            return f"{_match_case(w, rep)} {m.group(2)}"
        out = pat_tear_part.sub(_repl_tp, out)
        if "tear(rip)->tair" not in applied:
            applied.append("tear(rip)->tair")

    pat_tears_weep = re.compile(
        r"\b(tears)\s+(stung|fell|rolled|slipped|pricked|burned|blurred|filled|welled|streamed|dried|stained)\b",
        flags=re.IGNORECASE,
    )
    if pat_tears_weep.search(out):
        out = pat_tears_weep.sub(lambda m: f"{_match_case(m.group(1), 'teers')} {m.group(2)}", out)
        applied.append("tears(weep)->teers")

    pat_tear_noun_weep = re.compile(
        r"\b(saw|wiped|shed|single|lone|glistening|solitary|unshed)\s+(?:(a|the)\s+)?(tear)\b",
        flags=re.IGNORECASE,
    )
    if pat_tear_noun_weep.search(out):
        def _repl_tw(m: re.Match[str]) -> str:
            mid = f"{m.group(2)} " if m.group(2) else ""
            return f"{m.group(1)} {mid}{_match_case(m.group(3), 'teer')}"
        out = pat_tear_noun_weep.sub(_repl_tw, out)
        applied.append("tear(weep)->teer")

    # 5. bow (/baʊ/ = waist bow / ship's bow -> 'bough' vs /boʊ/ = archery weapon)
    pat_waist_bow = re.compile(
        r"\b(ironic|theatrical|declamatory|mock|mocking|slight|small|deep|courtly|formal|"
        r"polite|stiff|shallow|low|curt|grand|sweeping|little|inclined)\s+(bow)\b",
        flags=re.IGNORECASE,
    )
    if pat_waist_bow.search(out):
        out = pat_waist_bow.sub(lambda m: f"{m.group(1)} {_match_case(m.group(2), 'bough')}", out)
        applied.append("bow(waist)->bough")

    pat_ship_bow = re.compile(r"\b(bow)\s+of\s+the\s+(ship|vessel|boat|skiff|galley|barge)\b", flags=re.IGNORECASE)
    if pat_ship_bow.search(out):
        out = pat_ship_bow.sub(lambda m: f"{_match_case(m.group(1), 'bough')} of the {m.group(2)}", out)
        if "bow(waist)->bough" not in applied:
            applied.append("bow(prow)->bough")

    # 6. lead (/lɛd/ = heavy metal vs /liːd/ = guide)
    pat_lead_metal = re.compile(
        r"\b(molten|heavy\s+as|made\s+of|turned\s+to|lined\s+with|cast\s+in)\s+(lead)\b",
        flags=re.IGNORECASE,
    )
    if pat_lead_metal.search(out):
        out = pat_lead_metal.sub(lambda m: f"{m.group(1)} {_match_case(m.group(2), 'led')}", out)
        applied.append("lead(metal)->led")

    # 7. live (/laɪv/ = adjective vs /lɪv/ = verb)
    pat_live_adj = re.compile(
        r"\b(a|the|two|three)\s+(live)\s+(wire|wires|coal|coals|ember|embers|flame|target|targets|prey|bait|specimen)\b",
        flags=re.IGNORECASE,
    )
    if pat_live_adj.search(out):
        out = pat_live_adj.sub(lambda m: f"{m.group(1)} {_match_case(m.group(2), 'lyve')} {m.group(3)}", out)
        applied.append("live(adj)->lyve")

    return out, applied

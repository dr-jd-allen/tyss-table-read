"""Local, read-only analysis of Studio script directions. Never loads models."""
import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path
import re
import tempfile
import webbrowser

from app.parser.script_md import parse_script_markdown


def key(value):
    return " ".join(re.findall(r"\w+", value.casefold().replace("’", "'").replace("'", "").replace("_", " ")))


def vocabulary(path):
    source = json.loads(path.read_text(encoding="utf-8-sig"))
    profiles = {}
    for speaker, roles in source.items():
        if not key(speaker) or key(speaker) in profiles:
            raise ValueError(f"Ambiguous speaker: {speaker}")
        profiles[key(speaker)] = {}
        for role, phrases in roles.items():
            if not role.strip() or not isinstance(phrases, list) or not phrases or not all(
                isinstance(p, str) and key(p) for p in phrases
            ):
                raise ValueError(f"Expected directions for {speaker} / {role}")
            profiles[key(speaker)][role] = {key(p) for p in phrases}
    return profiles


def suggest(turn, profiles):
    """Only explicit directions can nominate a prototype. Never infer from dialogue."""
    roles = profiles.get(key(turn["speaker"]))
    if roles is None:
        return None
    cue = key(turn.get("style") or "")
    if cue in ("", "natural in character", "neutral", "natural"):
        return {"status": "default", "matches": {}}
    matches = {role: sorted(p for p in phrases if f" {p} " in f" {cue} ")
               for role, phrases in roles.items()}
    matches = {role: hits for role, hits in matches.items() if hits}
    if re.search(r"\b(no|not|never|without|instead|less|avoid|isnt|dont)\b", cue):
        status = "check negation"
    elif not matches:
        status = "unmapped"
    elif len(matches) > 1:
        status = "mixed"
    elif cue in next(iter(matches.values())):
        status = "matched"
    else:
        status = "partial"
    return {"status": status, "matches": matches}


def scan(files, profiles):
    rows = []
    for file in files:
        script = parse_script_markdown(file.read_text(encoding="utf-8-sig"), file.name)
        for number, turn in enumerate(script["turns"], 1):
            result = suggest(turn, profiles)
            if result:
                rows.append(dict(result, chapter=file.name, number=number,
                                 turn_id=turn.get("turn_id"), speaker=turn["speaker"],
                                 direction=turn.get("style", ""), text=turn["clean_text"]))
    return rows


def report(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["status"] not in ("default", "matched"):
            groups[row["speaker"], row["status"], key(row["direction"])].append(row)
    out = ["""<!doctype html><meta charset="utf-8"><title>Voice direction review</title>
    <style>body{font:16px/1.5 system-ui;margin:4% auto;max-width:1050px;padding:0 24px;color:#193137}
    h1,h2{font-family:Georgia}summary{cursor:pointer;padding:10px;background:#ecf5f2}
    details{margin:6px 0}article{border-left:3px solid #529986;padding:8px 16px;margin:12px}
    small{color:#466268}p{margin:6px 0}</style><h1>Voice direction review</h1>
    <p>Suggestions from script directions only. Check the delivery by ear before adding a reference.
    No voice selections or recordings have changed.</p>"""]
    out.append(f"<h2>{len(rows)} turns · {sum(map(len, groups.values()))} to check</h2>")
    if not rows:
        out.append("No matching cast members. Check the speaker names and use adapted Markdown scripts.")
    for speaker in sorted({r["speaker"] for r in rows}):
        subset = [r for r in rows if r["speaker"] == speaker]
        counts = Counter(r["status"] for r in subset)
        out.append(f"<h3>{escape(speaker)} · {len(subset)} turns</h3>" +
                   " · ".join(f"{n} {status}" for status, n in counts.most_common()))
    out.append("<h2>Repeated directions first</h2>")
    for (speaker, status, _), examples in sorted(groups.items(), key=lambda item: -len(item[1])):
        n = len(examples)
        out.append(f'<details><summary>{n} × {escape(speaker)} · {escape(examples[0]["direction"])} · {status}</summary>')
        out.extend(example(r) for r in examples)
        out.append("</details>")
    out.append("<details><summary>Matched and default turns in script order</summary>")
    out.extend(example(r) for r in rows if r["status"] in ("default", "matched"))
    return "\n".join(out) + "</details>"


def example(row):
    reason = " / ".join(f"{role} ({', '.join(hits)})" for role, hits in row["matches"].items())
    label = f'{row["chapter"]} · #{row["number"]} · {row["speaker"]} · {row["direction"]}'
    return (f'<article><small>{escape(label)}</small><p>{escape(row["text"])}</p>'
            f'<b>{escape(reason or row["status"])}</b></article>')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scripts", type=Path, nargs="+")
    parser.add_argument("--map", type=Path, default=Path(__file__).with_suffix(".json"))
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    files = []
    for path in args.scripts:
        if path.is_dir():
            files.extend(sorted(path.glob("*.md")))
        elif path.is_file() and path.suffix.lower() == ".md":
            files.append(path)
        else:
            parser.error(f"Expected an adapted script or folder: {path}")
    if not files:
        parser.error("No Markdown files found")
    rows = scan(list(dict.fromkeys(files)), vocabulary(args.map))
    dest = Path(tempfile.mkdtemp(prefix="tyss-voice-map-"))
    (dest / "suggestions.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    page = dest / "review.html"
    page.write_text(report(rows), encoding="utf-8")
    print(page)
    if args.open:
        webbrowser.open(page.as_uri())

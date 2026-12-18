"""Build a local listening index. No audio is copied, moved, or uploaded."""
import argparse
import ast
from collections import defaultdict
from html import escape
import json
from pathlib import Path
import tempfile
import webbrowser

CAST = set("""astarion shadowheart laezel gale wyll karlach gortash aradin zevlor
kagha viconia elminster ulder_ravengard damays nymessa arabella mattis mol
locke komira dream_guardian mindflayer intellect_devourer""".split())


def anchors():
    source = Path(__file__).resolve().parents[1] / "app/affect/prototypes.py"
    out = {}
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "AffectivePrototype":
            fields = {k.arg: k.value.value for k in node.keywords if isinstance(k.value, ast.Constant)}
            out[fields["clip_id"]] = fields
    return out


def build(media, cast, limit=3):
    known = anchors()
    index = json.loads((media / "project/clip_bank_index.json").read_text(encoding="utf-8-sig"))
    groups = defaultdict(list)
    seen = set()
    for who, clips in index["by_character"].items():
        if who not in cast:
            continue
        for c in clips:
            file = (media / c["rel_media_path"]).resolve()
            if not file.is_relative_to(media.resolve()) or not file.is_file() or file in seen:
                continue
            if file.suffix.lower() not in {".wav", ".mp3", ".flac", ".ogg"}:
                continue
            seen.add(file)
            proto = known.get(c["clip_id"], {})
            if proto and proto["character_id"] != who:
                continue
            label = proto.get("label")
            tags = [label] if label else c.get("moods") or ["unclassified"]
            seconds = float(c.get("duration_sec") or 0)
            text = proto.get("verbatim_transcript") or c.get("transcript") or ""
            for tag in set(tags):
                groups[who, tag].append(dict(
                    clip=c["clip_id"], source="pilot" if label else "filename hint",
                    seconds=seconds, text=text, url=file.as_uri(),
                    eligible=bool(text.strip()) and 2.2 <= seconds <= 10.6,
                    score=float(c.get("suitability_score") or 0)))
    parts = ['''<!doctype html><meta charset="utf-8"><title>Companion auditions</title>
    <style>body{max-width:880px;margin:3rem auto;padding:0 20px;color:#223641;background:#faf8f1;font:16px/1.55 system-ui}
    h1,h2{font:32px Georgia}summary{padding:12px;background:#e4ebe6;cursor:pointer}
    details{margin-bottom:6px}article{border-bottom:1px solid #ddd;padding:1rem}audio{width:100%}
    small{color:#465c60}</style><h1>Companion auditions</h1>
    <p>Pilot labels identify existing anchors. Filename hints only suggest where to listen.
    Check delivery and transcript by ear. The same clip can appear under several hints.
    Eligibility checks only duration and presence of text.</p>''']
    if not groups:
        parts.append("No playable indexed clips found for this cast.")
    for who in sorted({w for w, _ in groups}):
        parts.append(f"<h2>{escape(who.title())}</h2>")
        for _, tag in sorted(pair for pair in groups if pair[0] == who):
            clips = sorted(groups[who, tag], key=lambda c: (not c["eligible"], -c["score"], c["clip"]))
            eligible = sum(c["eligible"] for c in clips)
            parts.append(f"<details><summary>{escape(tag)} · {eligible} eligible / {len(clips)} total</summary>")
            for i, c in enumerate(clips):
                if i == limit:
                    parts.append("<details><summary>More takes</summary>")
                state = "eligible" if c["eligible"] else "check duration or transcript"
                parts.append(f"""<article><small>{c['source']} · {escape(c['clip'])} · {c['seconds']:.2f}s · {state}</small>
                <p>{escape(c['text'])}</p><audio controls preload="none" src="{escape(c['url'])}"></audio></article>""")
            if len(clips) > limit:
                parts.append("</details>")
            parts.append("</details>")
    return "\n".join(parts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, default=Path(r"C:\neuroprint\tyss-media"))
    parser.add_argument("--cast", nargs="+", default=CAST)
    args = parser.parse_args()
    page = Path(tempfile.mkdtemp(prefix="tyss-auditions-")) / "auditions.html"
    page.write_text(build(args.media, set(args.cast)), encoding="utf-8")
    print(page)
    webbrowser.open(page.as_uri())

"""Caption cues: script text matched onto word timings (spelling from the script, timing from the
transcriber), 2-4 words per cue, breaks on punctuation and gaps, merged so none flashes under 0.7 s."""
import difflib, re


def _tok(s):
    return re.sub(r"[^a-z0-9']", "", s.lower())


def script_words(script_text):
    from .scriptfmt import parse_script
    _, beats = parse_script(script_text)
    out = []
    for b in beats:
        for it in b["items"]:
            if it["kind"] in ("say", "vo"):
                out += it["text"].split()
    return out


def cues(word_list, script_text=None, min_dur=0.7, max_words=4, gap=0.45):
    ws = [dict(w) for w in word_list if w.get("w")]
    if script_text:  # take spelling/punctuation from the script where the words line up
        sw = script_words(script_text)
        sm = difflib.SequenceMatcher(a=[_tok(w["w"]) for w in ws], b=[_tok(x) for x in sw], autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
                for k in range(i2 - i1):
                    ws[i1 + k]["w"] = sw[j1 + k]
    out, cur = [], []
    for w in ws:
        if cur and (len(cur) >= max_words or w["s"] - cur[-1]["e"] > gap or cur[-1]["w"][-1:] in ".?!,"):
            out.append(cur)
            cur = []
        cur.append(w)
    if cur:
        out.append(cur)
    res = [{"at": c[0]["s"], "end": c[-1]["e"], "text": " ".join(x["w"] for x in c)} for c in out]
    merged = []
    for c in res:
        if merged and (c["end"] - c["at"] < min_dur or merged[-1]["end"] - merged[-1]["at"] < min_dur) \
                and c["at"] - merged[-1]["end"] < gap and len((merged[-1]["text"] + " " + c["text"]).split()) <= max_words + 2:
            merged[-1] = {"at": merged[-1]["at"], "end": c["end"], "text": merged[-1]["text"] + " " + c["text"]}
        else:
            merged.append(c)
    for a, b in zip(merged, merged[1:]):  # hold each cue until the next starts if the gap is tiny
        if 0 < b["at"] - a["end"] < 0.25:
            a["end"] = b["at"]
    for c in merged:
        c["at"], c["end"] = round(c["at"], 3), round(max(c["end"], c["at"] + 0.3), 3)
    return {"cues": merged}

"""Regression tests for drama-studio faces: the face lock is a candid in-scene phone photo (not a gray-studio
passport portrait); derived stills keep the same person, place and light; sheets keep headless body panels.
Offline, zero paid calls.

  uv run python tests/regressions_090_faces_test.py
"""
import asyncio, json, os, pathlib, re, shutil, sys, tempfile

TMP = pathlib.Path(tempfile.mkdtemp(prefix="ds-090-"))
os.environ.update({"DRAMA_STUDIO_HOME": str(TMP / "home"), "DRAMA_STUDIO_OFFLINE": "1"})
os.environ.pop("OPENAI_API_KEY", None)

from mcp import Client  # noqa: E402
from drama_studio import builders, server  # noqa: E402

N = {"pass": 0}
DOG_MOM = "a tired mom in her 40s whose old dog is slowing down"


def ok(cond, label, extra=""):
    print(("PASS " if cond else "FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        sys.stdout.flush()
        os._exit(1)
    N["pass"] += 1


def res(r):
    if getattr(r, "structured_content", None):
        d = r.structured_content
        return d.get("result", d) if isinstance(d, dict) and set(d) == {"result"} else d
    return json.loads(r.content[0].text)


def test_face_lock():
    r = builders.character_prompts("Dana", DOG_MOM)
    fl = r["prompts"]["face_lock"]
    p = fl["prompt"]
    print("---- example face lock ----\n" + p + "\n---------------------------")
    low = p.lower()
    ok(fl["aspect_ratio"] == "9:16", "0.9 face_lock defaults to 9:16")
    ok("gray" not in low.replace("gray daylight", "") and "studio background" not in low and "passport" not in low
       and "50mm" not in low, "0.9 no gray studio / passport portrait wording", p[:200])
    paras = [x for x in p.split("\n\n") if x.strip()]
    ok(len(paras) >= 5, "0.9 face lock is a short multi-paragraph prompt", str(len(paras)))
    ok("a tired woman in her 40s" in p and not re.search(r"\bmom\b", low) and "worn out" in p,
       "0.9 who + what she feels right now (neutral role words, intention)", paras[0])
    ok("leaning against the kitchen counter" in p, "0.9 what she is doing in the moment", paras[1])
    ok("Vertical 9:16" in p and "iPhone" in p and "friend" in p and "head and shoulders" in low and "sharp" in p,
       "0.9 framing: vertical, phone camera by a friend, head and shoulders sharp")
    ok("kitchen" in p and "dog bed" in p and p.count(",") >= 4, "0.9 lived-in place picked from the description, with "
       "concrete details (pet detail added)")
    ok("overhead kitchen light" in p and "window" in p, "0.9 real available light")
    ok(all(w in low for w in ("pores", "flyaway", "noise", "not retouched", "not a studio photo", "not a stock photo",
                              "no cinematic color grading")), "0.9 anti-polish line")
    ok(builders.NEG_STILL in low and "no readable text" in low, "0.9 NEG_STILL + no readable text kept")
    ok(r["setting_source"] == "guessed from the description" and any("setting=" in n for n in r["notes"]),
       "0.9 guessed setting is flagged with a hint to pass setting=")
    ok(builders.CANDID in r["rules"], "0.9 rules say candid phone photo, never gray studio")


def test_given_setting():
    place = "a cramped laundromat at night, humming dryers, a plastic chair, a vending machine, a basket of towels"
    r = builders.character_prompts("Tom", "a man in his 30s, stubble", setting=place,
                                   moment="he is watching his phone, waiting for a text back", kind="face_lock")
    p = r["prompts"]["face_lock"]["prompt"]
    ok(place in p and "kitchen" not in p and r["setting_source"] == "given" and "notes" not in r,
       "0.9 setting= is used as the place verbatim", p)
    ok("Right now: he is watching his phone" in p, "0.9 moment= is the feeling/doing line")
    r2 = builders.character_prompts("Al", "a retired grandpa, 70s", kind="face_lock")
    p2 = r2["prompts"]["face_lock"]["prompt"]
    ok("armchair" in p2 and " he " in p2 and " she " not in p2, "0.9 place + pronouns follow the character", p2[:300])
    r3 = builders.character_prompts("Kim", "a nurse, 50s", kind="face_lock")
    ok("break room" in r3["prompts"]["face_lock"]["prompt"], "0.9 job picks its own place")
    r4 = builders.character_prompts("Jo", "Jo, 30s, curly hair", kind="face_lock")
    ok("living room" in r4["prompts"]["face_lock"]["prompt"] and " they " in r4["prompts"]["face_lock"]["prompt"],
       "0.9 no clue -> a lived-in apartment, neutral pronouns")


def test_derived():
    r = builders.character_prompts("Dana", DOG_MOM, wardrobe="faded green hoodie")
    pr = r["prompts"]
    ok(set(pr) == {"face_lock", "profile", "outfit"}, "0.9 kind=all = face lock + profile + outfit")
    ok(all("same place" in pr[k]["prompt"] and "gray" not in pr[k]["prompt"] for k in ("profile", "outfit")),
       "0.9 profile + outfit: same place and light, no gray backdrop")
    ok("cropped below the chin so no face is visible" in pr["outfit"]["prompt"], "0.9 outfit plate stays headless")
    fb = builders.character_prompts("Dana", DOG_MOM, kind="full_body")["prompts"]["full_body"]
    ok(fb["image_urls"] == ["<face lock URL>"] and "same place" in fb["prompt"] and "head to shoes" in fb["prompt"]
       and "her in" in fb["prompt"], "0.9 full body: image-to-image from the face lock, same place/light")
    sh = builders.character_prompts("Dana", DOG_MOM, kind="sheet")["prompts"]["sheet"]
    ok("headless" in sh["prompt"] and sh["prompt"].count("headless") == 2 and "only face" in sh["prompt"]
       and "gray" not in sh["prompt"], "0.9 sheet: headless body panels, one face, no gray")
    fb2 = builders.character_prompts("Rob", "a young dad with a beard", kind="full_body")["prompts"]["full_body"]
    ok("fit him in" in fb2["prompt"], "0.9 object pronoun follows the character")


def test_helpers():
    ok(builders.neutral_person(DOG_MOM) == "a tired woman in her 40s whose old dog is slowing down"
       and builders.neutral_person("tired mom, 40s") == "a tired woman, 40s"
       and builders.neutral_person("a young dad with a beard") == "a young man with a beard"
       and builders.neutral_person("Mark's mother, 60s, silver bob") == "a woman, 60s, silver bob",
       "0.9 neutral_person: no doubled article ('a tired a woman')")
    r = builders.character_prompts("Leah", "a woman, 30s, flat stomach", kind="face_lock")
    p = r["prompts"]["face_lock"]["prompt"]
    ok("flat stomach" not in p and "past the hips" in p, "0.9 no_bump still applies to the face lock")


async def test_tool():
    server.enable_local_mode()
    async with Client(server.mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
        t = tools["build_character_prompt"]
        props = t.input_schema["properties"]
        ok(all(k in props for k in ("setting", "scene", "moment")) and "gray background" not in t.description
           and "iPhone" in t.description, "0.9 tool has setting / scene / moment and no gray-studio description")
        place = "a small balcony with chipped tiles, a drying rack of socks, two potted tomatoes, a folding chair"
        d = res(await c.call_tool("build_character_prompt", {"name": "Ana", "description": "a woman, 20s",
                                                             "scene": place, "kind": "face_lock"}))
        ok(place in d["prompts"]["face_lock"]["prompt"] and d["setting_source"] == "given",
           "0.9 scene= alias reaches the face lock")
        sh = res(await c.call_tool("start_here", {"stage": "refs"}))
        ok("setting" in sh["current"]["do"] and "candid" in sh["current"]["do"], "0.9 start_here refs step: setting "
           "+ candid phone photo")
        md = (pathlib.Path(server.__file__).parent / "content" / "method.md").read_text()
        ok("gray background" not in md and "setting" in md, "0.9 method.md describes the new flow")


def main():
    test_face_lock()
    test_given_setting()
    test_derived()
    test_helpers()
    asyncio.run(test_tool())
    print(f"ALL PASS ({N['pass']} checks)")
    shutil.rmtree(TMP, ignore_errors=True)


if __name__ == "__main__":
    main()

# Ideation guide: from research to idea cards to the script

Goal: ideas grounded in evidence (ads that are working, real stories, real buyer words, the member's own results),
picked by the member, and still their own story. Everything is free except the optional ScrapeCreators key.

research workspace -> research_digest -> generate_ideas -> write the cards -> save_ideas -> review_ideas -> script

## 1. The research workspace
Everything lands in `<project>/research/` (hosted: the member's own data folder):

| Folder / file | Made by | What it holds |
|---|---|---|
| `ads/<source>/<slug>/ads.json` + `board.md` | `scrape_ads` | competitor ads, ranked, with `why` per ad |
| `breakdowns/ad-<id>/` (and `<slug>/`) | `scrape_ads fetch_top=N`, `breakdown_ad` | shots, frames, transcript, BREAKDOWN.md |
| `stories/stories.json` | `find_stories` (with project_dir) | real stories, drama score, engines |
| `product.json` | `research_product` | buyer phrases, objections, pain points, occasions |
| `results/results.json` + `results.md` | `import_results` | the member's own ad results, ranked |
| `competitors.json` | `competitors action=save` | brands + keywords to watch |
| `DIGEST.md` + `digest.json` | `research_digest` | the evidence brief, every item cited |
| `IDEAS.md` + `ideas.json` | `save_ideas`, `review_ideas` | idea cards, decisions, notes |

## 2. The digest
`research_digest` turns the workspace into one short brief. Every item gets an id and a citation:
- **B** = a breakdown (fetch_top / breakdown_ad): competitor DRAMA-ad breakdowns come first and are the primary
  inspo; cited by the Ad Library link (brand, days live, copies), never an expiring media URL
- **A** = a competitor ad (drama first, promos left out, copies of one creative and identical copy shown once, failed
  fetches dropped; proof score, days live, copies, flags, its breakdown when fetched)
- **S** = a real story (title, engines, url)
- **Q** = buyer words, objections, pain points (product.json / FACTS)
- **R** = the member's results (import_results, STYLE.md worked / failed)
It also lists **gaps** (no ads yet, no results yet...). Fill the ones that matter before ideas.

## 3. Write the cards (generate_ideas)
Good idea = a stranger gets the hook in 2 seconds (someone shouting, accusing, throwing or storming in, with the
reason in the line); the product causes the turn; a viewer wants it for herself or for someone she looks after (a
partner, a parent, a kid, a pet). Learn structure from the competitor drama ads; never copy their story.

`generate_ideas n=10` returns the evidence and the schema. Each card needs a title, a logline and hooks; anything else
(engine, beats, buyer, why with evidence ids...) is kept and shown in IDEAS.md. `save_ideas` rejects only a broken
card or one too close to a reference transcript / ad copy, and warns on claims not in FACTS or on the never-say list.

How to read the evidence:
- An ad **live a long time with many copies** is paying for itself: study its hook type, length and structure.
- **new_and_scaling** (launched in the last 2 weeks, 5+ copies) is a fresh winner the brand is pushing right now.
- **long_form** (60 s+, 3 min+ even more) ads that run long are the drama format working in the category.
- The member's own **R** items beat anything else: lean on what worked for them, avoid what failed.

## 4. The member picks (review_ideas)
`review_ideas action=show` gives the cards to show and an `ask` list. Use your clarify / ask tool with buttons:
approve / tweak (say what) / reject per card, or the "pick your top 3" shortcut. Never decide for the member. Record
with `review_ideas action=decide decisions=[{id, decision, note}]`. Tweak cards: rewrite them, save_ideas, show again.

## 5. Into the script
`start_here stage=script` lists the approved ideas. Write `SCRIPT.md` from one approved card (its engine, hooks and
the evidence behind it) on the remix_plan skeleton of the closest breakdown, then `originality_check` against the
reference transcripts and `script_check` until no FAIL, then Stop 1.

## 6. Close the loop
After the ad runs 7 and 14 days, paste the results table into `import_results` (any platform: an ads manager export,
a creator or affiliate dashboard; open the dashboard yourself and copy the table, no login automation). Log what
worked and failed to STYLE.md. The next digest and the next ideas use it.

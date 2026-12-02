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
`generate_ideas n=10` returns the evidence, the schema and the rules. Write exactly n cards:

- **title**, **engine** (drama://story-engines), **logline** (who wants what, what's in the way, how it turns)
- **hooks**: 3 options. **Hook 1 is a cold open** in the middle of the conflict at its loudest, in the first 2 seconds,
  on screen with people: `{line, action}` = the spoken words (a shout, an accusation, a jarring line) and the physical
  action (something thrown, slammed, grabbed or broken; someone storming in or being thrown out). Not a prop or
  establishing shot, not narration about the past, not a quiet moment: an envelope on a counter is not a hook.
  Hooks 2-3 are alternatives; at least one of them is also a shout or a physical action. save_ideas rejects calm hooks.
- extra fields (beats, outline...) are kept and shown in IDEAS.md
- **why**: points that cite evidence ids, e.g. `{"point": "long-running ads open on a calm accusation", "cite": ["A1", "A3"]}`
- **product_role** (the job the product does in the story), **cast**, **setting**, **length_s**, **risk** (notes)
- The BUY, not just the drama:
  - **buyer**: who in the audience buys after watching, a broad group ("daughters 30-45 buying for their mom"), not a
    narrow situation ("women who were cheated on")
  - **purchase_trigger**: the story moment that makes her want it, for herself or someone (a gift that lands, a
    matching set, a message she'd want to wear)
  - **who_it_is_for**: self, or gift: for whom
  - **product_is_plot**: true only if the story can't work without the product (it causes the turn or the payoff)
- Order the cards by buy strength first, drama second. Let the story motivate the offer when it can (buy 2 get 1:
  she buys matching ones for her sisters).

Rules (save_ideas enforces them):
1. At most 2 cards per engine. Spread across engines.
2. At least 2 cards outside the member's usual engines (STYLE.md). Engines competitors aren't using are good picks.
3. Every card cites evidence that exists in the digest, including at least one competitor drama-ad breakdown (a B
   marked DRAMA, or an A that has one) when the digest has one. No evidence, no card.
3b. buyer, purchase_trigger, who_it_is_for and product_is_plot are required. Warnings (not errors): product_is_plot
   false, a narrow buyer with no gift / self-purchase path, a product type or material that isn't in FACTS, a hit on
   the brand pack's never-say list.
4. Never reuse a reference ad's or a post's story, people, setting, evidence object or lines. Take structure, pacing
   and proof patterns only. save_ideas runs originality_check against every breakdown transcript and saved ad copy.
5. Claims only from FACTS / the brand pack.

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

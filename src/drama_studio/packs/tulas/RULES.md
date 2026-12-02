# Tulas brand rules (drama-studio brand pack "tulas")

## Do
- Say the brand TOO-lus (like "toolas"), never too-LAHS.
- Ads are submitted as video only (the brand writes the post copy): the brand name Tulas, "Morse code necklace" and the offer must be spoken or shown in the video itself.
- Close: the character speaks naturally in one flowing thought about what the necklace means to her, with Tulas, the offer (buy 2 get 1 free, free shipping) and "links below" woven in.
- Proof: only 1,700+ five-star reviews (4.97 stars), kept inside a character's own sentence.
- Say "a name, initials or a date".
- Attach the real product photos (refs/product/) as refs for every shot that shows the necklace: the real piece is delicate (ultra-thin chain, a short ~3 cm bead cluster).
- Beauty over bead accuracy (nobody reads the beads): show the name as an edit label; don't rely on the model to render readable Morse.
- The gift box costs extra: you may show it.
- Offer (tulas.co): half off plus Buy 2, Get 1 Free (mix and match any Tulas items), free worldwide shipping, lifetime warranty.

## Don't
- Don't close on a list of sales lines.
- Don't quote a dollar price or a customer count.
- Don't say the gift box is included.
- Don't give a letter count.
- Don't invent materials or reviews.

## Never say
<!-- script_check warns on these when this pack is active (STYLE.md has `- Brand pack: tulas`). One per line: what not
     to say, then `pattern:` = the regex it checks in spoken lines, VO and on-screen text (case-insensitive). -->
- Dollar prices. pattern: `\$\s?\d+(?:[.,]\d+)*|\b\d+(?:\.\d{2})?\s?(?:dollars|bucks|usd)\b`
- Customer counts. pattern: `\b\d[\d,.]*\s*(?:k|thousand|million)?\+?\s+(?:happy\s+|satisfied\s+|loyal\s+)?(?:customers|buyers|orders|women|people|sold)\b`
- "Gift box included". pattern: `\bgift ?box(?:es)?\b[^.!?]{0,30}\b(?:included|free)\b|\bfree gift ?box|\b(?:comes?|arrives?|ships?) (?:with|in) (?:a|the|its own|their own) gift ?box|\bincludes? (?:a|the) gift ?box`
- Letter counts. pattern: `\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty)\s+(?:letters|characters)\b`
- Invented materials. pattern: `\b(?:solid|real|pure)\s+(?:gold|silver)\b|\b(?:9|10|14|18|22|24)\s?(?:k|kt|karat|carat)\b|\bsterling\b|\b925\b|\bplatinum\b|\btitanium\b|\bstainless steel\b|\bgold[- ]filled\b|\bvermeil\b`
- Invented reviews (any review count or star rating other than 1,700+ / 4.97). pattern: `(?<![\d,.])(?!1,?700\b)\d[\d,.]*k?\+?\s+(?:five[- ]star\s+|5[- ]star\s+)?(?:reviews|ratings)\b|(?<![\d,.])(?!4\.97\b)[0-5](?:\.\d+)?\s+stars?\b`

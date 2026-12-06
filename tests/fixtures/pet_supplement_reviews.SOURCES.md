# pet_supplement_reviews.txt: where the text came from

Real buyer text for one dog-supplement brand, collected 2026-12-05 for the product-agnostic research test
(tests/regressions_090_agnostic_test.py). Nothing was written or edited except trimming: leading/trailing "..." on
snippets removed, one-to-two-word reviews dropped, duplicates removed.

1. Amazon product pages, "Customers say" section: the review snippets Amazon shows under each topic button
   (Effectiveness, Taste, Odor, Digestibility, Leakage, Side effects...). No star ratings (Amazon hides full reviews
   without a login), so these are unrated, mixed praise and complaints. 166 snippets from:
   - Fish Oil for Dogs 16 oz, https://www.amazon.com/dp/B08S7L2S1G
   - Multivitamin chews, https://www.amazon.com/dp/B08HNH98LW
   - Probiotics, https://www.amazon.com/dp/B08F4XCF1T
   - Milk Thistle liver support, https://www.amazon.com/dp/B092XTL3F6
   - Cardio support chews, https://www.amazon.com/dp/B086K3Y82R
   - Skin & coat chews, https://www.amazon.com/dp/B08S7LBJHZ
   - Liquid glucosamine, https://www.amazon.com/dp/B0BN7SRS5Q
2. One 1-star Amazon review of the Milk Thistle (yellow stains), as shown in a public search result snippet.
3. The brand's own store reviews (Stamped review widget public JSON, store-wide): 62 reviews of 12+ words for the
   fish oil, collagen, probiotic, heart, milk thistle and glucosamine products. The store only shows 5-star reviews,
   so these are all "5 stars".

Chewy, iHerb and Walmart review pages were bot-blocked from this machine.

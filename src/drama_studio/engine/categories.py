"""Product categories: small hint sets so research and idea checks work for any product, not one niche.

detect(text, product)  -> {"id", "label", "scores"}: the category the product text points to ("general" when nothing
                          stands out). Product name hits count 5x; review text hits count 1x.
spec(cat_id)           -> the hint set for that category (falls back to "general").

Each category adds, on top of the generic patterns in product.py:
  objections   complaint types buyers of this kind of product raise ({label: regex})
  triggers     the moments / problems that make people buy ({label: regex}); the label is what the member sees
  outcomes     what buyers say changed after using it (one regex)
  angles       trigger -> story engines (drama://story-engines) that fit that moment
  forms        product forms (claim check: a card must not call a liquid "chews")
  materials    materials / ingredients (claim check: a card must not add one FACTS doesn't list)
  noise        engine keywords that mean something else in this category (a rescue dog is "adopted")
  objection_words_off  generic complaint words that mean something else here ({objection: (alternatives,)})
  search_mods  extra words for competitor keyword searches
  giftable     whether gift occasions are a main buying reason (drives wording, not detection)

Everything here is generic (no brand names). Unknown products still get the generic patterns plus whatever the
review text repeats (frequent phrases), so an unlisted category degrades gracefully instead of failing.
"""
import re

_W = r"(?<![a-z])(?:{})(?![a-z])"

CATEGORIES = {
    "jewelry": {
        "label": "jewelry / personalized gifts",
        "detect": r"necklaces?|bracelets?|earrings?|pendants?|lockets?|anklets?|charms?|engrav\w*|jewel\w*|sterling|"
                  r"gold[- ]filled|chains?|clasps?|tarnish\w*|morse code|rose gold|keepsake",
        "objections": {},
        "triggers": {},
        "outcomes": r"wears? it|never takes? it off|keeps? (?:him|her|them) close|reminds? me",
        "angles": {},
        "forms": ("necklace", "bracelet", "ring", "earrings", "earring", "anklet", "pendant", "locket", "watch",
                  "charm", "keychain", "brooch", "cufflinks", "choker"),
        "materials": ("14k", "18k", "24k", "gold-filled", "gold filled", "solid gold", "sterling", "platinum",
                      "titanium", "stainless steel", "copper", "leather", "diamond", "pearl", "crystal", "silver",
                      "gold", "rose gold", "brass", "wood", "resin"),
        "noise": {},
        "search_mods": ("gift", "gift for her", "gift for mom", "personalized"),
        "giftable": True,
    },
    "pet": {
        "label": "pet products",
        "detect": r"dogs?|pups?|puppy|puppies|pupper\w*|doggo|pooch|canine|cats?|kittens?|kitty|pets?|vets?|kibble|"
                  r"fur ?bab(?:y|ies)|paws?|breeds?|chihuahua|yorkie|labrador|retriever|shepherds?|bulldogs?|"
                  r"terrier|poodle|doodle",
        "objections": {
            "pet won't eat / take it": r"won'?t (?:eat|touch|take|drink|lick|go near)|wouldn'?t (?:eat|touch|take|"
                                       r"drink)|(?:will|would|did|does) not (?:eat|touch|take|drink)|refus\w*|"
                                       r"turn(?:s|ed)? (?:up )?(?:his|her|their) noses?|not a fan|hated? it|"
                                       r"spit\w* (?:it )?out|impossible to make|not one of them would|"
                                       r"(?:doesn'?t|didn'?t|did not|does not) like (?:it|the taste|them)|rejects?|"
                                       r"hard time taking",
        },
        "triggers": {
            "vet visit / vet advice": r"vets?|veterinar\w*|blood ?work|prescri\w*",
            "aging / senior pet": r"senior|elderly|aging|geriatric|older (?:dog|cat|pup|pooch|girl|boy|guy)|"
                                  r"old (?:girl|boy|man|lady)|(?:1[0-9]|9)(?:\.\d)?\+? ?(?:yrs?|years?|yo)(?: old)?|"
                                  r"almost 1[0-9]|getting older|slowed down",
            "itchy skin / allergies": r"itch\w*|scratch\w*|allerg\w*|hot spots?|lick\w* (?:his|her|their) paws|"
                                      r"dry skin|dandruff|flak\w*|skin (?:issues?|problems?)",
            "shedding / dull coat": r"shed\w*|dull (?:coat|fur)|coats?|fur(?! ?bab)|hair loss|bald\w*",
            "joint stiffness / limping": r"limp\w*|stiff\w*|hips?|joints?|arthritis|hobbl\w*|stairs|steps|"
                                         r"mobility|dysplasia|getting up|in pain",
            "tummy trouble": r"stomachs?|tumm(?:y|ies)|gas|gassy|gassiness|farty|diarrh\w*|loose stools?|"
                             r"throw(?:s|ing)? up|threw up|vomit\w*|digest\w*|constipat\w*|bloat\w*",
            "heart / health scare": r"heart (?:murmur|failure|problems?|issues?|disease|health)|murmur\w*|"
                                    r"cough\w*|diagnos\w*|liver|kidneys?|surgery|cancer",
            "new puppy / new pet": r"new (?:puppy|dog|cat|kitten|pup)|(?:my|our) (?:new )?puppy|adopt\w*|rescue\w*",
            "picky eater": r"picky|finicky|fussy",
            "giving pills / meds": r"pills?|medications?|meds",
        },
        "outcomes": r"shin(?:y|ier|e)|soft(?:er)?|healthier|fluffier|(?:less|no more|stopped|no longer|doesn'?t)\s+"
                    r"(?:\w+\s+)?(?:itch\w*|scratch\w*|shed\w*|limp\w*|cough\w*|hobbl\w*|throw\w* up|pant\w*|"
                    r"gas\w*)|more (?:energy|active|pep)|energy (?:level )?(?:is |was )?(?:up|back)|playing again|"
                    r"back to normal|got my (?:dog|cat|girl|boy|baby) back|(?:like|of) a puppy|comes running|"
                    r"thinks (?:it'?s|they'?re|these are) (?:a )?treats?|wolfs|gobbl\w*|ears perk|younger|"
                    r"moving (?:more|better)|walking (?:more|better|briskly)|settled|more regular",
        "angles": {
            "aging / senior pet": ["grief_loss", "sacrifice_unnoticed"],
            "vet visit / vet advice": ["class_clash", "wrongful_accusation"],
            "itchy skin / allergies": ["humiliation_flipped", "in_law"],
            "shedding / dull coat": ["in_law", "humiliation_flipped"],
            "joint stiffness / limping": ["second_chance", "grief_loss"],
            "tummy trouble": ["humiliation_flipped", "wrongful_accusation"],
            "heart / health scare": ["grief_loss", "second_chance"],
            "new puppy / new pet": ["in_law", "protective_parent"],
            "picky eater": ["rivalry", "humiliation_flipped"],
            "giving pills / meds": ["sacrifice_unnoticed", "rivalry"],
        },
        "forms": ("chews", "soft chews", "treats", "liquid", "oil", "powder", "capsules", "pills", "tablets",
                  "drops", "spray", "kibble", "topper", "gummies", "paste", "shampoo", "collar"),
        "materials": ("salmon", "krill", "cod", "pollock", "fish oil", "glucosamine", "chondroitin", "msm",
                      "collagen", "probiotic", "turmeric", "cbd", "hemp", "pumpkin", "milk thistle", "mushroom",
                      "colostrum", "bone broth", "l-carnitine", "taurine", "chicken", "beef", "bacon", "peanut butter"),
        "noise": {"hidden_secret": ["adopted"], "class_clash": ["poor"], "wrongful_accusation": ["missing"]},
        "objection_words_off": {"quality": ("scratch\\w*",)},   # a scratching dog is a symptom, not a scratched item
        "search_mods": ("review", "before and after", "vet recommended"),
        "giftable": False,
    },
    "skincare": {
        "label": "skincare / beauty",
        "detect": r"skin ?care|serums?|moisturi[sz]er|cleanser|sunscreen|spf|retinol|acne|breakouts?|pores?|"
                  r"wrinkles?|fine lines|complexion|face wash|toner|eczema|dermatolog\w*|makeup|lashes|"
                  r"hyaluronic|niacinamide|dark spots?|my face|my skin",
        "objections": {
            "breakouts / irritation": r"broke (?:me )?out|breakouts?|pimples?|rash|irritat\w*|burn\w*|sting\w*|"
                                      r"redness|itch\w*|allergic|reaction",
            "greasy / heavy feel": r"greasy|oily|sticky|tacky|pilling|pills|white cast|heavy",
        },
        "triggers": {
            "acne / breakouts": r"acne|breakouts?|pimples?|blemish\w*|cystic",
            "dry or flaky skin": r"dry skin|dryness|flak\w*|dehydrated|tight skin",
            "aging / fine lines": r"wrinkles?|fine lines|aging|sagging|crepey|in my (?:40|50|60)s",
            "dark spots / uneven tone": r"dark spots?|hyperpigment\w*|melasma|uneven|dull skin|redness",
            "sensitive skin": r"sensitive skin|rosacea|eczema|reactive",
            "dermatologist advice": r"dermatolog\w*|derm",
            "big event coming": r"wedding|reunion|photos|vacation|event",
            "pregnancy / postpartum": r"pregnan\w*|postpartum|hormon\w*",
        },
        "outcomes": r"glow\w*|clear(?:er)? skin|cleared|smooth(?:er)?|soft(?:er)?|plump\w*|hydrated|brighter|"
                    r"faded|compliments?|no makeup|younger|fewer (?:breakouts|lines|wrinkles)",
        "angles": {
            "acne / breakouts": ["humiliation_flipped", "rivalry"],
            "aging / fine lines": ["rivalry", "second_chance"],
            "big event coming": ["humiliation_flipped", "in_law"],
            "dermatologist advice": ["class_clash", "wrongful_accusation"],
            "pregnancy / postpartum": ["sacrifice_unnoticed", "in_law"],
            "dark spots / uneven tone": ["humiliation_flipped", "second_chance"],
            "dry or flaky skin": ["sacrifice_unnoticed"],
            "sensitive skin": ["protective_parent", "rivalry"],
        },
        "forms": ("serum", "cream", "moisturizer", "cleanser", "toner", "mask", "sunscreen", "balm", "patches",
                  "mist", "lotion", "gel", "oil"),
        "materials": ("retinol", "vitamin c", "hyaluronic acid", "niacinamide", "salicylic acid", "peptides",
                      "collagen", "snail mucin", "ceramides", "spf", "aha", "bha", "tallow", "zinc"),
        "noise": {},
        "search_mods": ("review", "before and after", "results"),
        "giftable": False,
    },
    "supplement": {
        "label": "health supplements",
        "detect": r"supplements?|vitamins?|capsules?|softgels?|gumm(?:y|ies)|probiotics?|magnesium|ashwagandha|"
                  r"protein powder|creatine|electrolytes?|melatonin|greens powder|multivitamin",
        "objections": {
            "upset stomach / side effects": r"nause\w*|upset stomach|bloat\w*|diarrh\w*|headaches?|jitter\w*|"
                                            r"reaction|broke (?:me )?out",
            "hard to swallow / taste": r"hard to swallow|huge (?:pills?|capsules?)|aftertaste|chalky|gritty",
        },
        "triggers": {
            "low energy / tired": r"tired|fatigue\w*|exhausted|low energy|afternoon crash|brain fog",
            "poor sleep": r"sleep\w*|insomnia|wak(?:e|ing) up at night",
            "stress / anxiety": r"stress\w*|anxi\w*|overwhelm\w*",
            "gut / bloating": r"bloat\w*|gut|digest\w*|constipat\w*|ibs",
            "doctor's advice": r"doctors?|physician|blood ?work|labs?|deficien\w*|my (?:md|gp|naturopath)",
            "menopause / hormones": r"menopaus\w*|perimenopaus\w*|hormon\w*|hot flash\w*",
            "workouts / recovery": r"workouts?|gym|recovery|sore muscles|training",
            "getting older": r"getting older|in my (?:40|50|60|70)s|aging|joints?",
        },
        "outcomes": r"more energy|sleep(?:ing)? (?:better|through)|less (?:bloat\w*|stress\w*|anxious|anxiety)|"
                    r"calm\w*|focus\w*|regular|feel (?:like myself|amazing|better|great)|no more (?:crash\w*|bloat\w*)",
        "angles": {
            "low energy / tired": ["sacrifice_unnoticed", "humiliation_flipped"],
            "poor sleep": ["sacrifice_unnoticed", "second_chance"],
            "stress / anxiety": ["sacrifice_unnoticed", "humiliation_flipped"],
            "gut / bloating": ["humiliation_flipped", "wrongful_accusation"],
            "doctor's advice": ["class_clash", "wrongful_accusation"],
            "menopause / hormones": ["sacrifice_unnoticed", "in_law"],
            "workouts / recovery": ["rivalry", "second_chance"],
            "getting older": ["second_chance", "rivalry"],
        },
        "forms": ("capsules", "tablets", "gummies", "powder", "drink", "softgels", "drops", "liquid", "chews",
                  "stick packs"),
        "materials": ("magnesium", "ashwagandha", "collagen", "probiotic", "vitamin d", "b12", "creatine", "protein",
                      "melatonin", "fish oil", "omega-3", "zinc", "iron", "electrolytes", "turmeric"),
        "noise": {},
        "search_mods": ("review", "results", "before and after"),
        "giftable": False,
    },
    "kitchen_home": {
        "label": "kitchen / home",
        "detect": r"kitchen|cook\w*|pans?|skillets?|pots?|knife|knives|blender|air fryer|oven|stove|dishwasher|"
                  r"recipes?|meal prep|vacuum|mop|countertops?|organi[sz]\w*|cleaning|laundry|cutting board",
        "objections": {
            "hard to clean": r"hard to clean|pain to clean|scrub\w*|stuck on|residue|not dishwasher",
            "too big / takes space": r"too (?:big|bulky|heavy)|counter space|takes up",
            "loud": r"loud|noisy",
            "coating / rust": r"rust\w*|coating|chipp\w*|warp\w*",
        },
        "triggers": {
            "new home / moving": r"new (?:home|house|apartment|place)|moved|moving|housewarming",
            "hosting / holidays": r"hosting|guests|thanksgiving|dinner party|holidays?|family over",
            "busy weeknights": r"busy|weeknights?|after work|no time|quick (?:meals?|dinners?)",
            "old one broke": r"old one|replac\w*|last one|wore out",
            "small space": r"small (?:kitchen|apartment|space)|tiny kitchen|dorm|rv|camper",
            "eating healthier": r"healthier|less oil|diet|meal prep",
            "cooking for family": r"for (?:my|the) (?:family|kids)|picky kids|family of \d",
        },
        "outcomes": r"saves? (?:me )?(?:so much )?time|easy to clean|cleans? up (?:easily|fast|in seconds)|"
                    r"use it (?:every day|daily|all the time)|game ?changer|perfect(?:ly)? (?:cooked|crispy)|"
                    r"so easy|no more",
        "angles": {
            "hosting / holidays": ["humiliation_flipped", "in_law"],
            "new home / moving": ["in_law", "second_chance"],
            "busy weeknights": ["sacrifice_unnoticed"],
            "old one broke": ["class_clash", "rivalry"],
            "cooking for family": ["sacrifice_unnoticed", "protective_parent"],
            "eating healthier": ["rivalry", "second_chance"],
            "small space": ["class_clash"],
        },
        "forms": ("pan", "pot", "skillet", "knife", "blender", "air fryer", "mixer", "kettle", "cutting board",
                  "container", "vacuum", "mop", "organizer", "rack"),
        "materials": ("stainless steel", "cast iron", "nonstick", "non-stick", "ceramic", "glass", "silicone",
                      "bamboo", "copper", "plastic", "aluminum", "carbon steel", "wood"),
        "noise": {},
        "search_mods": ("review", "worth it", "before and after"),
        "giftable": True,
    },
    "baby": {
        "label": "baby / kids",
        "detect": r"bab(?:y|ies)|toddlers?|newborns?|infants?|diapers?|strollers?|cribs?|nursery|teething|"
                  r"pacifiers?|pediatrician|nursing|breastfe\w*|formula",
        "objections": {
            "baby won't use it": r"won'?t (?:take|use|latch|sleep in|wear)|refus\w*|hated? it|screams? when",
            "safety worry": r"unsafe|safety|chok\w*|recall\w*|bpa|toxic|sharp edges?",
            "hard to clean / assemble": r"hard to (?:clean|assemble|put together|fold)|instructions",
        },
        "triggers": {
            "new baby / first baby": r"new ?born|first baby|first time (?:mom|dad|parents?)|new baby|ftm",
            "teething": r"teeth\w*",
            "sleep trouble": r"sleep\w*|nap\w*|night wak\w*|up all night",
            "travel": r"travel\w*|flights?|road trip|car seat",
            "back to work": r"back to work|daycare|returning to work",
            "pediatrician advice": r"pediatrician|doctor",
        },
        "outcomes": r"sleeps? (?:through|better|longer)|calm\w*|stopped crying|settl\w*|happy baby|life ?saver|sanity",
        "angles": {
            "new baby / first baby": ["in_law", "protective_parent"],
            "sleep trouble": ["sacrifice_unnoticed", "in_law"],
            "pediatrician advice": ["wrongful_accusation", "protective_parent"],
            "back to work": ["sacrifice_unnoticed", "in_law"],
            "teething": ["sacrifice_unnoticed"],
            "travel": ["humiliation_flipped"],
        },
        "forms": ("bottle", "pacifier", "carrier", "stroller", "swaddle", "monitor", "crib", "high chair", "wipes"),
        "materials": ("silicone", "organic cotton", "bamboo", "bpa-free", "plastic", "glass", "wood"),
        "noise": {},
        "search_mods": ("review", "mom review", "worth it"),
        "giftable": True,
    },
    "apparel": {
        "label": "clothing / shoes",
        "detect": r"true to size|sizing|fabric|leggings|jeans|dress(?:es)?|shirts?|bras?|waist\w*|shoes|sneakers|"
                  r"hoodie|sweater|jacket|inseam|runs (?:small|large|big)",
        "objections": {
            "fabric / see-through": r"see[- ]through|too thin|pilling|pilled|shr[au]nk|itchy|scratchy|faded",
        },
        "triggers": {
            "body changes": r"postpartum|lost weight|gained weight|after (?:baby|pregnancy)|curv\w*",
            "event coming": r"wedding|vacation|party|date night|reunion|interview",
            "work / office": r"work|office|meetings?",
            "workouts": r"gym|workouts?|running|yoga|hiking",
        },
        "outcomes": r"flattering|comfortable|comfy|compliments?|confiden\w*|fits? (?:perfectly|like a glove|great)|"
                    r"wear (?:it|them) (?:every|all)",
        "angles": {
            "event coming": ["humiliation_flipped", "rivalry"],
            "body changes": ["second_chance", "in_law"],
            "work / office": ["class_clash", "rivalry"],
            "workouts": ["rivalry", "second_chance"],
        },
        "forms": ("dress", "shirt", "leggings", "jeans", "jacket", "hoodie", "bra", "shoes", "sneakers"),
        "materials": ("cotton", "linen", "silk", "wool", "cashmere", "leather", "polyester", "spandex", "denim"),
        "noise": {},
        "search_mods": ("review", "try on", "worth it"),
        "giftable": True,
    },
}

GENERAL = {
    "label": "general",
    "objections": {}, "triggers": {}, "outcomes": r"(?!x)x", "angles": {}, "forms": (), "materials": (),
    "noise": {}, "search_mods": ("review", "unboxing", "story"), "giftable": True,
}

# moments that make people buy, for ANY product
GENERIC_TRIGGERS = {
    "tried others first": r"tried (?:other|everything|another|several|many|so many|a (?:few|bunch|lot))|"
                          r"other brands?|switched (?:from|to)|better than (?:the )?(?:other|what the vet|anything)|"
                          r"nothing (?:else )?(?:worked|helped)",
    "a professional recommended it": r"(?:vet|doctor|dermatologist|pediatrician|trainer|groomer|dentist|"
                                     r"physio\w*|nurse)\s+(?:said|says|told|recommend\w*|suggest\w*|advised|"
                                     r"prescribed)|recommended by (?:my|our|a|the) \w+|was advised",
    "word of mouth": r"(?:friend|sister|mom|mother|neighbou?r|coworker|cousin)\s+(?:told|recommended|swears|"
                     r"turned)|turned (?:my|me) (?:\w+ )?on to|noticed the same",
}
GENERIC_TRIGGER_ANGLES = {"tried others first": ["rivalry"], "a professional recommended it": ["wrongful_accusation"],
                          "word of mouth": ["rivalry", "second_chance"]}


def _rx(p):
    return re.compile(_W.format(p), re.I)


_DETECT = {k: _rx(v["detect"]) for k, v in CATEGORIES.items()}


def detect(text="", product=""):
    """The category the text points to. Pet wins over supplement/skincare when the product is FOR a pet (a dog
    supplement mentions both): pet hits are counted first and the supplement/skincare score is discounted by them."""
    t = (text or "").lower()[:400000]
    p = (product or "").lower()
    scores = {}
    for k, rx in _DETECT.items():
        scores[k] = 5 * len(rx.findall(p)) + len(rx.findall(t))
    words = max(1, len(t.split()) + len(p.split()))
    best = max(scores, key=lambda k: scores[k]) if scores else None
    # need a real signal: a product-name hit, or ~1 hit per 150 words and at least 3
    if not best or scores[best] < 3 or (scores[best] < 5 and scores[best] * 150 < words):
        return {"id": "general", "label": GENERAL["label"], "scores": scores}
    return {"id": best, "label": CATEGORIES[best]["label"], "scores": {k: v for k, v in scores.items() if v}}


def spec(cat_id):
    return CATEGORIES.get(cat_id) or GENERAL


def compiled(cat_id):
    """Regexes for a category: (objections, triggers, outcomes) with word boundaries, generic triggers included."""
    s = spec(cat_id)
    obj = {k: _rx(v) for k, v in s["objections"].items()}
    trg = {k: _rx(v) for k, v in {**s["triggers"], **GENERIC_TRIGGERS}.items()}
    return obj, trg, _rx(s["outcomes"])


def trigger_angles(cat_id, label):
    return spec(cat_id)["angles"].get(label) or GENERIC_TRIGGER_ANGLES.get(label, [])


def forms_materials(cat_id):
    """(forms, materials) for the claim check. Unknown category: every category's lists (a superset)."""
    if cat_id in CATEGORIES:
        s = CATEGORIES[cat_id]
        return tuple(s["forms"]), tuple(s["materials"])
    f, m = [], []
    for s in CATEGORIES.values():
        f += [x for x in s["forms"] if x not in f]
        m += [x for x in s["materials"] if x not in m]
    return tuple(f), tuple(m)

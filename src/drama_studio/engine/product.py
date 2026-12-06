"""Product research from text the member collected (reviews, Q&A, comments). Pure local text processing: keyword
maps, phrase frequency and sentence scoring. No LLM, no network. Every quote returned is verbatim from the input.

analyze(text)        -> the product category (detected from the text: pet, skincare, kitchen, jewelry... or general),
                        buyer phrases, pain points, objections, desires/outcomes, gift occasions, buying triggers (the
                        moments that make people buy: an aging dog, a breakout, a move), proof claims (only if
                        present), frequent phrases, suggested angles mapped to story engines
facts_md(...)        -> a FACTS.md draft (template keys; unknowns left as <fill in> so script_check ignores them)
plan(product, url)   -> exact search URLs to collect that text when none was pasted
"""
import collections, json, re, urllib.parse

from . import categories as cat_mod
from .stories import ENGINES, tag_engines

STOP = set("""a an the and or but if of to in on at for with from by as is are was were be been being it its this that
these those i me my we our you your he him his she her they them their what which who whom so than too very can will
just do does did have has had not no yes all any some more most such only own same then there here when where why how
also into about over after before again out up down off once each few both other am get got would could should really
one two im ive dont didnt its it's i'm i've don't didn't thats that's""".split())
NEG = re.compile(r"\b(disappoint\w*|broke|broken|cheap(?:ly)?|flimsy|returned|return(?:ing)?|refund\w*|waste|"
                 r"terrible|awful|poor(?:ly)?|worst|fell apart|stopped working|tarnish\w*|faded|smaller than|"
                 r"not worth|overpriced|too expensive|never arrived|late|wrong|misleading|scam|meh|"
                 r"doesn'?t|didn'?t|won'?t|wouldn'?t|not as|not what|did not|does not|will not|would not|"
                 r"stinks?|horrible|leak(?:s|ed|ing|y)?|hates?|hated|refus\w*|diarrh\w*|vomit\w*|threw up|rancid|"
                 r"stain(?:s|ed|ing)?|wasted?|toxic|beware|not happy|unhappy|no (?:difference|relief|change|"
                 r"improvement|results?))\b", re.I)
POS = re.compile(r"\b(love[ds]?|loving|perfect|beautiful|amazing|obsessed|favorite|favourite|cried|tears|"
                 r"so happy|thrilled|best|gorgeous|stunning|worth|recommend|meaningful|thoughtful|great|fantastic|"
                 r"pretty|cute|kind|attentive|resolved|promptly|happy|wonderful|calms?|comfort\w*|helped|"
                 r"improv\w*|shin(?:y|ier)|softer|healthier|relieved|thank(?:s| you)|delicious|tasty|excellent|awesome|"
                 r"glad|pleased|satisfied)\b", re.I)
BENEFIT = re.compile(r"\b(calm\w*|sooth\w*|comfort\w*|helps? me|relax\w*|grounds? me|peace\w*|reminds? me|"
                     r"keeps? me|gives? me (?:strength|hope|courage)|i can do it|feel (?:better|close|safe|strong))\b",
                     re.I)
SECRET = re.compile(r"\b(secret (?:message|code|meaning)|only (?:i|she|he|we|you) (?:know|can read|understand)|"
                    r"nobody (?:else )?knows|no one (?:else )?knows|hidden (?:message|meaning)|private message|"
                    r"just for (?:me|her|him|us)|our (?:little )?secret|what it says|what it means)\b", re.I)
RATING = re.compile(r"^\s*(?:(?:rated\s+)?[1-5](?:\.0)?\s*(?:out of\s*5(?:\s*stars?)?|/\s*5|stars?|★)|[★☆]{3,5}|"
                    r"rated\s+[1-5](?:\.0)?)\s*[.:\-–|]*\s*", re.I)
PAIN = re.compile(r"\b(struggl\w*|hard to|tired of|sick of|frustrat\w*|worried|anxious|couldn'?t|can'?t find|"
                  r"never know|always (?:end up|forget)|hate when|problem|issue|nothing (?:works|worked)|"
                  r"no idea what|impossible|stress\w*|last minute|tried everything|nothing (?:else )?(?:helped|"
                  r"worked)|getting worse|sleepless|in pain|suffer\w*|miserable|desperate|wit'?s end|"
                  r"vet bills?|doctor bills?)\b", re.I)
DESIRE = re.compile(r"\b(so (?:i|she|he|we|they) can|now (?:i|she|he|we|they)|finally|makes? (?:me|her|him|them) "
                    r"feel|feel(?:s)? (?:like|so)|cried|tears|lit up|face when|remind\w* (?:me|her|him|them)|"
                    r"every day|wears? it|keeps? it|treasure\w*|means? (?:so much|the world)|never takes? it off|"
                    # outcomes any product can have: a change the buyer noticed
                    r"noticed (?:a |the )?(?:big |huge |real |major )?(?:difference|change|improvement)|"
                    r"can (?:tell|see) (?:a|the) difference|back to (?:normal|(?:her|his|my|their) old self|herself|"
                    r"himself)|got (?:my|our) \w+ back|no longer|works? (?:great|wonders|well)|worked (?:great|"
                    r"wonders|well)|so much (?:better|happier|healthier)|more (?:energy|active|confident)|"
                    r"(?:looks?|feels?|seems?) (?:so much |much |a lot )?(?:better|healthier|younger))\b",
                    re.I)
PROOF = re.compile(r"(\b\d[\d,.]*\+?\s?(?:%|percent|customers|reviews|five-star reviews|orders|sold|units|"
                   r"people|buyers)\b|\bclinically\b|\bdermatologist\b|\bcertified\b|\blab[- ]tested\b|"
                   r"\b(?:3rd|third)[- ]party tested\b|\baward\w*\b|\bpatent\w*\b|\b(?:lifetime|\d+[- ](?:year|day))"
                   r" (?:warranty|guarantee)\b|\bmoney[- ]back guarantee\b|\b(?:waterproof|hypoallergenic|"
                   r"tarnish[- ](?:free|resistant)|nickel[- ]free|fda[- ]\w+)\b)", re.I)
REVIEWISH = re.compile(r"\b(i|my|me|we|our|she|he)\b", re.I)
OCCASIONS = {"birthday": r"birthday|bday", "christmas": r"christmas|xmas|stocking", "holidays": r"holiday",
             "anniversary": r"anniversary", "mother's day": r"mother'?s day|mothers day",
             "father's day": r"father'?s day|fathers day", "valentine's day": r"valentine",
             "wedding": r"wedding|bridesmaid|bride|groom",
             "graduation": r"graduation|graduating|grad (?:party|gift)|graduated (?:from|high school|college)",
             "new baby": r"baby shower|new baby|newborn|push present", "retirement": r"retire\w*",
             "memorial": r"memorial|in memory|passed away|lost (?:my|her|his)|sympathy",
             "engagement": r"engage\w*|proposal|proposed", "just because": r"just because|for no reason",
             "long distance": r"long distance|deployed|deployment|moved away"}
OBJECTIONS = {"price": r"price|expensive|overpriced|cost|pricey|not worth",
              "quality": r"cheap|flimsy|broke|broken|fell apart|quality|tarnish\w*|faded|peel\w*|scratch\w*",
              "size / fit": r"too (?:small|big|large|short|long|tight|loose)|smaller than|bigger than|size|fit",
              "shipping / delivery": r"shipping|arrived|delivery|late|took (?:forever|weeks)|never came|lost in",
              "looks different from photos": r"look(?:s|ed)? (?:different|nothing like)|not as pictured|photo|color|colour",
              "personalization errors": r"misspell\w*|typo|wrong name|engrav\w* (?:was )?wrong|spelled wrong",
              "customer service": r"customer service|(?:customer |tech )?support (?:team|never|didn'?t|was|is)|"
                                  r"no response|never (?:replied|responded|returned my call)|no one (?:has )?"
                                  r"(?:returned|called|answered)|refund",
              "durability": r"stopped working|after (?:a|one|two|\d+) (?:week|month|day)s?|lasted|wore off|broke",
              "smell / taste / feel": r"smell\w*|stink\w*|odou?r|fishy|rancid|taste\w*|sticky|greasy|scratchy|"
                                      r"stain(?:s|ed|ing)?",
              # any product: the complaints that decide most buys
              "doesn't work / no difference": r"no (?:positive )?(?:difference|change|improvement|relief|results?|"
                                              r"effect)|(?:didn'?t|doesn'?t|did not|does not|not) (?:help|work|do "
                                              r"anything)\w*|(?:didn'?t|did not|haven'?t|have not) (?:notice|see)"
                                              r"[a-z]* (?:any|a|much)? ?(?:difference|change|improvement|results?|"
                                              r"positive effect)|still (?:itch\w*|scratch\w*|shedding|limping|breaking out|"
                                              r"tired|bloated|hacking|coughing)|not working|waste of (?:money|time)|"
                                              r"unsure if|can'?t tell if",
              "packaging / leaks": r"leak\w*|spill\w*|pump|cap|lid|seal\w*|damaged|packag\w*|bottle|container",
              "side effects / reaction": r"diarrh\w*|loose stools?|vomit\w*|threw up|throw(?:s|ing)? up|upset "
                                         r"(?:stomach|tummy)|nause\w*|rash|hives|bad reaction|"
                                         r"reaction|made (?:\w+ ){0,2}sick|broke (?:me )?out",
              "ingredients / safety": r"toxic|ingredients?|chemicals?|fillers?|artificial|stevia|xylitol|recall\w*|"
                                      r"unsafe|chickpea|vegetable oil",
              "returns / billing": r"non[- ]?returnable|no returns|(?:can'?t|couldn'?t|won'?t let me) return|"
                                   r"charged?|subscri\w*|unauthori[sz]ed|cancel\w*"}
# objections whose words are often negated in praise ("no upset stomach", "doesn't smell fishy")
NEGATABLE = {"side effects / reaction", "smell / taste / feel", "packaging / leaks", "quality"}
_NEGATED = re.compile(r"\b(?:no|not(?! even| only)|without|never|zero|hasn'?t|haven'?t|doesn'?t|didn'?t|any)\b"
                      r"[^.!?]{0,25}$", re.I)
BEFORE = re.compile(r"\b(?:no longer|stopped|anymore|used to|less|fewer|before|since (?:i|we|starting|using)|"
                    r"(?:was|were) (?:limping|itching|scratching|shedding|struggling|breaking out|throwing up)|"
                    r"struggl\w*|suffer\w*|tried everything|nothing (?:else )?(?:worked|helped))\b", re.I)
WEAK_BUT = re.compile(r"\b(?:but|however|though|although|except)\b", re.I)
COMPLAINT = re.compile(r"\b(?:only (?:complaint|issue|problem|gripe|downside|thing)|"
                       r"(?:my )?(?:one |only )?(?:complaint|gripe)|wish|unfortunately|beware|don'?t buy|do not buy|"
                       r"won'?t (?:buy|order)|not happy|disappoint\w*|(?:didn'?t|doesn'?t|did not|does not) "
                       r"(?:help|work|like)|no (?:difference|change|improvement|relief))\b", re.I)
OBJECTION_ANGLE = {"price": "class_clash", "quality": "wrongful_accusation",
                   "looks different from photos": "wrongful_accusation", "packaging / leaks": "wrongful_accusation",
                   "doesn't work / no difference": "rivalry", "side effects / reaction": "protective_parent",
                   "ingredients / safety": "protective_parent", "smell / taste / feel": "humiliation_flipped",
                   "pet won't eat / take it": "rivalry"}
ANGLE_HINTS = {"memorial": ["grief_loss", "inheritance_fight"], "anniversary": ["second_chance", "betrayal"],
               "wedding": ["in_law", "humiliation_flipped"], "mother's day": ["sacrifice_unnoticed", "protective_parent"],
               "father's day": ["sacrifice_unnoticed", "second_chance"], "birthday": ["sacrifice_unnoticed", "rivalry"],
               "christmas": ["class_clash", "in_law"], "holidays": ["class_clash", "in_law"],
               "long distance": ["second_chance", "grief_loss"], "graduation": ["protective_parent", "sacrifice_unnoticed"],
               "new baby": ["in_law", "protective_parent"], "retirement": ["sacrifice_unnoticed", "class_clash"],
               "valentine's day": ["betrayal", "second_chance"], "engagement": ["in_law", "class_clash"],
               "just because": ["sacrifice_unnoticed", "second_chance"]}
GENERIC_PRAISE = re.compile(r"^\W*(?:(?:this is |it'?s |what )?(?:a |an )?(?:really |very |so )?(?:great|good|awesome|"
                            r"amazing|excellent|wonderful|fantastic|nice|perfect) (?:product|stuff|quality|item|"
                            r"supplement|value)\b|(?:i |we )?love (?:it|this|these|them)\b|(?:my )?\w+ loves? "
                            r"(?:it|this|these|them)\b)", re.I)


def _clean(t):
    return re.sub(r"\s+", " ", t).strip()


def strip_rating(s):
    """'4 stars Great gift' -> 'Great gift' (rating tokens never reach quotes or phrases)."""
    return RATING.sub("", s or "", count=1)


def units(text):
    """Split pasted text into sentences (reviews are split on blank lines and line breaks first). Leading rating
    tokens ('4 stars', '★★★★☆', 'Rated 2 out of 5') are removed: they are metadata, not buyer words."""
    out = []
    for block in re.split(r"\n\s*\n|\n", (text or "").replace("\u2019", "'")):
        block = strip_rating(_clean(block))
        if not block:
            continue
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", block):
            s = _clean(s).strip("-•*> ")
            if 3 <= len(s.split()) <= 60:
                out.append(s)
    return out


def _words(s):
    return re.findall(r"[a-z']+", s.lower().replace("\u2019", "'"))


_STAR_RX = (re.compile(r"\brated\s+([1-5])(?:\.\d)?\s*(?:out of|/)\s*5", re.I),
            re.compile(r"\b([1-5])(?:\.0)?\s*(?:out of\s*5|/\s*5)(?:\s*stars?)?", re.I),
            re.compile(r"(?:^|\s)([1-5])\s*(?:stars?|★)(?=\s|[.:!,-]|$)", re.I),
            re.compile(r"^\s*(one|two|three|four|five)[- ]stars?\b", re.I))
_WORDN = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _stars(block):
    """The block's own rating: looked for at the START of the review (first ~40 chars), so '1,700 five-star reviews'
    inside the text is not read as a rating."""
    head = (block or "")[:40]
    m = re.match(r"^\s*([★☆]{3,5})", head)
    if m:
        return m.group(1).count("★")
    for rx in _STAR_RX:
        m = rx.search(head)
        if m:
            g = m.group(1).lower()
            return _WORDN.get(g) or int(g)
    return None


def review_blocks(text):
    """Reviews: blank-line blocks, split again where a new line starts with a rating ('3 stars ...')."""
    out = []
    for b in re.split(r"\n\s*\n", text or ""):
        cur = []
        for ln in b.splitlines():
            if cur and _stars(ln) is not None:
                out.append("\n".join(cur))
                cur = []
            cur.append(ln)
        if cur:
            out.append("\n".join(cur))
    return [_clean(x) for x in out if _clean(x)]


NEG_MAX_STARS = 3   # 1-3 stars = critical (Amazon's "critical" filter)


def negative_blocks(text):
    """Review blocks rated 1-3 stars, else (no rating) blocks that read negative."""
    out = []
    for b in review_blocks(text):
        st = _stars(b)
        if (st is not None and st <= NEG_MAX_STARS) or (st is None and len(NEG.findall(b)) > len(POS.findall(b))):
            out.append(b)
    return out


def star_counts(text):
    c = collections.Counter(_stars(b) for b in review_blocks(text))
    c.pop(None, None)
    return {str(k): c[k] for k in sorted(c)}


def reviews_from_json(text):
    """Pasted review-app JSON (Judge.me, Loox, Okendo, Yotpo, Stamped, or any list of review objects) -> plain text
    'N stars <title>. <body>' blocks. Returns '' when text is not JSON with reviews."""
    s = (text or "").strip()
    if not s or s[0] not in "[{":
        return ""
    try:
        data = json.loads(s)
    except ValueError:
        return ""
    body_keys = ("body", "content", "review", "text", "comment", "review_text", "reviewBody", "body_text", "message")
    rate_keys = ("rating", "score", "stars", "star", "star_rating", "reviewRating", "rate")
    out = []

    def walk(o, depth=0):
        if depth > 8:
            return
        if isinstance(o, dict):
            b = next((o[k] for k in body_keys if isinstance(o.get(k), str) and len(o[k].split()) >= 2), None)
            if b:
                r = next((o[k] for k in rate_keys if o.get(k) not in (None, "")), None)
                if isinstance(r, dict):
                    r = r.get("value") or r.get("ratingValue")
                t = next((o[k] for k in ("title", "headline", "review_title") if isinstance(o.get(k), str)), "")
                txt = re.sub(r"<[^>]+>", " ", (t + ". " if t else "") + b)
                try:
                    stars = int(round(float(r)))
                except (TypeError, ValueError):
                    stars = None
                out.append((f"{stars} stars " if stars and 1 <= stars <= 5 else "") + _clean(txt))
                return
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o:
                walk(v, depth + 1)
    walk(data)
    return "\n\n".join(dict.fromkeys(out))


def _score_quote(s):
    w = _words(s)
    n = len(w)
    sc = 0.0
    sc += 2 * bool(re.search(r"\b(i|my|me|she|her|he|his|mom|dad|wife|husband|daughter|son)\b", s, re.I))
    sc += 1.5 * len(POS.findall(s)) + 1.5 * len(DESIRE.findall(s)) + 1.0 * len(PAIN.findall(s))
    sc += 1.0 * any(re.search(p, s, re.I) for p in OCCASIONS.values())
    sc -= 0.15 * abs(n - 12)
    sc -= 2 * bool(re.search(r"https?://|\bseller\b|\bshipping\b|\bstars?\b", s, re.I))
    return sc


def phrases(us, n=(2, 3), top=15):
    c = collections.Counter()
    for s in us:
        w = [x for x in _words(s)]
        for k in n:
            for i in range(len(w) - k + 1):
                g = w[i:i + k]
                if g[0] in STOP or g[-1] in STOP or sum(x in STOP for x in g) > k // 2:
                    continue
                c[" ".join(g)] += 1
    return [{"phrase": p, "count": k} for p, k in c.most_common(top * 3) if k >= 2][:top]


def _neg(s):
    return len(NEG.findall(s)) > len(POS.findall(s))


POS_IDIOM = re.compile(r"\b(?:couldn'?t (?:be happier|recommend [^.]{0,40}more|ask for (?:a )?better|love it more)|"
                       r"can'?t (?:recommend [^.]{0,40}enough|say enough|wait to)|no problems?|not a single (?:issue|"
                       r"problem)|exceeded|outstanding|above and beyond|highly recommend|"
                       r"c(?:a|l)ams? (?:me|her|him) down|calms?|soothing|helps? me (?:relax|breathe|feel)|"
                       r"no (?:issues?|trouble)|hardly (?:ever )?(?:has|have|had) (?:a |any )?(?:problem|issue)s?|"
                       r"never (?:has|have|had) (?:a |any )?(?:problem|issue)s?)\b", re.I)
PURCHASE = re.compile(r"\b(?:secret (?:message|code|meaning)|hidden message|only (?:i|she|he|we|you) (?:know|can|"
                      r"understand)|known (?:only )?by me|our (?:little )?secret|nobody (?:else )?knows|no one knows|"
                      r"surprised|surprise|reaction|her face|his face|cried|crying|tears|teared up|speechless|gasp\w*|"
                      r"remind\w* me|reminder|never takes? it off|never take (?:it|mine) off|wear (?:it|mine) "
                      r"(?:every ?day|all the time|daily)|with me (?:whenever|always|every)|keeps? (?:him|her|them) "
                      r"close|gifts? for|bought (?:one|it|this|these|two|three) for|ordered (?:one|two|three|more|another)"
                      r"|for my (?:mom|mother|daughter|sister|best ?friend|wife|husband|grandma|friend|bridesmaids?|son)|"
                      r"matching|one for (?:me|my|her)|buying (?:more|another)|ordering (?:more|another)|her name|"
                      r"his name|child'?s name|kids'? names|wedding date|birth ?date|in memory|lost (?:my|her|his)|"
                      # why people buy anything: a change they saw, a pro's nod, a habit, coming back for more
                      r"got (?:my|our) \w+ back|back to (?:normal|(?:her|his|their) old self|herself|himself)|"
                      r"(?:no longer|stopped|doesn'?t|isn'?t) (?:\w+ )?(?:limp\w*|itch\w*|scratch\w*|shed\w*|"
                      r"cough\w*|hobbl\w*|throw\w* up|breaking out|bloat\w*)|noticed (?:a |the )?(?:big |huge |"
                      r"real )?(?:difference|change|improvement)|(?:vet|doctor|dermatologist|pediatrician) (?:said|was|"
                      r"noticed|recommended|told)|tried everything|nothing (?:else )?(?:worked|helped)|better than "
                      r"(?:what )?(?:the vet|the doctor|anything|other)|will (?:buy|order|purchase) (?:again|more)|"
                      r"comes running|thinks (?:it'?s|they'?re|these are) (?:a )?treats?|turned (?:my|me) \w+ on|"
                      r"(?:like|of) a puppy|sleeping (?:like normal|through)|playing again)\b",
                      re.I)
GENERIC = re.compile(r"\b(?:quality|packag\w*|shipping|deliver\w*|arrived|customer service|communicat\w*|responded|"
                     r"seller|shop|experience|promptly|fast|wonderful to work|easy to order|great service)\b", re.I)


def is_positive(s):
    """Praise, not a pain: 'couldn't be happier', 'outstanding service', 'it calms me down'."""
    return bool(POS_IDIOM.search(s or "")) or (len(POS.findall(s or "")) > len(NEG.findall(s or "")) and not
                                               re.search(r"\b(?:but|however|wish|problem|issue)\b", s or "", re.I))


def is_negative(s):
    return len(NEG.findall(s or "")) > len(POS.findall(s or ""))


def purchase_score(s):
    """How much a quote shows WHY people buy (a secret only she knows, a gift reaction, 'never take it off'), minus
    generic praise (quality, shipping, service)."""
    return 3 * len(PURCHASE.findall(s or "")) + len(SECRET.findall(s or "")) * 2 - 2 * len(GENERIC.findall(s or ""))


_SAMEY = set("love loves loved loving really dogs dog's cats kids this that these with they them their very much "
             "great good product".split())


def _varied(xs, n):
    """Up to n quotes, skipping ones that repeat an already picked quote's main words (five ways of saying 'shiny
    coat' crowd out the limp, the vet and the picky eater)."""
    out, keys = [], []
    for s in xs:
        k = {w[:4] for w in _words(s) if len(w) >= 4 and w not in STOP and w not in _SAMEY}   # crude stem
        if k and sum(len(k & o) >= 2 for o in keys) >= 1:
            continue
        out.append(s)
        keys.append(k)
        if len(out) >= n:
            break
    return out if len(out) >= min(n, 3) else (out + [s for s in xs if s not in out])[:n]


def _hits(rx, s):
    """Regex matches in s that are not negated just before ('no upset stomach', 'doesn't smell')."""
    return [m for m in rx.finditer(s) if not _NEGATED.search(s[:m.start()])]


def analyze(text, product="", style_angles=None):
    """style_angles: the member's 'Angles I run' (STYLE.md): angles buyers echo rank first. The product category
    (pet, skincare, kitchen, jewelry...) is detected from the product name + text and adds its own complaint types,
    buying triggers and outcome words on top of the generic ones."""
    from_json = reviews_from_json(text)
    if from_json:
        text = from_json
    us = units(text)
    if not us:
        raise ValueError("no usable sentences in text: paste reviews, Q&A or comments (one per line or paragraph), "
                         "or the review app's JSON")
    cat = cat_mod.detect(text, product)
    c_obj, c_trg, c_out = cat_mod.compiled(cat["id"])
    neg = negative_blocks(text)
    neg_units = units("\n".join(neg))
    low_rated = set(units("\n".join(b for b in review_blocks(text) if (_stars(b) or 5) <= 2)))
    trig_rx = re.compile("|".join(f"(?:{r.pattern})" for r in c_trg.values()), re.I) if c_trg else None

    def qscore(s):
        sc = _score_quote(s) + 1.5 * bool(c_out.search(s)) + 1.0 * bool(trig_rx and trig_rx.search(s))
        if GENERIC_PRAISE.search(s) and len(s.split()) <= 14:
            sc -= 3   # 'great product, my dog loves it' says nothing a story can use
        return sc
    ranked = sorted(dict.fromkeys(us), key=lambda s: -qscore(s))
    crit = set(neg_units)
    buyer = [s for s in ranked if 4 <= len(s.split()) <= 22 and not NEG.search(s) and s not in crit
             and not re.search(r"\b(?:hoping|could have|wish(?:ed)?|but|however|issue|problem)\b", s, re.I)]
    buyer = _varied(buyer, 12)
    # sentiment: a positive benefit ('it calms me down') is a desire / outcome, never a pain point
    def dscore(s):
        return len(DESIRE.findall(s) + POS.findall(s) + BENEFIT.findall(s)) + 2 * len(c_out.findall(s))
    desires = [s for s in sorted(dict.fromkeys(us), key=lambda s: -dscore(s))
               if (DESIRE.search(s) or BENEFIT.search(s) or c_out.search(s)) and s not in low_rated and not _neg(s)
               and not COMPLAINT.search(s)]
    desires = _varied(desires, 10)
    pains = [s for s in us if PAIN.search(s) and s not in desires and not BENEFIT.search(s) and not is_positive(s)
             and len(POS.findall(s)) <= len(NEG.findall(s) + PAIN.findall(s))]
    # the problem before the product (sleepless nights, a limping dog) ranks above complaints about the product
    pains = sorted(pains, key=lambda s: 0 if (trig_rx and trig_rx.search(s)) or BEFORE.search(s) else 1)[:10]
    # objections: sentences from critical reviews (minus the praise inside them) + complaint sentences from any review
    # ('dogs love it, however the pump leaks')
    cand = [s for s in neg_units if not (is_positive(s) and not COMPLAINT.search(s))]
    def _after_but(s):   # 'dogs love it, however the pump leaks': the complaint comes after the 'but'
        m = WEAK_BUT.search(s)
        return bool(m and NEG.search(s[m.end():]))
    cand += [s for s in us if s not in crit and not is_positive(s) and (COMPLAINT.search(s) or _after_but(s))]
    if not cand:
        cand = [s for s in us if NEG.search(s)]
    off = cat_mod.spec(cat["id"]).get("objection_words_off", {})
    obj_rx = {k: re.compile(r"\b(?:" + ("|".join(a for a in rx.split("|") if a not in off[k]) if k in off else rx)
                            + r")\b", re.I) for k, rx in OBJECTIONS.items()}   # off: only flat alternatives
    obj_rx.update({k: v for k, v in c_obj.items()})
    obj = {}
    for s in dict.fromkeys(cand):
        for k, rx in obj_rx.items():
            if (_hits(rx, s) if k in NEGATABLE else rx.search(s)):
                obj.setdefault(k, []).append(s)
    n_types = collections.Counter(q for v in obj.values() for q in v)
    # quotes that are mainly about this objection first (a leak that also stained is a packaging quote first)
    objections = [{"objection": k, "mentions": len(v), "quotes": sorted(v, key=lambda q: n_types[q])[:3]} for k, v in
                  sorted(obj.items(), key=lambda kv: -len(kv[1]))]
    occ = collections.Counter()
    occ_q = {}
    for s in us:
        for k, rx in OCCASIONS.items():
            if re.search(r"\b(?:" + rx + r")\b", s, re.I):
                occ[k] += 1
                occ_q.setdefault(k, s)
    occasions = [{"occasion": k, "mentions": n, "example": occ_q[k]} for k, n in occ.most_common()]
    # buying triggers: the moment / problem that made them buy (an aging dog, a breakout, a move). Counted in
    # sentences that are not complaints, so 'still itchy' is an objection, not a trigger.
    trg = collections.Counter()
    trg_q = {}

    def tscore(s):   # an example that shows the before-state ('no longer limps') beats plain praise
        return qscore(s) + 3 * bool(BEFORE.search(s)) + 2 * bool(PAIN.search(s))
    for s in dict.fromkeys(us):
        if _neg(s) and not c_out.search(s):
            continue
        for k, rx in c_trg.items():
            if rx.search(s):
                trg[k] += 1
                if k not in trg_q or tscore(s) > tscore(trg_q[k]):
                    trg_q[k] = s
    triggers = [{"trigger": k, "mentions": n, "example": trg_q[k],
                 "engines": cat_mod.trigger_angles(cat["id"], k)} for k, n in trg.most_common() if n >= 2 or
                len(us) < 40]
    # proof: factual product claims only (numbers of customers/reviews/orders, warranty, tested...), not review
    # sentences that merely mention a time ('ordered on may 15', '2 weeks')
    proof = [s for s in us if PROOF.search(s) and (not REVIEWISH.search(s) or re.search(
        r"\d[\d,.]*\+?\s?(?:%|percent|customers|reviews|orders|sold|units|people|buyers)", s, re.I))][:8]
    secret = [s for s in us if SECRET.search(s)]
    eng = collections.Counter()
    why = collections.defaultdict(list)
    noise = cat_mod.spec(cat["id"])["noise"]
    for t in tag_engines(text):
        hits = [h for h in t["hits"] if h not in noise.get(t["engine"], [])]
        if not hits:
            continue
        eng[t["engine"]] += 2 * len(hits)
        why[t["engine"]].append("buyers mention " + ", ".join(hits[:3]))
    for o in occasions:
        for e in ANGLE_HINTS.get(o["occasion"], []):
            eng[e] += o["mentions"]
            why[e].append(f"{o['occasion']} gifts ({o['mentions']}x)")
    for t in triggers[:6]:
        for i, e in enumerate(t["engines"][:2]):
            eng[e] += t["mentions"] if i == 0 else max(1, t["mentions"] // 2)
            why[e].append(f"bought for: {t['trigger']} ({t['mentions']}x)")
    if secret:
        eng["hidden_secret"] += 4 * len(secret)
        why["hidden_secret"].append(f"buyers love the private / secret message ({len(secret)}x: "
                                    f"\"{secret[0][:80]}\")")
    if obj:
        top_obj = objections[0]["objection"]
        e = OBJECTION_ANGLE.get(top_obj, "class_clash")
        eng[e] += 1 + min(objections[0]["mentions"], 5) // 2
        why[e].append(f"answer the '{top_obj}' doubt inside the story")
    # the member's own angles (STYLE.md) first, when buyers echo them
    from .style import ANGLE_ENGINES
    style_hits = []
    for a in style_angles or []:
        words = [w for w in re.findall(r"[a-z]{4,}", a.lower()) if w not in STOP]
        n = sum(1 for s in us if any(w in s.lower() for w in words))
        if re.search(r"secret|private|only (?:she|i)|hidden|message", a, re.I):
            n += len(secret)
        es = [e for kw, el in ANGLE_ENGINES.items() if kw in a.lower() for e in el]
        if re.search(r"secret|private|hidden|message", a, re.I):
            es = ["hidden_secret"] + es
        style_hits.append({"angle": a, "mentions": n, "engines": list(dict.fromkeys(es))[:3]})
        for e in list(dict.fromkeys(es))[:2]:
            eng[e] += 4 + min(n, 5)
            why[e].append(f"your angle '{a}'" + (f" ({n} buyer mentions)" if n else ""))
    angles = []
    for e, _ in eng.most_common(5):
        en = ENGINES[e]
        angles.append({"engine": e, "name": en["name"], "why": "; ".join(dict.fromkeys(why[e]))[:240],
                       "product_role": en["product_role"], "turn": en["typical_turn"]})
    return {"product": product, "category": {"id": cat["id"], "label": cat["label"]}, "sentences": len(us),
            "negative_reviews": len(neg),
            "negative_note": f"reviews rated 1-{NEG_MAX_STARS} stars (or unrated ones that read negative)",
            "star_counts": star_counts(text), "from_json": bool(from_json), "buyer_phrases": buyer,
            "pain_points": pains, "objections": objections, "desires_outcomes": desires, "gift_occasions": occasions,
            "buying_triggers": triggers, "secret_message": secret[:6], "style_angles": style_hits,
            "proof_claims": proof, "proof_note": ("verbatim from the pasted text: verify each one (source + date) "
                                                  "before it goes in FACTS 'Proof'") if proof else
            "no proof claims in the text: keep FACTS 'Proof: none' until the member gives a real number",
            "frequent_phrases": phrases(us), "angles": angles}


def facts_md(a, product="", url="", pack_facts=None, pack_id=""):
    """pack_facts: the active brand pack's FACTS (parse_facts dict): brand, offer, rules... are prefilled from it;
    buyer words always come from the pasted reviews."""
    q = lambda xs: " | ".join(f'"{x}"' for x in xs)  # noqa: E731
    pf = {k: v for k, v in (pack_facts or {}).items() if v and not re.search(r"none in the pack|never invent", v, re.I)}
    who = ", ".join([o["occasion"] for o in a["gift_occasions"][:3]] +
                    [t["trigger"] for t in a.get("buying_triggers", [])[:3]][:max(0, 3 - len(a["gift_occasions"]))])
    g = lambda k, hint: f"- {k}: {pf[k.lower()]}" if pf.get(k.lower()) else f"- {k}: {hint}"  # noqa: E731
    prod = product or pf.get("product", "")
    lines = ["# Facts (DRAFT from research_product: check every line, fill the <...> ones)",
             "<!-- Generated from pasted reviews/comments" + (f" + the {pack_id} brand pack" if pf else "") +
             ". Quotes are verbatim. Claim nothing that is not true. -->",
             g("Brand", "<brand name exactly as it should be said and shown>"),
             g("Brand pronunciation", "<how it is said out loud, if it's not obvious>"),
             f"- Product: {prod}" if prod else "- Product: <short product name>",
             g("Product words", "<comma-separated words that would make a hook sound like an ad>"),
             g("What it is", "<one plain sentence>"),
             g("Options", "<colours / sizes / flavours / materials you are allowed to mention>"),
             g("Offer", "<the live offer, exactly as the brand runs it>"),
             g("Offer phrases", "<ways the offer may be said, separated by |>"),
             g("Where to buy", "<link below / tap below / link in bio>"),
             g("Extras that cost more", "<e.g. gift box>"),
             (f"- Buyer: {pf['buyer']}" if pf.get("buyer") else "- Buyer: <who buys it and for whom>")
             + (f" (reviews mention: {who})" if who else ""),
             f"- Buyer's own words: {q(a['buyer_phrases'][:5])}" if a["buyer_phrases"] else
             "- Buyer's own words: <3-5 short quotes from real reviews or comments>",
             f"- Proof: {pf['proof']}" if pf.get("proof") else "- Proof: none",
             g("Product photos", "<folder with real product photos>"),
             g("Never say", "<prices, delivery dates, claims the brand doesn't allow>"), "",
             "## Research notes (not read by script_check)", ""]
    if url:
        lines += [f"Collected from {url}", ""]
    sec = [("Pain points (before the product)", a["pain_points"]), ("Desires / outcomes", a["desires_outcomes"]),
           ("Secret / private message (buyers love that only she knows what it says)", a.get("secret_message", [])),
           ("Proof claims found (verify each: source + date)", a["proof_claims"])]
    for title, xs in sec:
        if xs:
            lines += [f"### {title}"] + [f"- \"{x}\"" for x in xs[:8]] + [""]
    if a["objections"]:
        lines += ["### Objections (from negative reviews: answer one inside the story)"]
        lines += [f"- {o['objection']} ({o['mentions']}x): \"{o['quotes'][0]}\"" for o in a["objections"][:6]] + [""]
    if a["gift_occasions"]:
        lines += ["### Gift occasions"] + [f"- {o['occasion']} ({o['mentions']}x)" for o in a["gift_occasions"][:8]] + [""]
    if a.get("buying_triggers"):
        lines += ["### Buying triggers (the moment or problem that made them buy)"]
        lines += [f"- {t['trigger']} ({t['mentions']}x): \"{t['example']}\"" for t in a["buying_triggers"][:8]] + [""]
    if a["frequent_phrases"]:
        lines += ["### Words buyers repeat"] + [", ".join(f"{p['phrase']} ({p['count']})"
                                                         for p in a["frequent_phrases"][:12])] + [""]
    if a["angles"]:
        lines += ["### Story angles (engines: drama://story-engines)"]
        lines += [f"- {x['name']} (`{x['engine']}`): {x['why']}" for x in a["angles"]] + [""]
    return "\n".join(lines)


def _asin(url):
    m = re.search(r"/(?:dp|gp/product|product-reviews)/([A-Z0-9]{10})", url or "")
    return m.group(1) if m else None


def plan(product, url=""):
    q = (product or "").strip()
    if not q and not url:
        raise ValueError("pass product (a name) or url")
    enc = urllib.parse.quote_plus
    urls = []
    asin = _asin(url)
    if asin:
        base = f"https://www.amazon.com/product-reviews/{asin}/"
        urls += [{"what": "Amazon critical reviews, newest first (objections)",
                  "url": base + "?filterByStar=critical&sortBy=recent"},
                 {"what": "Amazon reviews, newest first (buyer words)", "url": base + "?sortBy=recent"},
                 {"what": "Amazon 5-star reviews (outcomes, buying moments, gift stories)",
                  "url": base + "?filterByStar=five_star"}]
    if url:
        urls.append({"what": "The product page itself (reviews, Q&A, what it is)", "url": url})
    if q:
        urls += [{"what": "Amazon search (similar products' reviews)", "url": f"https://www.amazon.com/s?k={enc(q)}"},
                 {"what": "Reddit threads", "url": f"https://www.reddit.com/search/?q={enc(q)}&sort=top&t=all"},
                 {"what": "Reddit JSON (same search, raw)",
                  "url": f"https://www.reddit.com/search.json?q={enc(q)}&sort=top&t=all&limit=50"},
                 {"what": "TikTok videos + comments", "url": f"https://www.tiktok.com/search?q={enc(q + ' review')}"},
                 {"what": "YouTube reviews (read the comments)",
                  "url": f"https://www.youtube.com/results?search_query={enc(q + ' review')}"},
                 {"what": "Web: honest reviews", "url": f"https://www.google.com/search?q={enc(q + ' review reddit')}"},
                 ({"what": "Gift stories", "url": f"https://www.google.com/search?q={enc(q + ' gift reaction')}"}
                  if cat_mod.spec(cat_mod.detect("", q)["id"])["giftable"] else
                  {"what": "Before / after stories", "url": f"https://www.google.com/search?q={enc(q + ' before after')}"})]
    store = None
    if url and not asin:
        pu = urllib.parse.urlparse(url)
        store = f"{pu.scheme or 'https'}://{pu.hostname}" if pu.hostname else None
    out_extra = {}
    if store and "/products/" in (url or ""):
        handle = url.split("/products/")[1].split("?")[0].strip("/")
        out_extra["reviews_json"] = {
            "why": "Shopify-style store: the reviews app loads its reviews as JSON, which is cleaner and longer than "
                   "the visible page (often hundreds of reviews with star ratings).",
            "find_product_id": f"{store}/products/{handle}.js (or .json): the `id` field",
            "how": "Open the product page in your browser with DevTools > Network, filter 'review' (or 'judge', 'loox', "
                   "'okendo', 'yotpo', 'stamped'), scroll to the reviews / click 'more reviews', and copy the JSON "
                   "responses. Paste them straight into research_product text=<the JSON>: it reads review JSON.",
            "apps": {"Judge.me": "judge.me/reviews/reviews_for_widget?url=<shop>.myshopify.com&shop_domain=<shop>."
                                 "myshopify.com&platform=shopify&product_id=<id>&page=1&per_page=50",
                     "Loox": "loox.io/widget/<loox id>/reviews/<product id>?limit=50&page=1 (id in the page source)",
                     "Okendo": "api.okendo.io/v1/stores/<store id>/products/shopify-<product id>/reviews?limit=25",
                     "Yotpo": "api-cdn.yotpo.com/v1/widget/<app key>/products/<product id>/reviews.json?per_page=100"
                              "&page=1",
                     "Stamped": "stamped.io/api/widget/reviews?productId=<id>&apiKey=<public key>&storeUrl=<shop>"
                                "&page=1",
                     "other": "any XHR returning a list with rating + body fields: the app names differ, the shape "
                              "doesn't"}}
    return {"needs_text": True, "product": q, "urls": urls, **out_extra,
            "steps": ["Open each url with your own browser/web tool.",
                      "Copy review text, Q&A and comments as plain text (one review per paragraph; keep the star "
                      "rating like '2 stars' at the start when you can). Aim for 30-100 reviews, at least 10 critical.",
                      "Call research_product again with the same product and text=<everything you copied> "
                      "(and project_dir to write the FACTS draft). Review-app JSON works as text too.",
                      "Never invent reviews: only paste what you actually read."]}

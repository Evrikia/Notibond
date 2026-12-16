import calendar
import hashlib
import html
import json
import re
import unicodedata
from datetime import timezone
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import feedparser
from bs4 import BeautifulSoup
from dateutil.parser import parse
from defusedxml.ElementTree import fromstring
from langdetect import DetectorFactory, detect
from langdetect.lang_detect_exception import LangDetectException

from server.db import LANG, NAMES, now

DetectorFactory.seed = 17


def clean(v):
    v = html.unescape(str(v or ""))
    if "<" in v:
        v = BeautifulSoup(v, "html.parser").get_text(" ", strip=True)
    return " ".join(v.split())


def canonical(link):
    p = urlsplit(link.strip())
    if (
        not p.hostname
        or p.scheme not in ("http", "https")
        or p.username
        or "\\" in link
        or any(x.isspace() for x in link)
    ):
        raise ValueError("Invalid link")
    params = [
        (k, v)
        for k, v in parse_qsl(p.query, keep_blank_values=True)
        if not k.lower().startswith(("utm_", "at_", "fbclid", "gclid", "ocid", "mc_"))
    ]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path, urlencode(params), ""))


def stamp(t):
    if isinstance(t, tuple):
        return calendar.timegm(t)
    dt = parse(str(t))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def parse_items(raw, s):
    fmt = s["format"]
    if fmt == "feed":
        feed = feedparser.parse(raw)
        for e in feed.entries:
            body = e.get("summary", "")
            media = (
                e.get("media_content", [])
                + e.get("media_thumbnail", [])
                + e.get("enclosures", [])
            )
            options = [
                (
                    int(str(m.get("width", "0")))
                    if str(m.get("width", "0")).isdigit()
                    else 0,
                    m.get("url") or m.get("href"),
                )
                for m in media
                if (m.get("url") or m.get("href"))
                and (
                    str(m.get("type", "image")).startswith("image")
                    or m.get("medium") == "image"
                )
                and m.get("medium") not in ("video", "audio")
            ]
            img = max(options, default=(0, None))[1]
            if not img and "<img" in body:
                img = BeautifulSoup(body, "html.parser").find("img")
                img = img.get("src") if img else None
            yield dict(
                title=e.get("title"),
                summary=body,
                url=e.get("link"),
                published=e.get("published_parsed") or e.get("updated_parsed"),
                image=img,
                labels=" ".join(t.get("term", "") for t in e.get("tags", [])),
                language=e.get("language") or feed.feed.get("language"),
                item_language=e.get("language")
                if e.get("language") != feed.feed.get("language")
                else None,
            )
    elif fmt == "sitemap":
        for entry in fromstring(raw).findall("{*}url"):
            yield dict(
                title=entry.findtext(".//{*}title"),
                url=entry.findtext("{*}loc"),
                published=entry.findtext(".//{*}publication_date")
                or entry.findtext("{*}lastmod"),
                image=entry.findtext(".//{*}image/{*}loc"),
            )
    elif fmt == "json":
        doc = json.loads(raw)
        for i in (
            doc
            if isinstance(doc, list)
            else doc.get("items", doc.get("articles", doc.get("results", [])))
        ):
            yield dict(
                title=i.get("title") or i.get("headline"),
                url=i.get("url") or i.get("link"),
                published=i.get("date_published")
                or i.get("publishedAt")
                or i.get("published_date")
                or i.get("datePublished"),
                summary=i.get("summary") or i.get("description") or i.get("abstract"),
                image=i.get("image") or i.get("urlToImage"),
            )
    elif fmt == "metadata":
        doc = BeautifulSoup(raw, "html.parser")
        for block in doc.select('script[type="application/ld+json"]'):
            try:
                data = json.loads(block.string)
            except Exception:
                continue
            for d in data if isinstance(data, list) else data.get("@graph", [data]):
                if isinstance(d, dict) and d.get("headline"):
                    im = d.get("image")
                    if isinstance(im, list):
                        im = next(iter(im), None)
                    yield dict(
                        title=d["headline"],
                        url=d.get("url") or s["url"],
                        published=d.get("datePublished"),
                        summary=d.get("description"),
                        image=im.get("url") if isinstance(im, dict) else im,
                    )
        tags = {
            k.get("property"): k.get("content") for k in doc.select("meta[property]")
        }
        if tags.get("og:title"):
            yield dict(
                title=tags["og:title"],
                url=tags.get("og:url") or s["url"],
                summary=tags.get("og:description"),
                image=tags.get("og:image"),
                published=tags.get("article:published_time"),
            )


def normalize(t):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", t).casefold()))


aliases = {
    name.lower(): key for key, name in NAMES.items() if key not in ("GE", "JO", "TD")
}
for key, words in dict(
    US="usa|u.s.|united states of america|american|washington|new york|california|white house",
    GB="uk|u.k.|britain|england|london|british|scotland|wales",
    JP="japanese|tokyo|osaka|日本|東京",
    BR="brasil|brazilian|são paulo|rio de janeiro",
    FR="paris|french|france",
    AM="armenian|yerevan",
    RU="russian|moscow|russie|rússia",
    UA="ukrainian|kyiv|ucrânia",
    CN="chinese|beijing|chine",
    AU="australian|sydney|melbourne",
    IN="indian|new delhi|mumbai",
    IL="israeli|tel aviv",
    PS="gaza|palestinian|west bank",
    DE="german|deutschland|berlin",
    CA="canadian|toronto|ottawa",
    KR="seoul|south korean",
    AE="uae|dubai",
    TR="turkey|istanbul",
    GE="tbilisi|georgian government",
    JO="amman|jordanian",
    TD="n’djamena",
    ES="españa|madrid|spanish",
    IT="italia|italian|rome",
    MX="méxico|mexican",
    ZA="south african|cape town|johannesburg",
    IR="tehran|iranian",
    PK="pakistani|karachi|islamabad",
).items():
    for w in words.split("|"):
        aliases[w] = key
for names in (
    "US:estados unidos|états-unis|vereinigte staaten|ee. uu.",
    "GB:reino unido|royaume-uni",
    "DE:allemagne|alemanha|alemania",
    "ES:espagne|espanha",
    "FR:frança|francia",
    "JP:japon|japón|japão",
    "BR:brésil",
    "IT:italie|itália",
    "CN:pequim|pékin",
    "IN:índia|inde",
    "UA:ucrania",
    "RU:rusia",
    "CA:canadá",
    "KR:corée du sud",
    "PS:palestina",
):
    for name in names[3:].split("|"):
        aliases[name] = names[:2]
geo = re.compile(
    r"(?<!\w)("
    + "|".join(map(re.escape, sorted(aliases, key=len, reverse=True)))
    + r")(?!\w)"
)


def places(t):
    return sorted({aliases[w] for w in geo.findall(t.lower())})


keywords = {
    "Sports": "sport|football|soccer|world cup|tennis|cricket|nba|league|olympic|futebol|champion|tournament|rugby|baseball|f1|athlet|match",
    "Health": "health|medic|hospital|vaccine|doctor|virus|cancer|disease|saúde|santé|patient",
    "Technology": "tech|ai\\b|software|cyber|robot|apple|google|microsoft|chip|openai|internet|digital|smartphone|artificial intelligence",
    "Environment": "environment|climate|climat|emission|recycling|pollution|flood|typhoon|wildfire|renewable|storm|drought|weather|forest|earthquake|hurricane|clima",
    "Science": "science|scientist|scientific|space|nasa|mars|moon|physics|astronom|research|fossil|satellite",
    "Education": "school|educa|universit|student|college|teacher|exam",
    "Culture": "culture|film|music|trailer|movie|art\\b|book|festival|concert|cinema|museum|theatre|singer|actor|celebrity",
    "Economics": "econom|inflation|central bank|rates|unemployment|tariff|tax|budget|gdp|recession|finance|fed\\b",
    "Business": "business|company|companies|startup|stocks|market|shares|billion|sales|invest|bank|industry|trade|profit|oil",
    "International relations": "diploma|summit|war\\b|ceasefire|sanction|nato|treaty|peace|ambassador|g20|foreign|military|troops|missile|airstrike|talks|conflict|united nations",
    "Politics": "politic|minister|president|govern|election|parliament|congress|senate|vote|democra|trump|law\\b|court|senator|eleiç|gouvernement|politik|élection",
}
rules = {k: re.compile(r"\b(?:" + v + ")", re.I) for k, v in keywords.items()}


def category(t):
    return next((k for k, r in rules.items() if r.search(t)), "General")


def article_language(d, s, text):
    """Keep an explicit article locale and detect each item on mixed feeds."""

    def code(value):
        return str(value or "").lower().replace("_", "-").split("-")[0]

    item = code(d.get("item_language"))
    if item in LANG and item != "und":
        return item
    # A generic site tag is often wrong for a dedicated language channel.
    if s["language"] != "und":
        return s["language"]
    try:
        guess = code(detect(text))
    except LangDetectException:
        guess = None
    if guess in LANG:
        return guess
    inherited = code(d.get("language"))
    return inherited if inherited in LANG else "und"


def process(d, s):
    title = clean(d["title"])[:600]
    link = canonical(urljoin(s["url"], d["url"])) if d["url"] else ""
    pub = stamp(d["published"])
    if len(title) < 6 or not link or pub > now() + 300 or pub < now() - 86400 * 30:
        raise ValueError("Missing or stale metadata")
    summary = clean(d.get("summary"))
    if summary.startswith(title):
        summary = summary[len(title) :].strip()
    if len(summary) > 350:
        summary = summary[:348].rsplit(" ", 1)[0] + "…"
    text = title + " " + summary
    lang = article_language(d, s, text)
    img = d.get("image")
    if img and isinstance(img, str) and s["images"]:
        img = urljoin(s["url"], html.unescape(img))
        if not img.startswith("https://") or re.search(
            r"pixel|/ads/|gravatar|/[^/]*logo[^/]*|\.gif$", img
        ):
            img = None
    else:
        img = None
    key = normalize(title)
    digest = hashlib.sha256(
        (key + " " + normalize(summary or link)).encode()
    ).hexdigest()
    return dict(
        title=title,
        summary=summary,
        url=link,
        published=pub,
        updated=now(),
        language=lang,
        image=img,
        source=s["id"],
        category=category(title + " " + d.get("labels", "") + " " + summary),
        digest=digest,
        search=normalize(text),
    ), places(text)

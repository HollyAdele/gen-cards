#!/usr/bin/env python3
"""
Gen Cards - genealogy cards, generated
======================================

Give it one or more FamilySearch person IDs and it makes printable
"Pokemon-style" ancestor cards: a FRONT page image and a BACK page image,
9 cards per page (3 x 3).  The back page is mirrored left-to-right so that
when you print the front on one side of the paper and the back on the other
(flipping on the long edge), every back lands behind its own front.

Quick start
-----------
    pip install pillow requests
    python3 gen_cards.py KWCB-HZV LZ5T-8MN  --token YOUR_FS_TOKEN

Everything the program learned is saved to a  ...-cards.json  file in cards/.  You can edit
that file (fix a fact, shorten a place list, swap a photo path) and redraw
without touching FamilySearch again:

    python3 gen_cards.py --from-json cards/<name>-cards.json

See README.md for how to get a token and all options.
"""

import argparse
import datetime as _dt
import io
import json
import math
import os
import re
import sys
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps
except ImportError:  # pragma: no cover
    sys.exit("This program needs Pillow:   pip install pillow requests")

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"

# --------------------------------------------------------------------------
# Geometry.  Everything is designed in "card units": a card is 200 x 280
# units (the same proportions as the original Figma cards, 2.5" x 3.5").
# At 300 DPI one unit = 3.75 pixels.
# --------------------------------------------------------------------------
CARD_W, CARD_H = 200, 280
DPI = 300
S = (2.5 * DPI) / CARD_W          # pixels per card unit (3.75 at 300 DPI)
CARD_PX = (round(CARD_W * S), round(CARD_H * S))   # 750 x 1050

PAPER = {"letter": (8.5, 11.0), "a4": (8.27, 11.69)}

INK = (34, 34, 34)
LABEL = (68, 68, 68)
GREY_TEXT = (125, 125, 125)
RULE = (190, 190, 190)
OUTLINE = (175, 175, 175)
FRAME = (181, 181, 181)

# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------
_font_cache = {}


def font(size_units, italic=False, weight=400):
    key = (round(size_units * S), italic, weight)
    if key in _font_cache:
        return _font_cache[key]
    path = ASSETS / ("Roboto-Italic.ttf" if italic else "Roboto.ttf")
    f = ImageFont.truetype(str(path), key[0])
    try:
        f.set_variation_by_axes([weight, 100])
    except Exception:
        pass
    _font_cache[key] = f
    return f


def text_w(txt, f):
    return f.getlength(txt)


def P(v):
    """card units -> pixels"""
    return v * S


# --------------------------------------------------------------------------
# Small helpers for dates / places
# --------------------------------------------------------------------------
YEAR_RE = re.compile(r"(\d{4})")


def year_of(date_obj):
    """Pull a 4-digit year out of a GEDCOM-X date dict or a string."""
    if not date_obj:
        return None
    if isinstance(date_obj, dict):
        for k in ("formal", "original"):
            v = date_obj.get(k)
            if v:
                m = YEAR_RE.search(v)
                if m:
                    return int(m.group(1))
        norm = date_obj.get("normalized") or []
        for n in norm:
            m = YEAR_RE.search(n.get("value", ""))
            if m:
                return int(m.group(1))
        return None
    m = YEAR_RE.search(str(date_obj))
    return int(m.group(1)) if m else None


def full_date_of(date_obj):
    """Return a datetime.date if the formal date has year-month-day."""
    if not isinstance(date_obj, dict):
        return None
    formal = date_obj.get("formal") or ""
    m = re.search(r"[+-]?(\d{4})-(\d{2})-(\d{2})", formal)
    if m and not formal.startswith("A"):
        try:
            return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    return None


US_NAMES = {"united states", "united states of america", "usa", "u.s.a.", "us"}
US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york", "north carolina",
    "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania", "rhode island",
    "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "west virginia", "wisconsin", "wyoming",
    "district of columbia", "utah territory", "dakota territory", "idaho territory",
    "arizona territory", "washington territory", "nebraska territory",
    "oklahoma territory", "indian territory", "new mexico territory",
    "wyoming territory", "colorado territory", "montana territory",
}


def short_place(original):
    """'Omaha, Douglas, Nebraska, United States' -> 'Omaha, Nebraska'
       'Chester, Cheshire, England'               -> 'Chester, England'"""
    if not original:
        return None
    parts = [p.strip() for p in original.split(",") if p.strip()]
    if not parts:
        return None
    if parts[-1].lower() in US_NAMES:
        parts = parts[:-1]
        if not parts:
            return "United States"
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]}, {parts[-1]}"


def region_of(original):
    """Just the state (US) or the country (elsewhere)."""
    if not original:
        return None
    parts = [p.strip() for p in original.split(",") if p.strip()]
    if not parts:
        return None
    if parts[-1].lower() in US_NAMES:
        parts = parts[:-1]
        return parts[-1] if parts else "United States"
    return parts[-1]


def place_original(fact):
    pl = fact.get("place") or {}
    if pl.get("original"):
        return pl["original"]
    for n in pl.get("normalized") or []:
        if n.get("value"):
            return n["value"]
    return None


# --------------------------------------------------------------------------
# FamilySearch client
# --------------------------------------------------------------------------
class FamilySearch:
    BASE = "https://api.familysearch.org"

    def __init__(self, token):
        import requests
        self.requests = requests
        self.s = requests.Session()
        self.token = token
        self.s.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/x-fs-v1+json",
            "User-Agent": "GenCards/1.0 (personal family history project)",
        })

    def get(self, path, **params):
        r = self.s.get(self.BASE + path, params=params or None, timeout=30)
        if r.status_code == 401:
            sys.exit("FamilySearch said the token is not valid (401). Sign in to "
                     "familysearch.org again and copy a fresh token (see README).")
        if r.status_code in (204, 404):
            return None
        r.raise_for_status()
        return r.json() if r.content else None

    # --- tree reads ---------------------------------------------------------
    def person(self, pid):
        return self.get(f"/platform/tree/persons/{pid}")

    def parents(self, pid):
        return self.get(f"/platform/tree/persons/{pid}/parents")

    def spouses(self, pid):
        return self.get(f"/platform/tree/persons/{pid}/spouses")

    def children(self, pid):
        return self.get(f"/platform/tree/persons/{pid}/children")

    def ancestry(self, pid, generations=8):
        return self.get("/platform/tree/ancestry", person=pid, generations=generations)

    def portrait(self, pid):
        """Return raw image bytes of the person's portrait photo, or None."""
        url = f"{self.BASE}/platform/tree/persons/{pid}/portrait"
        r = self.s.get(url, allow_redirects=False, timeout=30,
                       headers={"Accept": "image/*"})
        hops = 0
        while r.status_code in (301, 302, 303, 307, 308) and hops < 5:
            loc = r.headers.get("Location")
            if not loc:
                return None
            # try with our auth header first, then without (signed URLs)
            r = self.s.get(loc, allow_redirects=False, timeout=30,
                           headers={"Accept": "image/*"})
            if r.status_code in (401, 403):
                r = self.requests.get(loc, timeout=30, allow_redirects=False)
            hops += 1
        if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image"):
            return r.content
        return None


def _pid_of(ref):
    """Relationship parties come as {'resourceId': 'XXXX-XXX', 'resource': '...'}"""
    if not ref:
        return None
    if ref.get("resourceId"):
        return ref["resourceId"]
    res = ref.get("resource", "")
    m = re.search(r"persons/([A-Z0-9]{4}-[A-Z0-9]{3,4})", res)
    return m.group(1) if m else None


def _persons_by_id(payload):
    return {p["id"]: p for p in (payload or {}).get("persons", [])}


def _cap_parties(rel):
    """child-and-parents relationship -> (parent1, parent2, child) ids
       (handles both the newer parent1/parent2 and older father/mother keys)."""
    p1 = _pid_of(rel.get("parent1") or rel.get("father"))
    p2 = _pid_of(rel.get("parent2") or rel.get("mother"))
    ch = _pid_of(rel.get("child"))
    return p1, p2, ch


def name_parts(person):
    """-> (full, given, surname)"""
    disp = person.get("display", {})
    full = disp.get("name") or ""
    given = surname = ""
    names = person.get("names") or []
    names = sorted(names, key=lambda n: not n.get("preferred"))
    for n in names:
        for form in n.get("nameForms") or []:
            for part in form.get("parts") or []:
                t = part.get("type", "")
                if t.endswith("/Given"):
                    given = part.get("value", "")
                elif t.endswith("/Surname"):
                    surname = part.get("value", "")
            if not full:
                full = form.get("fullText", "")
            if given or surname:
                break
        if given or surname:
            break
    if not (given or surname) and full:
        bits = full.split()
        given, surname = " ".join(bits[:-1]), bits[-1] if bits else ""
    if not full:
        full = f"{given} {surname}".strip()
    return full.strip(), given.strip(), surname.strip()


def gender_of(person):
    g = (person.get("display", {}).get("gender") or
         (person.get("gender") or {}).get("type", ""))
    g = g.lower()
    if g.endswith("female"):
        return "female"
    if g.endswith("male"):
        return "male"
    return "unknown"


FACT_ORDER = ["Birth", "Christening", "Baptism", "Residence", "Census", "Emigration",
              "Immigration", "Naturalization", "Marriage", "MilitaryService",
              "Occupation", "Death", "Burial"]


def fact_kind(fact):
    t = fact.get("type", "")
    return t.rsplit("/", 1)[-1]


def fetch_card(fs, pid, child_hint=None):
    """Read everything needed for one card.  Returns a plain dict."""
    print(f"  reading {pid} ...", flush=True)
    data = fs.person(pid)
    if not data or not data.get("persons"):
        print(f"    !! could not read {pid} - skipped")
        return None
    person = data["persons"][0]
    real_pid = person.get("id", pid)
    full, given, surname = name_parts(person)
    gender = gender_of(person)
    facts = list(person.get("facts") or [])

    # ---- parents -------------------------------------------------------
    father = mother = None
    pdata = fs.parents(real_pid)
    if pdata:
        people = _persons_by_id(pdata)
        parent_ids = []
        for rel in pdata.get("childAndParentsRelationships", []):
            p1, p2, ch = _cap_parties(rel)
            if ch == real_pid:
                parent_ids = [x for x in (p1, p2) if x]
                break
        if not parent_ids:
            parent_ids = [k for k in people if k != real_pid]
        for ppid in parent_ids:
            pp = people.get(ppid)
            if not pp:
                continue
            f_, g_, s_ = name_parts(pp)
            entry = {"pid": ppid, "name": f_, "given": g_, "surname": s_}
            if gender_of(pp) == "female" and not mother:
                mother = entry
            elif not father:
                father = entry
            elif not mother:
                mother = entry

    # ---- spouses (and marriage facts) ---------------------------------
    spouses = []
    sdata = fs.spouses(real_pid)
    if sdata:
        people = _persons_by_id(sdata)
        for rel in sdata.get("relationships", []):
            a, b = _pid_of(rel.get("person1")), _pid_of(rel.get("person2"))
            other = b if a == real_pid else a
            if other and other in people:
                f_, g_, s_ = name_parts(people[other])
                spouses.append({"pid": other, "name": f_, "given": g_, "surname": s_})
            for f in rel.get("facts") or []:
                facts.append(f)
        if not spouses:
            for k, pp in people.items():
                if k != real_pid:
                    f_, g_, s_ = name_parts(pp)
                    spouses.append({"pid": k, "name": f_, "given": g_, "surname": s_})

    # ---- children ------------------------------------------------------
    children = []
    other_parent_of = {}
    cdata = fs.children(real_pid)
    if cdata:
        people = _persons_by_id(cdata)
        for rel in cdata.get("childAndParentsRelationships", []):
            p1, p2, ch = _cap_parties(rel)
            if ch and real_pid in (p1, p2):
                other_parent_of[ch] = p2 if p1 == real_pid else p1
        for k, pp in people.items():
            if k == real_pid or k in [s["pid"] for s in spouses]:
                continue
            if other_parent_of and k not in other_parent_of:
                continue
            f_, g_, s_ = name_parts(pp)
            children.append({"pid": k, "name": f_, "given": g_, "surname": s_})

    # ---- dates / age ---------------------------------------------------
    birth = next((f for f in facts if fact_kind(f) in ("Birth",)), None) or \
        next((f for f in facts if fact_kind(f) in ("Christening", "Baptism")), None)
    death = next((f for f in facts if fact_kind(f) == "Death"), None) or \
        next((f for f in facts if fact_kind(f) == "Burial"), None)
    by = year_of(birth.get("date")) if birth else None
    dy = year_of(death.get("date")) if death else None
    disp = person.get("display", {})
    if not by:
        by = year_of(disp.get("birthDate"))
    if not dy:
        dy = year_of(disp.get("deathDate"))
    age = None
    bd = full_date_of(birth.get("date")) if birth else None
    dd = full_date_of(death.get("date")) if death else None
    if bd and dd:
        age = dd.year - bd.year - ((dd.month, dd.day) < (bd.month, bd.day))
    elif by and dy:
        age = dy - by

    # ---- places (in life order) ---------------------------------------
    places = collect_places(facts, disp)

    # ---- photo ---------------------------------------------------------
    photo_bytes = None
    try:
        photo_bytes = fs.portrait(real_pid)
    except Exception as e:  # network hiccup - just use the placeholder
        print(f"    (photo download failed: {e})")

    card = {
        "pid": real_pid,
        "name": full,
        "given": given,
        "surname": surname,
        "gender": gender,
        "birth_year": by,
        "death_year": dy,
        "age": age,
        "children_count": len(children),
        "places": places,
        "father": father,
        "mother": mother,
        "spouses": spouses,
        "children": children,
        "other_parent_of": other_parent_of,
        "facts_raw": slim_facts(facts),
        "child": None,
        "spouse": None,
        "info": None,
        "info_source": None,
        "photo": None,
        "_photo_bytes": photo_bytes,
    }
    if child_hint:
        card["_child_hint"] = child_hint
    return card


def slim_facts(facts):
    out = []
    for f in facts:
        out.append({
            "type": fact_kind(f),
            "year": year_of(f.get("date")),
            "date": (f.get("date") or {}).get("original"),
            "place": place_original(f),
            "value": f.get("value"),
        })
    return out


def collect_places(facts, disp=None):
    rank = {k: i for i, k in enumerate(FACT_ORDER)}
    items = []
    for i, f in enumerate(facts):
        kind = fact_kind(f)
        if kind not in ("Birth", "Christening", "Baptism", "Residence", "Census",
                        "Emigration", "Immigration", "Naturalization", "Marriage",
                        "MilitaryService", "Death", "Burial"):
            continue
        orig = place_original(f)
        if not orig:
            continue
        yr = year_of(f.get("date"))
        # undated birth sorts first, undated death/burial last
        if yr is None:
            yr = -1 if kind in ("Birth", "Christening", "Baptism") else (
                10**6 if kind in ("Death", "Burial") else 10**5)
        items.append((yr, rank.get(kind, 50), i, kind, orig))
    if not items and disp:
        for k, kind in (("birthPlace", "Birth"), ("deathPlace", "Death")):
            if disp.get(k):
                items.append((0 if kind == "Birth" else 1, 0, 0, kind, disp[k]))
    items.sort()
    has_death = any(it[3] == "Death" for it in items)
    out = []
    for yr, _, _, kind, orig in items:
        if kind == "Burial" and has_death:
            continue          # buried is not "lived"
        out.append(orig)
    # de-duplicate (keep first time each place appears)
    seen, uniq = set(), []
    for o in out:
        key = short_place(o).lower()
        if key not in seen:
            seen.add(key)
            uniq.append(o)
    return uniq


# --------------------------------------------------------------------------
# "Information" line: pick a true, interesting fact
# --------------------------------------------------------------------------
# Every entry here is a well-documented event that happened in that year.
YEAR_EVENTS = {
    1776: "the Declaration of Independence was signed",
    1787: "the U.S. Constitution was written",
    1789: "George Washington became the first U.S. President",
    1803: "the Louisiana Purchase doubled the size of the U.S.",
    1804: "Lewis and Clark set out to explore the West",
    1807: "Robert Fulton's steamboat began service on the Hudson",
    1812: "the War of 1812 began",
    1815: "Napoleon was defeated at Waterloo",
    1825: "the Erie Canal opened",
    1830: "the Church of Jesus Christ was organized",
    1844: "the first long-distance telegraph message was sent",
    1846: "the Mexican-American War began",
    1847: "the first pioneers entered the Salt Lake Valley",
    1848: "gold was discovered in California",
    1851: "London's Crystal Palace held the Great Exhibition",
    1859: "Darwin published On the Origin of Species",
    1860: "the Pony Express began carrying mail",
    1861: "the American Civil War began",
    1863: "Lincoln gave the Gettysburg Address",
    1865: "the Civil War ended and Lincoln was assassinated",
    1867: "the U.S. bought Alaska from Russia",
    1869: "the transcontinental railroad was completed in Utah",
    1871: "the Great Chicago Fire burned much of the city",
    1872: "Yellowstone became the world's first national park",
    1873: "Levi Strauss patented riveted blue jeans",
    1876: "Alexander Graham Bell patented the telephone",
    1877: "Thomas Edison invented the phonograph",
    1879: "Edison demonstrated his light bulb",
    1883: "the Brooklyn Bridge opened",
    1886: "the Statue of Liberty was dedicated",
    1889: "the Eiffel Tower was completed",
    1891: "basketball was invented",
    1893: "the Salt Lake Temple was dedicated",
    1896: "Utah became a state and the modern Olympics began",
    1898: "the Spanish-American War was fought",
    1903: "the Wright brothers made the first airplane flight",
    1906: "an earthquake destroyed much of San Francisco",
    1908: "Ford introduced the Model T",
    1912: "the Titanic sank",
    1914: "World War I began and the Panama Canal opened",
    1918: "World War I ended",
    1920: "U.S. women won the right to vote",
    1927: "Charles Lindbergh flew solo across the Atlantic",
    1929: "the stock market crashed",
    1933: "Prohibition ended in the U.S.",
    1935: "Hoover Dam was dedicated",
    1937: "the Golden Gate Bridge opened",
    1939: "World War II began",
    1941: "Pearl Harbor was attacked",
    1945: "World War II ended",
    1947: "Jackie Robinson joined Major League Baseball",
    1953: "Mount Everest was first climbed",
    1955: "Disneyland opened",
    1957: "Sputnik, the first satellite, was launched",
    1961: "the first human traveled to space",
    1963: "President Kennedy was assassinated",
    1969: "astronauts first walked on the Moon",
    1981: "the first Space Shuttle launched",
    1989: "the Berlin Wall fell",
    1991: "the Soviet Union broke apart",
}

# World population estimates (billions), UN / HYDE / Our World in Data.
WORLD_POP = [(1700, 0.60), (1750, 0.79), (1800, 0.98), (1850, 1.26), (1900, 1.65),
             (1910, 1.75), (1920, 1.86), (1927, 2.00), (1930, 2.07), (1940, 2.30),
             (1950, 2.50), (1960, 3.02), (1970, 3.70), (1974, 4.00), (1980, 4.44),
             (1987, 5.00), (1990, 5.33), (1999, 6.00), (2000, 6.15), (2010, 6.96),
             (2020, 7.84), (2022, 8.00), (2030, 8.55)]


def world_pop(year):
    if year is None:
        return None
    pts = WORLD_POP
    if year <= pts[0][0]:
        return pts[0][1]
    for (y0, p0), (y1, p1) in zip(pts, pts[1:]):
        if y0 <= year <= y1:
            return p0 + (p1 - p0) * (year - y0) / (y1 - y0)
    return pts[-1][1]


INTERESTING = re.compile(
    r"\b(served|mission|war|soldier|army|navy|marine|immigrat|emigrat|crossed|"
    r"pioneer|built|founded|invent|first|only|survived|elected|mayor|bishop|"
    r"sheriff|captain|teacher|doctor|nurse|musician|sang|played|famous|known for|"
    r"loved|ship|wagon|handcart|homestead|gold|rescued|award|medal|business|"
    r"store|mill|farm|ranch|church|temple|polygam|prison|escaped|flood|fire)\w*",
    re.I)


def sentences(text):
    text = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", text) if s.strip()]


def lower_first(s):
    return s[:1].lower() + s[1:] if s and not s[:2].isupper() else s


def fact_candidates(card):
    """Return a list of (score, text, source).  Higher score = better."""
    cands = []
    facts = card.get("facts_raw") or []
    he = "He" if card.get("gender") == "male" else ("She" if card.get("gender") == "female" else "They")

    # 1. Life sketch sentences - the best source of a true story
    for f in facts:
        if f["type"] == "LifeSketch" and f.get("value"):
            for s in sentences(f["value"]):
                if 20 <= len(s) <= 100:
                    hits = len(INTERESTING.findall(s))
                    boring = re.search(r"\b(was born|were born|passed away|died|buried)\b", s, re.I)
                    score = 60 + 8 * hits - (25 if boring else 0)
                    cands.append((score, s, "Life sketch on FamilySearch"))

    # 2. Military service
    for f in facts:
        if f["type"] == "MilitaryService":
            bits = []
            if f.get("value"):
                txt = f"Military service: {f['value']}"
            else:
                txt = "Served in the military"
                if f.get("year"):
                    bits.append(f"in {f['year']}")
                if f.get("place"):
                    bits.append(f"in {short_place(f['place'])}")
                txt = " ".join([txt] + bits)
            cands.append((70, txt.rstrip(".") + ".", "Military service fact"))
            break

    # 3. Immigration / emigration / naturalization
    for f in facts:
        if f["type"] in ("Immigration", "Emigration", "Naturalization"):
            verb = {"Immigration": "Immigrated", "Emigration": "Emigrated",
                    "Naturalization": "Became a citizen"}[f["type"]]
            txt = verb
            if f.get("place"):
                txt += (" to " if f["type"] == "Immigration" else
                        " from " if f["type"] == "Emigration" else " in ") + short_place(f["place"])
            if f.get("year"):
                txt += f" in {f['year']}"
                ev = YEAR_EVENTS.get(f["year"])
                if ev:
                    txt += f", the year {ev}"
            cands.append((65, txt + ".", f"{f['type']} fact"))
            break

    # 4. Occupation(s)
    occs = []
    for f in facts:
        if f["type"] == "Occupation" and f.get("value"):
            v = f["value"].strip().rstrip(".")
            if v.lower() not in [o.lower() for o in occs]:
                occs.append(v)
    if occs:
        nice = [lower_first(o) for o in occs[:3]]
        if len(nice) == 1:
            txt = f"Worked as {article(nice[0])} {nice[0]}."
        else:
            txt = "Worked as " + ", ".join(f"{article(o)} {o}" for o in nice[:-1]) + \
                  f" and {article(nice[-1])} {nice[-1]}."
        cands.append((50, txt, "Occupation fact"))

    # 5. Something that happened the year they were born / married / died
    by, dy = card.get("birth_year"), card.get("death_year")
    my = next((f["year"] for f in facts if f["type"] == "Marriage" and f.get("year")), None)
    for yr, label, sc in ((by, "Born the year", 40), (my, "Married the year", 38),
                          (dy, "Died the year", 36)):
        if yr and yr in YEAR_EVENTS:
            cands.append((sc, f"{label} {YEAR_EVENTS[yr]}.", f"Historical event, {yr}"))

    # 6. Lived to see ... (events during their life, when long-lived)
    if by and dy and dy - by >= 60:
        seen = [y for y in sorted(YEAR_EVENTS) if by + 5 <= y <= dy]
        if len(seen) >= 2:
            a, b = YEAR_EVENTS[seen[0]], YEAR_EVENTS[seen[-1]]
            pron = {"He": "his", "She": "her"}.get(he, "their")
            if len(a) + len(b) < 80:
                cands.append((30, f"In {pron} lifetime, {a} and {b}.",
                              f"Historical events, {seen[0]} & {seen[-1]}"))

    # 7. Always available: world population growth during their life
    if by and dy and dy > by:
        inc = world_pop(dy) - world_pop(by)
        if inc >= 0.05:
            txt = f"Lifetime world population increase: {fmt_billion(inc)} billion"
            cands.append((20, txt, "World population estimates (UN / Our World in Data)"))
    return cands


def fmt_billion(x):
    s = f"{x:.1f}"
    s = s.rstrip("0").rstrip(".") if "." in s else s
    return s.lstrip("0") if s.startswith("0.") else s


def article(word):
    return "an" if word[:1].lower() in "aeiou" else "a"


def ai_fact(card, api_key, model):
    """Optional: ask Claude to write the two-line fact from the FamilySearch data."""
    import requests
    payload = {k: card.get(k) for k in ("name", "gender", "birth_year", "death_year",
                                        "age", "children_count", "places", "facts_raw")}
    prompt = (
        "You write the 'Information' line on a child-friendly ancestor trading card.\n"
        "Using ONLY the FamilySearch data below (plus widely documented historical "
        "events from the years given), write ONE cool, true fact about this person. "
        "Prefer a story or detail about them; otherwise their occupation, a place they "
        "lived, or a notable event from the year they were born, married or died. "
        "Do not invent anything. Maximum 80 characters. Reply with the fact only.\n\n"
        + json.dumps(payload, ensure_ascii=False, indent=1))
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": api_key, "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": 120,
              "messages": [{"role": "user", "content": prompt}]},
        timeout=60)
    r.raise_for_status()
    text = "".join(b.get("text", "") for b in r.json().get("content", []))
    return text.strip().strip('"').strip()


def choose_info(card, use_ai=False, api_key=None, model=None):
    if use_ai and api_key:
        try:
            t = ai_fact(card, api_key, model)
            if t and fits_lines(t, INFO_SIZES, INFO_W, 2):
                return t, "Written by Claude from FamilySearch data - please double-check"
        except Exception as e:
            print(f"    (AI fact failed, using built-in rules: {e})")
    cands = sorted(fact_candidates(card), key=lambda c: -c[0])
    cands = [c for c in cands if fits_lines(c[1], INFO_SIZES, INFO_W, 2)]
    if not cands:
        return "", ""
    best = cands[0]
    # if the best fact only fills one line, add a second short fact
    f0 = font(INFO_SIZES[0])
    if text_w(best[1], f0) < P(INFO_W) * 0.95:
        for c in cands[1:]:
            if c[2] == best[2]:
                continue
            combo = best[1].rstrip(".") + ". " + c[1]
            if len(wrap(combo, f0, P(INFO_W))) <= 2:
                return combo, f"{best[2]}; {c[2]}"
    return best[1], best[2]


# --------------------------------------------------------------------------
# Text layout helpers
# --------------------------------------------------------------------------
def wrap(text, f, max_px):
    words = text.split()
    lines, cur = [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if text_w(trial, f) <= max_px or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


INFO_SIZES = [8.8, 8.2, 7.6]
INFO_W = 178
PLACE_W = 178


def fits_lines(text, sizes, width_u, max_lines):
    for sz in sizes:
        if len(wrap(text, font(sz), P(width_u))) <= max_lines:
            return True
    return False


def fit_block(text, sizes_lines, width_u):
    """Try (size, max_lines) options in order; return (size, lines)."""
    for sz, ml in sizes_lines:
        lines = wrap(text, font(sz), P(width_u))
        if len(lines) <= ml:
            return sz, lines
    sz, ml = sizes_lines[-1]
    lines = wrap(text, font(sz), P(width_u))[:ml]
    f = font(sz)
    while lines and text_w(lines[-1] + "…", f) > P(width_u):
        lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else lines[-1][:-1]
    lines[-1] = lines[-1].rstrip(" >,") + "…"
    return sz, lines


def places_text(places):
    """Full 'City, State > City, State' text, falling back to shorter forms."""
    full = " > ".join(dict.fromkeys(short_place(p) for p in places if short_place(p)))
    regions = " > ".join(dict.fromkeys(region_of(p) for p in places if region_of(p)))
    return full, regions


def fit_name(text, max_u, start, minimum):
    sz = start
    while sz > minimum and text_w(text, font(sz)) > P(max_u):
        sz -= 0.25
    return sz


# --------------------------------------------------------------------------
# Photo handling
# --------------------------------------------------------------------------
PHOTO_BOX = (8, 26, 192, 148)        # outer frame, card units
PHOTO_INNER = (9, 27, 191, 147)      # 182 x 120 - same as the Figma template


def make_photo(card, color=False):
    w = round(P(PHOTO_INNER[2] - PHOTO_INNER[0]))
    h = round(P(PHOTO_INNER[3] - PHOTO_INNER[1]))
    src = None
    if card.get("photo") and Path(card["photo"]).exists():
        try:
            src = Image.open(card["photo"])
            src = ImageOps.exif_transpose(src)
        except Exception:
            src = None
    if src is None:
        ph = ASSETS / ("placeholder_woman.png" if card.get("gender") == "female"
                       else "placeholder_man.png")
        return ImageOps.fit(Image.open(ph).convert("RGB"), (w, h), Image.LANCZOS)

    src = src.convert("RGB")
    if not color:
        g = ImageOps.grayscale(src)
        g = ImageOps.autocontrast(g, cutoff=1)
        src = g.convert("RGB")
    aspect = src.width / src.height
    target = w / h
    if aspect >= target * 0.85:
        # wide enough: crop, keeping the top (faces) in view
        return ImageOps.fit(src, (w, h), Image.LANCZOS, centering=(0.5, 0.3))
    # tall/square portrait: show the whole face, fill the sides with a soft
    # blurred copy so the frame is still full like the hand-made cards
    bg = ImageOps.fit(src, (w, h), Image.LANCZOS, centering=(0.5, 0.35))
    bg = bg.filter(ImageFilter.GaussianBlur(P(6)))
    bg = Image.blend(bg, Image.new("RGB", bg.size, (255, 255, 255)), 0.35)
    fg_h = h
    fg_w = round(src.width * fg_h / src.height)
    if fg_w > w:
        fg = ImageOps.fit(src, (w, h), Image.LANCZOS, centering=(0.5, 0.3))
    else:
        fg = src.resize((fg_w, fg_h), Image.LANCZOS)
    bg.paste(fg, ((w - fg.width) // 2, 0))
    return bg


# --------------------------------------------------------------------------
# Card drawing.  The same drawing code feeds two "canvases":
#   PngCanvas - a 300 DPI picture for printing
#   SvgCanvas - real text, lines and images that Figma imports as
#               editable layers (card = 200 x 280 px, like the template)
# --------------------------------------------------------------------------
import base64
from xml.sax.saxutils import escape as _xml_escape


def _hex(rgb):
    return "#%02x%02x%02x" % rgb


class PngCanvas:
    def __init__(self):
        self.img = Image.new("RGB", CARD_PX, "white")
        self.d = ImageDraw.Draw(self.img)

    def text(self, x, y, txt, size, fill=INK, anchor="ls", italic=False, name=None):
        self.d.text((P(x), P(y)), txt, font=font(size, italic), fill=fill, anchor=anchor)

    def line(self, pts, color, width, name=None):
        flat = [P(v) for xy in pts for v in xy]
        self.d.line(flat, fill=color, width=max(2, round(P(width))), joint="curve")

    def rect(self, box, color, width, radius=0, name=None):
        b = [P(v) for v in box]
        w = max(2, round(P(width)))
        if radius:
            self.d.rounded_rectangle(b, radius=P(radius), outline=color, width=w)
        else:
            self.d.rectangle(b, outline=color, width=w)

    def image(self, im, box, name=None):
        self.img.paste(im, (round(P(box[0])), round(P(box[1]))))


class SvgCanvas:
    """Collects SVG elements in card units (1 unit = 1 px in Figma)."""
    ANCHOR = {"l": "start", "m": "middle", "r": "end"}

    def __init__(self):
        self.parts = []

    @staticmethod
    def _id(name):
        return f' id="{_xml_escape(name, {chr(34): "&quot;"})}"' if name else ""

    def text(self, x, y, txt, size, fill=INK, anchor="ls", italic=False, name=None):
        style = ' font-style="italic"' if italic else ""
        self.parts.append(
            f'<text{self._id(name or txt[:40])} x="{x:.2f}" y="{y:.2f}" '
            f'font-family="Roboto" font-size="{size:.2f}"{style} '
            f'text-anchor="{self.ANCHOR[anchor[0]]}" fill="{_hex(fill)}">'
            f'{_xml_escape(txt)}</text>')

    def line(self, pts, color, width, name=None):
        p = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        self.parts.append(f'<polyline{self._id(name)} points="{p}" fill="none" '
                          f'stroke="{_hex(color)}" stroke-width="{width:.2f}"/>')

    def rect(self, box, color, width, radius=0, name=None):
        x0, y0, x1, y1 = box
        r = f' rx="{radius}" ry="{radius}"' if radius else ""
        self.parts.append(f'<rect{self._id(name)} x="{x0}" y="{y0}" width="{x1 - x0}" '
                          f'height="{y1 - y0}"{r} fill="none" stroke="{_hex(color)}" '
                          f'stroke-width="{width:.2f}"/>')

    def image(self, im, box, name=None):
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=90)
        data = base64.b64encode(buf.getvalue()).decode("ascii")
        x0, y0, x1, y1 = box
        self.parts.append(f'<image{self._id(name)} x="{x0}" y="{y0}" width="{x1 - x0}" '
                          f'height="{y1 - y0}" preserveAspectRatio="none" '
                          f'xlink:href="data:image/jpeg;base64,{data}"/>')

    def group(self, name, dx=0, dy=0):
        inner = "\n    ".join(self.parts)
        return (f'<g{self._id(name)} transform="translate({dx} {dy})">\n'
                f'  <rect id="Background" x="0" y="0" width="{CARD_W}" height="{CARD_H}" fill="#ffffff"/>\n'
                f'    {inner}\n</g>')


def tw(txt, size, italic=False):
    """text width in card units"""
    return text_w(txt, font(size, italic)) / S


def draw_front(card, cv, color=False):
    cv.rect((0.5, 0.5, CARD_W - 0.5, CARD_H - 0.5), OUTLINE, 0.8, radius=10,
            name="Card Outline")

    # age (top right)
    age = card.get("age")
    right = 191
    age_left = right
    if age is not None and age != "":
        cv.text(right, 20.5, "yrs", 5.2, fill=LABEL, anchor="rs", name="yrs")
        age_s = str(age)
        x = right - tw("yrs", 5.2) - 0.6
        cv.text(x, 20.5, age_s, 10.5, anchor="rs", name="Age")
        age_left = x - tw(age_s, 10.5)

    # name (top left)
    name = card.get("name") or ""
    room = age_left - 9 - 4
    sz = fit_name(name, room, 10.5, 7.5)
    if tw(name, sz) > room:
        g, s = card.get("given") or "", card.get("surname") or ""
        if g and s:
            name = f"{g.split()[0]} {s}"
        sz = fit_name(name, room, 10.5, 5)
    cv.text(9, 20.5, name, sz, name="Name")

    # photo + frame
    cv.image(make_photo(card, color), PHOTO_INNER, name="Photo")
    cv.rect(PHOTO_BOX, FRAME, 0.7, name="Photo Frame")

    # Information
    cv.text(11, 174, "Information:", 7.4, fill=LABEL, italic=True, name="Information label")
    info = card.get("info") or ""
    if info:
        sz, lines = fit_block(info, [(s, 2) for s in INFO_SIZES], INFO_W)
        for i, ln in enumerate(lines):
            cv.text(11, 188 + i * sz * 1.3, ln, sz, name=f"Information line {i + 1}")

    # Locations
    cv.text(11, 218, "Locations:", 7.4, fill=LABEL, italic=True, name="Locations label")
    full, regions = places_text(card.get("places") or [])
    if card.get("places_text"):
        full = regions = card["places_text"]
    if full:
        opts = [(8.8, 2), (8.0, 2), (7.2, 3)]
        chosen = None
        for txt in (full, regions):
            for sz, ml in opts:
                lines = wrap(txt, font(sz), P(PLACE_W))
                if len(lines) <= ml:
                    chosen = (sz, lines)
                    break
            if chosen:
                break
        if not chosen:
            chosen = fit_block(regions or full, opts, PLACE_W)
        sz, lines = chosen
        top = 232 if len(lines) <= 2 else 230
        for i, ln in enumerate(lines):
            cv.text(11, top + i * sz * 1.3, ln, sz, name=f"Locations line {i + 1}")

    # rule + bottom row
    cv.line([(9, 253), (191, 253)], FRAME, 0.7, name="Divider")
    kids = card.get("children_count")
    if kids is not None and kids != "":
        cv.text(9, 268, f"Number of Children: {kids}", 8.8, name="Number of Children")
    by, dy = card.get("birth_year"), card.get("death_year")
    span = f"{by or '?'} - {dy}" if dy else (f"{by} -" if by else "")
    if span:
        cv.text(191, 268, span, 8.8, anchor="rs", name="Years")


def _name_two_lines(person):
    """(given, surname) for a {'given','surname','name'} dict."""
    if not person:
        return "", ""
    g, s = person.get("given") or "", person.get("surname") or ""
    if not (g or s) and person.get("name"):
        bits = person["name"].split()
        g, s = " ".join(bits[:-1]), bits[-1]
    return g, s


def draw_back(card, cv):
    # parents
    for person, cx, label in ((card.get("father"), 54, "Father"),
                              (card.get("mother"), 144, "Mother")):
        g, s = _name_two_lines(person)
        if g:
            cv.text(cx, 28, g, fit_name(g, 86, 8.6, 6), anchor="ms", name=f"{label} given")
        if s:
            cv.text(cx, 44.5, s, fit_name(s, 86, 10.6, 7), anchor="ms", name=f"{label} surname")

    cv.line([(54, 54), (54, 78), (144, 78), (144, 54)], RULE, 0.75, name="Parents bracket")
    cv.line([(98, 78), (98, 108)], RULE, 0.75, name="Parents stem")

    # the ancestor (big, two lines: given / surname)
    g, s = card.get("given") or "", card.get("surname") or ""
    if not (g or s):
        g, s = _name_two_lines({"name": card.get("name", "")})
    sz = 15.2
    while sz > 9 and max(tw(g, sz), tw(s, sz)) > 134:
        sz -= 0.25
    if g and s:
        cv.text(68, 132, g, sz, anchor="ms", name="Given names")
        cv.text(68, 132 + sz * 1.38, s, sz, anchor="ms", name="Surname")
    else:
        cv.text(68, 142, g or s, sz, anchor="ms", name="Name")

    # spouse (grey, one word per line)
    sp = card.get("spouse")
    if sp:
        words = (sp.get("name") or f"{sp.get('given', '')} {sp.get('surname', '')}").split()
        ssz = 7.6
        while ssz > 5.5 and max(tw(w, ssz) for w in words) > 42:
            ssz -= 0.2
        lh = ssz * 1.6
        top = 140 - (len(words) - 1) * lh / 2 + ssz * 0.35
        for i, w in enumerate(words):
            cv.text(165, top + i * lh, w, ssz, fill=GREY_TEXT, anchor="ms",
                    name=f"Spouse {i + 1}")

    cv.line([(71, 167), (71, 199), (166, 199), (166, 167)], RULE, 0.75, name="Couple bracket")
    ch = card.get("child")
    if ch:
        cv.line([(101, 199), (101, 238)], RULE, 0.75, name="Child stem")
        cname = ch.get("name") if isinstance(ch, dict) else str(ch)
        cv.text(100, 258, cname, fit_name(cname, 180, 8.6, 6), anchor="ms", name="Child")


def render_front(card, color=False):
    cv = PngCanvas()
    draw_front(card, cv, color)
    return cv.img


def render_back(card):
    cv = PngCanvas()
    draw_back(card, cv)
    return cv.img


def svg_doc(groups, w, h):
    body = "\n".join(groups)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">\n'
            f'<rect id="Page background" x="0" y="0" width="{w}" height="{h}" fill="#ffffff"/>\n'
            f'{body}\n</svg>\n')


def svg_card(card, side, color=False, dx=0, dy=0):
    cv = SvgCanvas()
    if side == "front":
        draw_front(card, cv, color)
    else:
        draw_back(card, cv)
    return cv.group(f"{card.get('name', '')} - {side}", dx, dy)


# --------------------------------------------------------------------------
# Page layout
# --------------------------------------------------------------------------
def page_origin(paper):
    pw, ph = PAPER[paper]
    page_px = (round(pw * DPI), round(ph * DPI))
    block = (CARD_PX[0] * 3, CARD_PX[1] * 3)
    ox = (page_px[0] - block[0]) // 2
    oy = (page_px[1] - block[1]) // 2
    return page_px, ox, oy


def build_pages(cards, out_dir, paper="letter", color=False, singles=False, svg=True,
                stamp=""):
    out_dir.mkdir(parents=True, exist_ok=True)
    page_px, ox, oy = page_origin(paper)
    pdf_pages = []
    written = []
    if svg:
        (out_dir / "figma").mkdir(exist_ok=True)
    for pi in range(0, len(cards), 9):
        chunk = cards[pi:pi + 9]
        n = pi // 9 + 1
        front = Image.new("RGB", page_px, "white")
        back = Image.new("RGB", page_px, "white")
        svg_front, svg_back = [], []
        for i, c in enumerate(chunk):
            r, col = divmod(i, 3)
            bcol = 2 - col   # mirror so the back sits behind its front
            f_img = render_front(c, color)
            b_img = render_back(c)
            front.paste(f_img, (ox + col * CARD_PX[0], oy + r * CARD_PX[1]))
            back.paste(b_img, (ox + bcol * CARD_PX[0], oy + r * CARD_PX[1]))
            if svg:
                svg_front.append(svg_card(c, "front", color, col * CARD_W, r * CARD_H))
                svg_back.append(svg_card(c, "back", color, bcol * CARD_W, r * CARD_H))
            if singles:
                sd = out_dir / "single-cards"
                sd.mkdir(exist_ok=True)
                stem = f"{stamp}-{c.get('pid', i)}-{slug(c.get('name', ''))}"
                f_img.save(sd / f"{stem}-front.png", dpi=(DPI, DPI))
                b_img.save(sd / f"{stem}-back.png", dpi=(DPI, DPI))
                if svg:
                    (sd / f"{stem}-front.svg").write_text(
                        svg_doc([svg_card(c, "front", color)], CARD_W, CARD_H), encoding="utf-8")
                    (sd / f"{stem}-back.svg").write_text(
                        svg_doc([svg_card(c, "back")], CARD_W, CARD_H), encoding="utf-8")
        base = f"{stamp}-{page_names(chunk)}-{n}"
        fa, fb = unique(out_dir / f"{base}a.png"), unique(out_dir / f"{base}b.png")
        front.save(fa, dpi=(DPI, DPI))
        back.save(fb, dpi=(DPI, DPI))
        written += [fa, fb]
        if svg:
            for tag, groups in (("a", svg_front), ("b", svg_back)):
                p = unique(out_dir / "figma" / f"{base}{tag}.svg")
                p.write_text(svg_doc(groups, CARD_W * 3, CARD_H * 3), encoding="utf-8")
                written.append(p)
        pdf_pages += [front, back]
    pdf = unique(out_dir / f"{stamp}-{page_names(cards)}-duplex.pdf")
    if pdf_pages:
        pdf_pages[0].save(pdf, save_all=True, append_images=pdf_pages[1:], resolution=DPI)
        written.append(pdf)
    return written


def unique(path):
    """Never overwrite: add -2, -3 ... if the name is already taken."""
    path = Path(path)
    if not path.exists():
        return path
    k = 2
    while True:
        cand = path.with_name(f"{path.stem}-{k}{path.suffix}")
        if not cand.exists():
            return cand
        k += 1


def page_names(cards, limit=60):
    """'john-mary-charles' style name from the first names on a page."""
    firsts = [slug((c.get("given") or c.get("name") or "x").split()[0]) for c in cards]
    out = ""
    for f in firsts:
        nxt = f if not out else f"{out}-{f}"
        if len(nxt) > limit:
            break
        out = nxt
    return out or "cards"


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:40]

# --------------------------------------------------------------------------
# Relationship resolution (which child / which spouse goes on the back)
# --------------------------------------------------------------------------
def resolve_lines(cards, lineage_child=None):
    by_pid = {c["pid"]: c for c in cards}
    # who in this batch is a child of whom?
    child_in_batch = {}
    for c in cards:
        for par in (c.get("father"), c.get("mother")):
            if par and par.get("pid") in by_pid:
                child_in_batch[par["pid"]] = c
    for c in cards:
        if c.get("child"):
            pass
        else:
            want = c.pop("_child_hint", None) or (lineage_child or {}).get(c["pid"])
            chosen = None
            if want:
                chosen = next((k for k in c.get("children", []) if k["pid"] == want), None)
                if not chosen and want in by_pid:
                    b = by_pid[want]
                    chosen = {"pid": want, "name": b["name"]}
            if not chosen and c["pid"] in child_in_batch:
                b = child_in_batch[c["pid"]]
                chosen = {"pid": b["pid"], "name": b["name"]}
            if not chosen and len(c.get("children", [])) == 1:
                chosen = c["children"][0]
            if chosen:
                c["child"] = {"pid": chosen["pid"], "name": chosen["name"]}
        if not c.get("spouse"):
            sp = None
            if c.get("child"):
                other = (c.get("other_parent_of") or {}).get(c["child"]["pid"])
                sp = next((s for s in c.get("spouses", []) if s["pid"] == other), None)
            if not sp and c.get("spouses"):
                sp = c["spouses"][0]
            if sp:
                c["spouse"] = {"pid": sp["pid"], "name": sp["name"]}
        if not c.get("child"):
            print(f"  note: no direct-line child chosen for {c['name']} ({c['pid']}). "
                  f"Add it with  {c['pid']}:CHILD-ID  or use --me YOUR-ID.")


def lineage_from(fs, me_pid, generations=8):
    """Map each ancestor pid -> the pid of their child on the line down to me."""
    data = fs.ancestry(me_pid, generations)
    if not data:
        return {}
    num_to_pid = {}
    for p in data.get("persons", []):
        n = (p.get("display") or {}).get("ascendancyNumber")
        if n and str(n).isdigit():
            num_to_pid[int(n)] = p["id"]
    out = {}
    for n, pid in num_to_pid.items():
        if n >= 2 and (n // 2) in num_to_pid:
            out[pid] = num_to_pid[n // 2]
    return out


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def parse_args(argv=None):
    ap = argparse.ArgumentParser(
        description="Make printable ancestor cards from FamilySearch IDs.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Examples:\n"
               "  python3 gen_cards.py KWCB-HZV LZ5T-8MN --token XXXXX\n"
               "  python3 gen_cards.py KWCB-HZV:KWJ1-2AB          (choose the child shown on the back)\n"
               "  python3 gen_cards.py --me KWZQ-123 KWCB-HZV ...  (child picked from your own line)\n"
               "  python3 gen_cards.py --from-json cards/2026-...-cards.json (redraw after editing)\n")
    ap.add_argument("ids", nargs="*", help="FamilySearch person IDs (optionally ID:CHILD-ID)")
    ap.add_argument("--token", help="FamilySearch access token (or set FS_TOKEN)")
    ap.add_argument("--me", help="Your own FamilySearch ID: used to pick, for each "
                                 "ancestor, the child on your direct line")
    ap.add_argument("--out", default="cards", help="output folder (default: cards)")
    ap.add_argument("--from-json", help="redraw from a saved cards.json (no FamilySearch needed)")
    ap.add_argument("--photo", action="append", default=[], metavar="ID=FILE",
                    help="use your own photo for a person, e.g. --photo KWCB-HZV=grandpa.jpg")
    ap.add_argument("--no-photos", action="store_true", help="always use the drawn placeholder")
    ap.add_argument("--color", action="store_true", help="keep photos in color (default black & white)")
    ap.add_argument("--paper", choices=list(PAPER), default="letter")
    ap.add_argument("--singles", action="store_true", help="also save each card as its own image")
    ap.add_argument("--no-svg", action="store_true", help="skip the Figma-editable SVG files")
    ap.add_argument("--ai", action="store_true",
                    help="let Claude write the Information fact (needs ANTHROPIC_API_KEY)")
    ap.add_argument("--ai-model", default="claude-sonnet-5-5")
    return ap.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    photos = dict(p.split("=", 1) for p in a.photo if "=" in p)
    stamp = _dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")

    if a.from_json:
        cards = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        for c in cards:
            if c["pid"] in photos:
                c["photo"] = photos[c["pid"]]
            if a.no_photos:
                c["photo"] = None
            if c.get("photo") and not Path(c["photo"]).is_absolute():
                c["photo"] = str((Path(a.from_json).parent / c["photo"]).resolve())
    else:
        if not a.ids:
            sys.exit("Give at least one FamilySearch ID, or --from-json <file>-cards.json")
        token = a.token or os.environ.get("FS_TOKEN")
        if not token:
            sys.exit("Need a FamilySearch token: --token XXXX or set FS_TOKEN. See README.md.")
        fs = FamilySearch(token)
        lineage = {}
        if a.me:
            print(f"Reading your ancestry from {a.me.strip().upper()} ...")
            try:
                lineage = lineage_from(fs, a.me.strip().upper())
            except Exception as e:
                print(f"  could not read your ancestry ({e}); continuing without it.")
                print("  (Check that your ID is right - it is under your name on FamilySearch.)")
        cards = []
        print("Reading FamilySearch ...")
        for raw in a.ids:
            pid, _, child = raw.strip().upper().partition(":")
            try:
                c = fetch_card(fs, pid, child or None)
            except Exception as e:
                print(f"    !! problem reading {pid}: {e} - skipped")
                c = None
            if c:
                cards.append(c)
        resolve_lines(cards, lineage)

        photo_dir = out / "photos"
        photo_dir.mkdir(exist_ok=True)
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if a.ai and not api_key:
            print("  --ai needs ANTHROPIC_API_KEY set; using built-in fact rules instead.")
        for c in cards:
            b = c.pop("_photo_bytes", None)
            if c["pid"] in photos:
                c["photo"] = photos[c["pid"]]
            elif b and not a.no_photos:
                try:
                    im = Image.open(io.BytesIO(b))
                    p = photo_dir / f"{c['pid']}.png"
                    im.convert("RGB").save(p)
                    c["photo"] = str(p.relative_to(out))
                except Exception:
                    pass
            c["info"], c["info_source"] = choose_info(c, a.ai, api_key, a.ai_model)
        # save for review / editing
        json_path = unique(out / f"{stamp}-{page_names(cards)}-cards.json")
        json_path.write_text(
            json.dumps(cards, indent=2, ensure_ascii=False), encoding="utf-8")
        for c in cards:
            if c.get("photo") and not Path(c["photo"]).is_absolute():
                c["photo"] = str((out / c["photo"]).resolve())

    for c in cards:
        c.pop("_photo_bytes", None)
    files = build_pages(cards, out, a.paper, a.color, a.singles, svg=not a.no_svg,
                        stamp=stamp)
    if not a.from_json:
        files.append(json_path)

    print("\nCards:")
    for c in cards:
        print(f"  {c['name']}  ({c.get('birth_year')}-{c.get('death_year')})")
        print(f"     info : {c.get('info')}   [{c.get('info_source')}]")
    print("\nWrote:")
    for f in files:
        print("  ", f)
    print("\nPrint the 'a' page, put the sheet back in and print the matching 'b' page on the "
          "back (or print cards-duplex.pdf double-sided, flip on long edge).  Always print at "
          "100% / Actual size.  Edit the -cards.json file and run with --from-json to change any text.")


if __name__ == "__main__":
    main()

"""Hard geographic eligibility. Local only: no provider request, no model call and no budget.

A job is eligible only when the text proves it can be worked from the configured country (and is not
closed to the configured state). An explicit foreign restriction in the title, location or description
overrides provider location metadata, which can be wrong: TheirStack geocoded "Poland Remote" as
"Poland, Maine, United States". The word "Remote" alone proves nothing. Anything unproven is held for
geographic verification, hidden by default and never scored.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, field_validator

VERSION = 2  # Bump when these rules change, so stored jobs are reassessed once.

STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "District of Columbia": "DC", "Florida": "FL", "Georgia": "GA",
    "Hawaii": "HI", "Idaho": "ID", "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO", "Montana": "MT",
    "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH", "New Jersey": "NJ", "New Mexico": "NM",
    "New York": "NY", "North Carolina": "NC", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Oregon": "OR", "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC", "South Dakota": "SD",
    "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT", "Virginia": "VA", "Washington": "WA",
    "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}

# Country → (ISO code for upstream filters, extra spellings). Abbreviations are matched case-sensitively.
COUNTRIES = {
    "United States": ("US", [r"United States of America", r"(?-i:U\.S\.A\.?|U\.S\.|USA|US)(?![A-Za-z])"]),
    "Canada": ("CA", []), "Mexico": ("MX", []), "Brazil": ("BR", []), "Argentina": ("AR", []),
    "Colombia": ("CO", []), "Chile": ("CL", []), "Peru": ("PE", []), "Uruguay": ("UY", []),
    "Costa Rica": ("CR", []), "Guatemala": ("GT", []), "Ecuador": ("EC", []),
    "United Kingdom": ("GB", [r"(?-i:UK|U\.K\.)", "England", "Scotland", "Wales", "Great Britain", "Northern Ireland"]),
    "Ireland": ("IE", []), "Germany": ("DE", []), "France": ("FR", []), "Spain": ("ES", []),
    "Portugal": ("PT", []), "Italy": ("IT", []), "Netherlands": ("NL", []), "Belgium": ("BE", []),
    "Luxembourg": ("LU", []), "Switzerland": ("CH", []), "Austria": ("AT", []), "Poland": ("PL", []),
    "Czech Republic": ("CZ", ["Czechia"]), "Slovakia": ("SK", []), "Hungary": ("HU", []), "Romania": ("RO", []),
    "Bulgaria": ("BG", []), "Serbia": ("RS", []), "Croatia": ("HR", []), "Slovenia": ("SI", []),
    "Greece": ("GR", []), "Ukraine": ("UA", []), "Moldova": ("MD", []), "Belarus": ("BY", []),
    "Estonia": ("EE", []), "Latvia": ("LV", []), "Lithuania": ("LT", []), "Sweden": ("SE", []),
    "Norway": ("NO", []), "Denmark": ("DK", []), "Finland": ("FI", []), "Iceland": ("IS", []),
    "Turkey": ("TR", ["Türkiye"]), "Israel": ("IL", []), "Egypt": ("EG", []), "Morocco": ("MA", []),
    "South Africa": ("ZA", []), "Nigeria": ("NG", []), "Kenya": ("KE", []), "Ghana": ("GH", []),
    "United Arab Emirates": ("AE", [r"(?-i:UAE)", "Dubai"]), "Saudi Arabia": ("SA", []), "Qatar": ("QA", []),
    "India": ("IN", []), "Pakistan": ("PK", []), "Bangladesh": ("BD", []), "Sri Lanka": ("LK", []),
    "Nepal": ("NP", []), "Philippines": ("PH", []), "Vietnam": ("VN", ["Viet Nam"]), "Thailand": ("TH", []),
    "Malaysia": ("MY", []), "Singapore": ("SG", []), "Indonesia": ("ID", []), "China": ("CN", []),
    "Hong Kong": ("HK", []), "Taiwan": ("TW", []), "Japan": ("JP", []), "South Korea": ("KR", ["Korea"]),
    "Australia": ("AU", []), "New Zealand": ("NZ", []),
}

# Multi-country regions with their member countries. A region that contains the home country is home.
REGIONS = {
    "North America": {"United States", "Canada", "Mexico"},
    "the Americas": {"United States", "Canada", "Mexico", "Brazil", "Argentina", "Colombia", "Chile", "Peru"},
    "Europe": set(), "European Union": set(), "EU": set(), "EMEA": set(), "Eastern Europe": set(),
    "Western Europe": set(), "Central Europe": set(), "CEE": set(), "DACH": set(), "Benelux": set(),
    "Nordics": set(), "Scandinavia": set(), "APAC": set(), "Asia Pacific": set(), "Asia": set(),
    "Southeast Asia": set(), "Middle East": set(), "MENA": set(), "Africa": set(), "LATAM": set(),
    "Latin America": set(), "South America": set(), "Central America": set(), "Oceania": set(), "ANZ": set(),
}
UPPERCASE_REGIONS = {"EU", "EMEA", "CEE", "DACH", "APAC", "MENA", "LATAM", "ANZ"}

WORLDWIDE = re.compile(
    r"\b(?:worldwide|world-wide|anywhere in the world|work from anywhere|work anywhere|any country|"
    r"(?:fully\s+)?remote\s*[-–(,]\s*(?:global|worldwide|anywhere)|global(?:ly)?\s+remote|remote\s+globally|"
    r"location[- ]agnostic|from any (?:country|location))\b", re.I)

LIST_JOIN = r"(?:\s*(?:,|/|\||\bor\b|\band\b|&|\+)\s*(?:the\s+)?)"

Status = Literal["eligible", "verify", "excluded"]
OUTSIDE = "Outside eligible work location"
CONFIRM = "Confirm work location"


class Place(BaseModel):
    """The owner's work location. Configurable in discovery settings, never hardcoded in the rules."""
    country: str = "United States"
    region: str = "Texas"

    @field_validator("country")
    @classmethod
    def known_country(cls, value):
        if value not in COUNTRIES:
            raise ValueError("Choose a supported country for job eligibility.")
        return value

    @field_validator("region")
    @classmethod
    def known_region(cls, value, info):
        if value and (info.data.get("country") != "United States" or value not in STATES):
            raise ValueError("Choose a US state for job eligibility, or leave it blank.")
        return value

    @property
    def code(self) -> str:
        return COUNTRIES[self.country][0]

    @property
    def key(self) -> str:
        return f"{VERSION}|{self.country}|{self.region}"


def load(db) -> Place:
    row = db.execute("SELECT value FROM settings WHERE key = 'discovery'").fetchone()
    data = json.loads(row[0]) if row else {}
    try:
        return Place(country=data.get("work_country") or "United States",
                     region=data.get("work_region", "Texas") or "")
    except ValueError:
        return Place()


@dataclass
class Assessment:
    status: Status
    rule: str | None = None
    excerpt: str = ""


class Rules:
    def __init__(self, place: Place):
        self.place = place
        home_names = [re.escape(place.country), *COUNTRIES[place.country][1]]
        if place.country == "United States":
            # States and DC are part of the country. Their names are matched before foreign names, so
            # "New Mexico" is never read as Mexico.
            home_names += [re.escape(name) for name in STATES]
            home_names += [r"(?:San Francisco\s+)?Bay Area", r"Silicon Valley"]
        foreign = [n for name, (_, extra) in COUNTRIES.items() if name != place.country
                   for n in (re.escape(name), *extra)]
        regions_home = [re.escape(r) for r, members in REGIONS.items() if place.country in members]
        regions_away = [rf"(?-i:{re.escape(r)})" if r in UPPERCASE_REGIONS else re.escape(r)
                        for r, members in REGIONS.items() if place.country not in members]
        self.home = rf"(?:{'|'.join(sorted(home_names + regions_home, key=len, reverse=True))})"
        self.away = rf"(?:{'|'.join(sorted(foreign + regions_away, key=len, reverse=True))})"
        self.place_token = re.compile(rf"(?<![\w-])(?:(?P<home>{self.home})|(?P<away>{self.away}))(?![\w])", re.I)
        token = rf"(?:{self.home}|{self.away})"
        places = rf"(?P<places>{token}(?:{LIST_JOIN}{token}){{0,10}})(?![\w])"
        lead = (
            r"(?:(?:must|should|need to|needs to|required to|will need to)\s+(?:be\s+)?(?:currently\s+)?"
            r"(?:based|located|living|residing|reside|live|work)\s+(?:in|within|from|out of)"
            r"|(?:open|available|limited|restricted)\s+(?:only\s+)?to\s+(?:candidates|applicants|residents|people|"
            r"individuals|those|talent)\s+(?:(?:who\s+(?:are|live)\s+)?(?:currently\s+)?(?:based|located|living|"
            r"residing)\s+)?(?:in|within|from)"
            r"|(?:only\s+)?(?:hire|hiring|recruit|recruiting|employ|accepting|considering)\s+(?:\w+\s+){0,2}?(?:in|within|from)"
            r"|(?:role|position|job|opportunity)\s+(?:is|will be)\s+(?:\w+\s+){0,3}?(?:based|located|remote)\s+"
            r"(?:in|within|from|out of)"
            r"|remote\s*(?:[-–—,:(/]\s*(?:only\s+)?(?:in\s+|within\s+)?|\s+(?:in|within|from|across|throughout|anywhere in)\s+)"
            r"|(?:authori[sz]ed|eligible|permitted|legally\s+(?:able|entitled)|right)\s+to\s+work\s+(?:\w+\s+)?in"
            r"|(?:locations?|opportunities|positions|roles|offices)\s+(?:\w+\s+){0,3}?(?:across|throughout)"
            r"|(?:for\s+)?residents\s+of|anywhere\s+(?:in|within)|(?:^|\n)\s*(?:job\s+)?location\s*:)"
        )
        self.restriction = re.compile(rf"(?<![\w]){lead}\s*(?:the\s+)?{places}", re.I)
        # "US-based candidates", "Canada only". Never a bare "Poland-based team" in a description.
        self.suffix = re.compile(rf"{places}\s*-?\s*(?:based\s+(?:candidates|applicants|role|position|employees|"
                                 rf"residents|talent)|only\b|citizen(?:ship)?\b|persons?\b|work authori[sz]ation\b|"
                                 rf"(?:base\s+)?(?:pay|salary|compensation)\s+range\b)", re.I)
        self.labelled = re.compile(rf"{places}\s*[-–]?\s*(?:remote|based)\b", re.I)
        region = place.region
        if region:
            name = rf"(?:{re.escape(region)}|(?-i:{STATES[region]}))"
            state = (r"(?:" + "|".join(sorted(map(re.escape, STATES), key=len, reverse=True))
                     + r"|(?-i:" + "|".join(STATES.values()) + r"))")
            listed = rf"(?:the\s+(?:following\s+)?states?(?:\s+of)?\s*:?\s*)?(?:{state}{LIST_JOIN}){{0,50}}"
            self.region_excluded = [
                re.compile(rf"\b(?:except|excluding|exclusion of|with the exception of|other than|not including|"
                           rf"outside of)\s*:?\s*(?:for\s+)?(?:(?:in|candidates in|candidates from|residents of|"
                           rf"applicants in|applicants from)\s+)?{listed}(?<![\w]){name}(?![\w])", re.I),
                re.compile(rf"\b(?:not|unable to|cannot|can't|can ?not|do not|don't|won't|will not)\s+(?:currently\s+)?"
                           rf"(?:\w+\s+){{0,2}}?(?:hire|employ|consider|accept|support)\s+(?:\w+\s+){{0,3}}?"
                           rf"(?:in|from|of)\s+{listed}(?<![\w]){name}(?![\w])", re.I),
                re.compile(rf"\b(?:residents|candidates|applicants)\s+(?:of|in|from|located in|based in)\s+{listed}"
                           rf"(?<![\w]){name}(?![\w])[^.\n]{{0,80}}\b(?:are|is)\s+(?:not eligible|ineligible|excluded|"
                           rf"not (?:able|permitted) to)", re.I),
                re.compile(rf"(?<![\w]){name}(?![\w])\s*(?:\)\s*)?(?:is|are)?\s*(?:currently\s+)?(?:ineligible|excluded|"
                           rf"not eligible|not available|not permitted)\b", re.I),
            ]
            self.state_list = re.compile(r"\b(?:(?:in|from)\s+the\s+following\s+(?:US\s+|U\.S\.\s+)?states|"
                                         r"eligible\s+(?:US\s+|U\.S\.\s+)?states\s+(?:are|include)|"
                                         r"(?:hire|employ)\s+(?:only\s+)?in\s+these\s+states)\s*(?:only)?\s*[:\-–]?\s*"
                                         r"(?P<list>(?:(?!\n\s*\n)[\s\S]){3,600})", re.I)
            self.state_names = re.compile(rf"(?<![\w]){state}(?![\w])", re.I)
            self.region_name = re.compile(rf"(?<![\w]){name}(?![\w])", re.I)

    def kinds(self, text: str) -> set[str]:
        return {"home" if match["home"] else "away" for match in self.place_token.finditer(text)}

    def state_abbreviation(self, entry: str) -> bool:
        return self.place.country == "United States" and bool(
            re.search(r",\s*(?-i:(" + "|".join(STATES.values()) + r"))(?![\w])", entry))

    def entry(self, entry: str) -> str:
        """Classify one structured location entry."""
        found = self.kinds(entry)
        if "home" in found or self.state_abbreviation(entry):
            return "home"
        if "away" in found:
            return "away"
        if WORLDWIDE.search(entry) or re.search(r"\b(?:global|anywhere)\b", entry, re.I):
            return "worldwide"
        return "unknown"


@lru_cache(maxsize=8)
def compiled(country: str, region: str) -> Rules:
    return Rules(Place(country=country, region=region))


def excerpt(text: str, match: re.Match) -> str:
    start = max(text.rfind("\n", 0, match.start()) + 1, match.start() - 80)
    end = text.find("\n", match.end())
    end = min(len(text) if end < 0 else end, match.end() + 80)
    return " ".join(text[start:end].split())[:240]


def assess(title: str, location: str, description: str, texas: str = "unknown",
           place: Place | None = None) -> Assessment:
    place = place or Place()
    rules = compiled(place.country, place.region)
    home_signals: list[str] = []
    away_signals: list[str] = []

    def classify(text: str, match: re.Match):
        kinds = rules.kinds(match["places"])
        (home_signals if "home" in kinds else away_signals).append(excerpt(text, match))

    # 1. Title: any named place is a location label ("SDET - Poland Remote", "Engineer (US)").
    title_kinds = rules.kinds(title)
    if "home" in title_kinds:
        home_signals.append(f"Title: {title}")
    elif "away" in title_kinds:
        away_signals.append(f"Title: {title}")

    # 2. Description: only explicit restriction or allowance wording counts. Markdown emphasis is ignored.
    description = re.sub(r"\\?[*_]{1,3}", "", description)
    for pattern in (rules.restriction, rules.suffix):
        for match in pattern.finditer(description):
            classify(description, match)

    # 3. Structured location metadata: the weakest evidence. Used only when the text is silent.
    entries = [part.strip() for part in re.split(r"[;|]", location) if part.strip()]
    metadata = {rules.entry(part) for part in entries}
    for match in rules.labelled.finditer(location):
        classify(location, match)

    if place.region:
        region_ok = texas == "allowed"
        if texas == "excluded":
            return Assessment("excluded", None, f"{place.region} eligibility: excluded")
        for pattern in rules.region_excluded:
            if match := pattern.search(description):
                return Assessment("excluded", f"{place.region} residents excluded", excerpt(description, match))
        for match in rules.state_list.finditer(description):
            listed = rules.state_names.findall(match["list"])
            if len(listed) >= 2 and not rules.region_name.search(match["list"]):
                return Assessment("excluded", f"{place.region} residents excluded",
                                  f"{place.region} is not among the eligible states: " + excerpt(description, match))
    else:
        region_ok = False

    if away_signals and not home_signals:
        return Assessment("excluded", OUTSIDE, away_signals[0])
    if home_signals or region_ok:
        return Assessment("eligible")
    if "away" in metadata and "home" not in metadata:
        return Assessment("excluded", OUTSIDE, f"Location: {location}")
    if "home" in metadata:
        # A bare listing (an email alert whose posting could not be read) has only a location label. It cannot
        # show a foreign restriction or a state exclusion, so it is confirmed only when it is in the state itself.
        in_region = place.region and any(rules.region_name.search(part) for part in entries)
        if description.strip() or in_region:
            return Assessment("eligible")
        return Assessment("verify", CONFIRM, f"Only the listing's location label is known ({location}). The public "
                          f"posting could not be read to confirm the job is open to {place.region or place.country} "
                          "residents.")
    if "worldwide" in metadata or WORLDWIDE.search(f"{title}\n{description}"):
        return Assessment("verify", CONFIRM,
                          f"Worldwide remote. The posting does not confirm employment from the {place.country}.")
    return Assessment("verify", CONFIRM,
                      f"The posting does not state that the job can be worked from the {place.country}.")

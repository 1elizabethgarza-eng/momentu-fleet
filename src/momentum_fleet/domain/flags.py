"""Country flag for an intro card from free text like "Toronto, Canada, 29" (pure, no network).

Accepts English and Spanish country names, common short forms (USA, UK, UAE…), US states and Canadian provinces,
and small typos. Returns None when it can't tell, so the card falls back to a friendly emoji.
"""

from __future__ import annotations

import difflib
import re
import unicodedata

# ISO 3166 alpha-2 code -> names people type (lowercase, no accents)
COUNTRIES: dict[str, tuple[str, ...]] = {
    "US": ("united states", "united states of america", "usa", "us", "u.s.", "u.s.a.", "america", "estados unidos",
           "eeuu", "ee.uu.", "ee uu"),
    "MX": ("mexico", "mejico"), "CA": ("canada",), "GB": ("united kingdom", "uk", "u.k.", "great britain", "britain",
           "england", "scotland", "wales", "northern ireland", "reino unido", "inglaterra"),
    "IE": ("ireland", "irlanda"), "ES": ("spain", "espana"), "PT": ("portugal",), "FR": ("france", "francia"),
    "DE": ("germany", "alemania", "deutschland"), "IT": ("italy", "italia"), "NL": ("netherlands", "holland",
           "paises bajos", "holanda"), "BE": ("belgium", "belgica"), "CH": ("switzerland", "suiza"),
    "AT": ("austria",), "SE": ("sweden", "suecia"), "NO": ("norway", "noruega"), "DK": ("denmark", "dinamarca"),
    "FI": ("finland", "finlandia"), "PL": ("poland", "polonia"), "GR": ("greece", "grecia"),
    "UA": ("ukraine", "ucrania"), "RU": ("russia", "rusia"), "TR": ("turkey", "turkiye", "turquia"),
    "RO": ("romania", "rumania"), "CZ": ("czechia", "czech republic", "republica checa"), "HU": ("hungary", "hungria"),
    "GT": ("guatemala",), "HN": ("honduras",), "SV": ("el salvador", "salvador"), "NI": ("nicaragua",),
    "CR": ("costa rica",), "PA": ("panama",), "BZ": ("belize", "belice"), "CU": ("cuba",),
    "DO": ("dominican republic", "republica dominicana", "rd"), "PR": ("puerto rico", "pr"), "HT": ("haiti",),
    "JM": ("jamaica",), "TT": ("trinidad and tobago", "trinidad"), "BS": ("bahamas",), "BB": ("barbados",),
    "CO": ("colombia",), "VE": ("venezuela",), "EC": ("ecuador",), "PE": ("peru",), "BO": ("bolivia",),
    "CL": ("chile",), "AR": ("argentina",), "UY": ("uruguay",), "PY": ("paraguay",), "BR": ("brazil", "brasil"),
    "PH": ("philippines", "filipinas"), "IN": ("india",), "PK": ("pakistan",), "BD": ("bangladesh",),
    "CN": ("china",), "JP": ("japan", "japon"), "KR": ("south korea", "korea", "corea", "corea del sur"),
    "VN": ("vietnam", "viet nam"), "TH": ("thailand", "tailandia"), "ID": ("indonesia",), "MY": ("malaysia", "malasia"),
    "SG": ("singapore", "singapur"), "AU": ("australia",), "NZ": ("new zealand", "nueva zelanda"),
    "AE": ("united arab emirates", "uae", "emirates", "emiratos arabes unidos", "dubai"), "SA": ("saudi arabia",
           "arabia saudita"), "IL": ("israel",), "EG": ("egypt", "egipto"), "MA": ("morocco", "marruecos"),
    "NG": ("nigeria",), "GH": ("ghana",), "KE": ("kenya",), "ZA": ("south africa", "sudafrica"),
    "ET": ("ethiopia", "etiopia"),
}

US_STATES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV", "new hampshire": "NH", "new jersey": "NJ",
    "new mexico": "NM", "new york": "NY", "north carolina": "NC", "north dakota": "ND", "ohio": "OH",
    "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT", "vermont": "VT", "virginia": "VA",
    "washington": "WA", "west virginia": "WV", "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
CA_PROVINCES = ("ontario", "quebec", "british columbia", "alberta", "manitoba", "saskatchewan", "nova scotia",
                "new brunswick", "newfoundland", "prince edward island")

_ALIASES: dict[str, str] = {name: code for code, names in COUNTRIES.items() for name in names}
_ALIASES.update({state: "US" for state in US_STATES})
_ALIASES.update({prov: "CA" for prov in CA_PROVINCES})
_STATE_CODES = set(US_STATES.values())
_FUZZY = sorted(n for n in _ALIASES if len(n) >= 5)   # short forms must match exactly


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in text if not unicodedata.combining(ch)).lower().strip(" .")


def flag(code: str) -> str:
    return "".join(chr(0x1F1E6 + ord(ch) - ord("A")) for ch in code.upper())


def country_code(text: str) -> str | None:
    """Best guess at the country in free text, checking the last part first ("Austin, TX, 34" -> US)."""
    parts = [p.strip() for p in re.split(r"[,;/|\n]| - ", text or "") if p.strip()]
    for raw in reversed(parts):
        words = [w for w in raw.split() if not any(ch.isdigit() for ch in w)]
        if not words:
            continue                                   # an age, a year…
        if len(words) == 1 and words[0] in _STATE_CODES:
            return "US"                                # "TX", "CA" written in capitals = a US state
        name = _plain(" ".join(words))
        if name in _ALIASES:
            return _ALIASES[name]
        for n in (3, 2, 1):                            # "Houston Texas", "Lima Peru": the last words
            tail = _plain(" ".join(words[-n:]))
            if len(words) > n and len(tail) >= 4 and tail in _ALIASES:
                return _ALIASES[tail]
        close = difflib.get_close_matches(name, _FUZZY, n=1, cutoff=0.85)
        if close:
            return _ALIASES[close[0]]
    return None

import asyncio
import html as html_lib
import json
import math
import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx
from dotenv import load_dotenv

load_dotenv()

LANGSEARCH_API_KEY = os.getenv("LANGSEARCH_API_KEY")
LANGSEARCH_URL = "https://api.langsearch.com/v1/web-search"

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]

BLOCKED_DOMAINS = {
    "facebook.com", "instagram.com", "linkedin.com",
    "tiktok.com", "youtube.com", "twitter.com",
    "x.com", "wikipedia.org", "google.com",
    "yelp.com", "tripadvisor.com",
}

DIRECTORY_DOMAINS = {
    "yelp.com", "tripadvisor.com", "yellowpages.com",
    "foursquare.com", "mapquest.com", "facebook.com",
    "instagram.com", "linkedin.com", "justdial.com",
    "businesslist.pk", "lookup.pk", "pakbiz.com",
    "yellowpages.pk", "hotfrog.com", "cylex.com",
    "trustpilot.com", "glassdoor.com", "clutch.co",
    "goodfirms.co", "sortlist.com", "bark.com",
    "angi.com", "bbb.org", "manta.com",
}

IGNORED_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net",
    "sentry.io", "wixpress.com", "wix.com",
    "wordpress.com", "schema.org", "w3.org",
    "googleapis.com", "googleusercontent.com",
    "domain.com", "email.com", "yoursite.com",
    "yourdomain.com", "company.com", "test.com",
    "latlng.com", "cloudflare.com",
}

IGNORED_EMAIL_EXTENSIONS = (
    ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".webp", ".ico", ".css", ".js", ".woff",
    ".woff2", ".ttf", ".eot", ".mp4", ".pdf",
)

GENERIC_NICHE_WORDS = {
    "house", "shop", "store", "center", "centre",
    "club", "service", "services", "office", "company",
    "business", "agency", "studio", "hub", "point",
    "mart", "plaza", "corner", "world", "zone",
    "express", "plus", "group", "solutions", "limited",
    "ltd", "inc", "corp", "llc",
}

NICHE_SYNONYMS = {
    "software": {"software", "it", "tech", "technology", "developer", "digital", "web", "app", "computer"},
    "restaurant": {"restaurant", "food", "dining", "eatery", "bistro", "grill", "kitchen", "fast_food"},
    "cafe": {"cafe", "coffee", "tea", "bakery", "bistro"},
    "pharmacy": {"pharmacy", "chemist", "drugstore", "medical", "apotheke"},
    "clinic": {"clinic", "medical", "healthcare", "doctor", "doctors", "hospital", "polyclinic"},
    "dentist": {"dentist", "dental", "orthodontist"},
    "hospital": {"hospital", "medical", "healthcare", "clinic"},
    "salon": {"salon", "hairdresser", "beauty", "barber", "spa", "parlour", "parlor"},
    "gym": {"gym", "fitness", "fitness_centre", "sports_centre", "workout", "crossfit"},
    "hotel": {"hotel", "motel", "inn", "guest_house", "hostel", "resort", "lodging"},
    "bakery": {"bakery", "pastry", "confectionery", "cake", "bread"},
    "school": {"school", "academy", "college", "university", "institute", "education"},
    "real": {"real_estate", "estate_agent", "property", "realtor", "builders"},
    "estate": {"real_estate", "estate_agent", "property", "realtor"},
    "car": {"car", "auto", "automotive", "car_repair", "car_wash", "car_dealer", "mechanic", "garage"},
    "auto": {"car", "auto", "automotive", "car_repair", "mechanic", "garage"},
    "shoe": {"shoes", "shoe", "footwear", "sneakers"},
    "shoes": {"shoes", "shoe", "footwear", "sneakers"},
    "clothing": {"clothes", "clothing", "apparel", "fashion", "boutique", "garments", "tailor"},
    "clothes": {"clothes", "clothing", "apparel", "fashion", "boutique", "garments"},
    "jewellery": {"jewelry", "jewellery", "goldsmith", "jeweler"},
    "jewelry": {"jewelry", "jewellery", "goldsmith", "jeweler"},
    "supermarket": {"supermarket", "grocery", "convenience", "department_store", "mart"},
    "grocery": {"supermarket", "grocery", "convenience", "greengrocer"},
    "law": {"lawyer", "law", "attorney", "legal", "advocate", "notary"},
    "lawyer": {"lawyer", "law", "attorney", "legal", "advocate"},
    "accounting": {"accountant", "accounting", "tax", "audit", "bookkeeping"},
    "travel": {"travel_agency", "travel", "tours", "tourism"},
    "plumber": {"plumber", "plumbing"},
    "electrician": {"electrician", "electrical"},
}

# Broad selectors: these cover many kinds of businesses.
# Niche relevance is assessed after retrieving the map data.
BUSINESS_SELECTORS = [
    'nwr["name"]["shop"]',
    'nwr["name"]["office"]',
    'nwr["name"]["craft"]',
    'nwr["name"]["amenity"]',
    'nwr["name"]["healthcare"]',
    'nwr["name"]["tourism"]',
    'nwr["name"]["leisure"]',
    'nwr["name"]["sport"]',
    'nwr["name"]["club"]',
    'nwr["name"]["industrial"]',
    'nwr["name"]["building"]',
    'nwr["name"]["company"]',
    'nwr["name"]["brand"]',
]

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def normalize_text(value):
    """Normalize text while preserving Unicode, including Urdu."""
    value = str(value or "").lower().replace("_", " ")
    value = re.sub(r"[^\w\s]", " ", value, flags=re.UNICODE)
    return " ".join(value.split())


def tokens(value):
    ignored = {
        "the", "and", "for", "in", "of", "near",
        "with", "a", "an", "company", "business",
    }
    return {
        word for word in normalize_text(value).split()
        if word not in ignored and len(word) > 1
    }


def domain_of(url):
    try:
        host = urlparse(url).netloc.lower().split(":")[0]
        return host.removeprefix("www.")
    except Exception:
        return ""


def is_blocked_domain(url):
    domain = domain_of(url)
    return any(
        domain == blocked or domain.endswith("." + blocked)
        for blocked in BLOCKED_DOMAINS
    )


def is_directory_domain(url):
    domain = domain_of(url)
    return any(
        domain == blocked or domain.endswith("." + blocked)
        for blocked in DIRECTORY_DOMAINS
    )


def haversine_meters(lat1, lon1, lat2, lon2):
    """Calculate great-circle distance in meters between two WGS84 points."""
    radius_earth = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * radius_earth * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def niche_matches_business(business, niche):
    """Check whether OSM business tags or name accurately relate to the niche."""
    niche_norm = normalize_text(niche)
    niche_words = tokens(niche)
    if not niche_words:
        return True

    searchable = " ".join([
        business.get("business_name", ""),
        business.get("name", ""),
        business.get("category", ""),
        business.get("shop", ""),
        business.get("office", ""),
        business.get("amenity", ""),
        business.get("craft", ""),
        business.get("healthcare", ""),
        business.get("tourism", ""),
        business.get("leisure", ""),
        business.get("sport", ""),
        business.get("club", ""),
        business.get("industrial", ""),
        business.get("description", ""),
    ])

    searchable_norm = normalize_text(searchable)
    if niche_norm and niche_norm in searchable_norm:
        return True

    business_words = tokens(searchable)

    # Expand niche words with synonyms only for specific (non-generic) terms.
    specific_words = niche_words - GENERIC_NICHE_WORDS
    target_words = specific_words if specific_words else niche_words

    expanded_targets = set(target_words)
    for word in target_words:
        if word in NICHE_SYNONYMS:
            for syn in NICHE_SYNONYMS[word]:
                expanded_targets.update(tokens(syn))

    return bool(expanded_targets.intersection(business_words))


def extract_langsearch_results(payload):
    """Handle common LangSearch response structures."""
    if not isinstance(payload, dict):
        return []

    data = payload.get("data", payload)

    if isinstance(data, list):
        return data

    if not isinstance(data, dict):
        return []

    for key in ("webPages", "web_pages", "results", "items"):
        section = data.get(key)

        if isinstance(section, list):
            return section

        if isinstance(section, dict):
            for nested_key in ("value", "results", "items"):
                nested = section.get(nested_key)
                if isinstance(nested, list):
                    return nested

    return []


def _score_nominatim_candidate(item, query):
    """Prefer populated places / administrative areas over random POIs or streets."""
    score = 0.0
    category = (item.get("class") or item.get("category") or "").lower()
    item_type = (item.get("type") or "").lower()
    importance = float(item.get("importance") or 0.0)
    score += importance * 10.0

    if category in ("boundary", "place"):
        score += 20.0
    if item_type in (
        "city", "town", "village", "suburb", "neighbourhood",
        "quarter", "borough", "municipality", "county", "state",
        "administrative", "district",
    ):
        score += 15.0
    if category in ("shop", "amenity", "highway"):
        score -= 10.0

    query_tokens = tokens(query)
    display_tokens = tokens(item.get("display_name", ""))
    if query_tokens:
        overlap = len(query_tokens.intersection(display_tokens)) / len(query_tokens)
        score += overlap * 10.0

    return score


async def find_location_info(location):
    """Resolve location to coordinates, bounding box, adaptive radius, and tokens."""
    params = {
        "q": location,
        "format": "json",
        "addressdetails": 1,
        "limit": 5,
    }

    headers = {"User-Agent": "LeadPilot/1.0"}

    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            NOMINATIM_URL,
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        results = response.json()

    if not results:
        raise ValueError(f"Could not find the location: {location}")

    best = max(results, key=lambda item: _score_nominatim_candidate(item, location))
    latitude = float(best["lat"])
    longitude = float(best["lon"])
    display_name = best.get("display_name") or location
    address = best.get("address") or {}

    raw_bbox = best.get("boundingbox")
    bbox = None
    adaptive_radius = 8000

    if isinstance(raw_bbox, list) and len(raw_bbox) == 4:
        try:
            south, north, west, east = [float(v) for v in raw_bbox]
            bbox = (south, north, west, east)
            half_diag = haversine_meters(south, west, north, east) / 2.0
            # Clamp radius so neighborhoods stay tight and cities cover their metro area.
            adaptive_radius = int(max(2500, min(15000, half_diag * 1.1)))
        except (TypeError, ValueError):
            bbox = None

    query_location_tokens = tokens(location)
    area_fields = [
        address.get("suburb", ""),
        address.get("neighbourhood", ""),
        address.get("quarter", ""),
        address.get("city_district", ""),
        address.get("city", ""),
        address.get("town", ""),
        address.get("village", ""),
        address.get("municipality", ""),
        address.get("county", ""),
        address.get("state_district", ""),
    ]
    city_tokens = set()
    for field in area_fields:
        city_tokens.update(tokens(field))

    country_tokens = tokens(address.get("country", ""))
    country_code = (address.get("country_code") or "").lower()
    state_tokens = tokens(address.get("state", ""))

    all_tokens = query_location_tokens | city_tokens | state_tokens | country_tokens

    return {
        "latitude": latitude,
        "longitude": longitude,
        "display_name": display_name,
        "boundingbox": bbox,
        "radius_meters": adaptive_radius,
        "address": address,
        "country_code": country_code,
        "query_tokens": query_location_tokens,
        "city_tokens": city_tokens,
        "country_tokens": country_tokens,
        "all_tokens": all_tokens,
    }


async def find_location_coordinates(location):
    """Backward-compatible wrapper returning (latitude, longitude)."""
    info = await find_location_info(location)
    return info["latitude"], info["longitude"]


def location_matches_osm_business(business, location_info, max_radius):
    """Verify an OSM business actually belongs to the searched location."""
    lat = business.get("latitude")
    lon = business.get("longitude")
    if lat is not None and lon is not None:
        dist = haversine_meters(
            location_info["latitude"],
            location_info["longitude"],
            float(lat),
            float(lon),
        )
        business["distance_meters"] = round(dist)
        if dist > max_radius * 1.1:
            return False

    tags = business.get("osm_tags") or {}

    # Reject explicit country mismatch (e.g., cross-border results).
    osm_country = normalize_text(tags.get("addr:country", ""))
    target_cc = location_info.get("country_code", "")
    target_country_tokens = location_info.get("country_tokens", set())
    if osm_country and target_cc and target_country_tokens:
        if len(osm_country) == 2:
            if osm_country != target_cc:
                return False
        elif not tokens(osm_country).intersection(target_country_tokens):
            return False

    # Reject explicit city mismatch when the business is far from the center.
    osm_city = tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village") or ""
    if osm_city:
        osm_city_tokens = tokens(osm_city)
        all_loc_tokens = location_info.get("all_tokens", set())
        if osm_city_tokens and all_loc_tokens and not osm_city_tokens.intersection(all_loc_tokens):
            dist = business.get("distance_meters", 0)
            if dist > max_radius * 0.45:
                return False

    return True


def location_matches_web_result(title, url, snippet, location_info):
    """Verify a web search result is relevant to the target location."""
    combined = f"{title} {snippet} {url}"
    combined_tokens = tokens(combined)
    combined_norm = normalize_text(combined)

    # Prefer matching the user's explicit location tokens (e.g. 'gulberg', 'lahore').
    query_tokens = location_info.get("query_tokens") or set()
    city_tokens = location_info.get("city_tokens") or set()
    country_tokens = location_info.get("country_tokens") or set()

    # Specific tokens exclude broad country names so a random national page
    # doesn't match a neighborhood search unless the city/area is mentioned.
    specific_tokens = (query_tokens | city_tokens) - country_tokens
    if not specific_tokens:
        specific_tokens = query_tokens or city_tokens

    if not specific_tokens:
        return True

    if specific_tokens.intersection(combined_tokens):
        return True

    # Also check substring match for multi-word or hyphenated area names.
    for token in specific_tokens:
        if len(token) >= 4 and token in combined_norm:
            return True

    return False


def build_overpass_query(latitude, longitude, radius):
    selectors = "\n".join(
        f'{selector}(around:{radius},{latitude},{longitude});'
        for selector in BUSINESS_SELECTORS
    )

    return f"""
    [out:json][timeout:90];
    (
        {selectors}
    );
    out center tags;
    """


async def fetch_overpass_data(query):
    headers = {
        "User-Agent": "LeadPilot/1.0",
        "Content-Type": "application/x-www-form-urlencoded",
    }

    async with httpx.AsyncClient(timeout=110) as client:
        for endpoint in OVERPASS_URLS:
            try:
                response = await client.post(
                    endpoint,
                    data={"data": query},
                    headers=headers,
                )

                if response.status_code in (429, 502, 503, 504):
                    await asyncio.sleep(2)
                    continue

                response.raise_for_status()
                return response.json().get("elements", [])

            except (httpx.HTTPError, ValueError):
                continue

    return []


# ---------------------------------------------------------------------------
# Contact Extraction Helpers (Zero extra dependencies)
# ---------------------------------------------------------------------------

PHONE_PATTERN = re.compile(
    r"(?:(?:\+|00)\d{1,3}[\s.-]?)?"
    r"(?:\(?\d{2,5}\)?[\s.-]?)?"
    r"\d{3,4}[\s.-]?\d{3,4}(?:[\s.-]?\d{1,4})?"
)

EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,12}\b"
)

WHATSAPP_URL_PATTERN = re.compile(
    r"https?://(?:wa\.me|api\.whatsapp\.com|whatsapp\.com)/[^\s\"'<>)]+",
    re.IGNORECASE,
)

SOCIAL_PATTERNS = {
    "facebook": re.compile(
        r"https?://(?:www\.|m\.)?facebook\.com/(?!sharer|share|tr|plugins|dialog)[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
    "instagram": re.compile(
        r"https?://(?:www\.)?instagram\.com/(?!p/|reel/|explore/|accounts/)[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
    "linkedin": re.compile(
        r"https?://(?:www\.)?linkedin\.com/(?:company|in)/[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
    "twitter": re.compile(
        r"https?://(?:www\.)?(?:twitter|x)\.com/(?!intent/|share|home|search)[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
    "youtube": re.compile(
        r"https?://(?:www\.)?youtube\.com/(?:@|channel/|c/|user/)[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
    "tiktok": re.compile(
        r"https?://(?:www\.)?tiktok\.com/@[^\s\"'<>)]+",
        re.IGNORECASE,
    ),
}


def _clean_phone_candidate(raw):
    raw = str(raw or "").strip()
    raw = re.sub(r"^tel:", "", raw, flags=re.IGNORECASE).strip()
    # Reject CSS/measurement/date-like patterns.
    if re.search(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$", raw):
        return ""
    if re.search(r"^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}$", raw):
        return ""
    if re.search(r"\d+\.\d+\.\d+", raw):
        return ""

    digits = re.sub(r"\D", "", raw)
    if len(digits) < 7 or len(digits) > 15:
        return ""
    if len(set(digits)) <= 2:
        return ""
    # Reject strings that are just a bare 7-8 digit integer without separators or +.
    if raw.isdigit() and len(raw) < 9:
        return ""

    cleaned = re.sub(r"\s+", " ", raw).strip(" .,-;:/|")
    return cleaned


def extract_phones_from_text(text):
    if not text:
        return []

    found = []
    seen_digits = set()

    for match in PHONE_PATTERN.finditer(text):
        start, end = match.span()
        before = text[max(0, start - 6):start].lower()
        after = text[end:min(len(text), end + 6)].lower()

        if any(unit in after for unit in ("px", "em", "rem", "%", "kg", "km")):
            continue
        if any(curr in before for curr in ("$", "pkr", "rs", "usd", "eur", "£")):
            continue

        candidate = _clean_phone_candidate(match.group(0))
        if not candidate:
            continue

        digits = re.sub(r"\D", "", candidate)
        # Normalize local vs international key by last 9 digits when long enough.
        dedup_key = digits[-9:] if len(digits) >= 9 else digits
        if dedup_key not in seen_digits:
            seen_digits.add(dedup_key)
            found.append(candidate)

    return found


def extract_emails_from_text(text):
    if not text:
        return []

    found = []
    seen = set()

    for match in EMAIL_PATTERN.finditer(text):
        email = match.group(0).strip().rstrip(".,;:")
        lower = email.lower()

        if lower.endswith(IGNORED_EMAIL_EXTENSIONS):
            continue

        domain = lower.split("@", 1)[-1]
        if domain in IGNORED_EMAIL_DOMAINS:
            continue

        if lower not in seen:
            seen.add(lower)
            found.append(email)

    return found


def extract_socials_from_text(text):
    if not text:
        return {}

    socials = {}
    wa_match = WHATSAPP_URL_PATTERN.search(text)
    if wa_match:
        socials["whatsapp"] = wa_match.group(0).rstrip(".,;:")

    for platform, pattern in SOCIAL_PATTERNS.items():
        match = pattern.search(text)
        if match:
            url = match.group(0).rstrip(".,;:")
            socials[platform] = url

    return socials


def split_multi_values(raw_value):
    """Split OSM semicolon-delimited tag values into a clean list."""
    if not raw_value:
        return []
    return [part.strip() for part in str(raw_value).split(";") if part.strip()]


class _ContactHTMLParser(HTMLParser):
    """Lightweight stdlib HTML parser to extract links, JSON-LD, and visible text."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.json_ld_blocks = []
        self.address_parts = []
        self.text_parts = []
        self._skip_depth = 0
        self._in_json_ld = False
        self._json_ld_buf = []
        self._in_address = False

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
            if tag == "script" and "ld+json" in attr_map.get("type", "").lower():
                self._in_json_ld = True
                self._json_ld_buf = []
            return

        if tag == "address":
            self._in_address = True

        if tag == "a" and "href" in attr_map:
            self.links.append(attr_map["href"].strip())

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("script", "style", "noscript", "svg"):
            if self._in_json_ld:
                self.json_ld_blocks.append("".join(self._json_ld_buf))
                self._in_json_ld = False
                self._json_ld_buf = []
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return

        if tag == "address":
            self._in_address = False

    def handle_data(self, data):
        if self._in_json_ld:
            self._json_ld_buf.append(data)
            return

        if self._skip_depth > 0:
            return

        cleaned = " ".join(data.split())
        if cleaned:
            self.text_parts.append(cleaned)
            if self._in_address:
                self.address_parts.append(cleaned)


def _extract_from_json_ld(blocks):
    phones = []
    emails = []
    socials = {}
    address = ""
    opening_hours = ""

    def walk(node):
        nonlocal address, opening_hours
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return

        tel = node.get("telephone")
        if tel:
            for item in (tel if isinstance(tel, list) else [tel]):
                cleaned = _clean_phone_candidate(item)
                if cleaned:
                    phones.append(cleaned)

        em = node.get("email")
        if em:
            for item in (em if isinstance(em, list) else [em]):
                emails.extend(extract_emails_from_text(str(item)))

        hours = node.get("openingHours") or node.get("openingHoursSpecification")
        if hours and not opening_hours:
            if isinstance(hours, str):
                opening_hours = hours
            elif isinstance(hours, list) and all(isinstance(h, str) for h in hours):
                opening_hours = "; ".join(hours[:5])

        addr = node.get("address")
        if isinstance(addr, str) and not address:
            address = addr.strip()
        elif isinstance(addr, dict) and not address:
            parts = [
                addr.get("streetAddress", ""),
                addr.get("addressLocality", ""),
                addr.get("addressRegion", ""),
                addr.get("postalCode", ""),
                addr.get("addressCountry", ""),
            ]
            joined = ", ".join(str(p).strip() for p in parts if p)
            if joined:
                address = joined

        same_as = node.get("sameAs")
        if same_as:
            items = same_as if isinstance(same_as, list) else [same_as]
            for link in items:
                socials.update(extract_socials_from_text(str(link)))

        for val in node.values():
            if isinstance(val, (dict, list)):
                walk(val)

    for raw in blocks:
        try:
            parsed = json.loads(raw)
            walk(parsed)
        except Exception:
            continue

    return {
        "phones": phones,
        "emails": emails,
        "socials": socials,
        "address": address,
        "opening_hours": opening_hours,
    }


def extract_contacts_from_html(html_text, base_url):
    """Extract phones, emails, socials, address, opening hours, and contact-page URLs."""
    parser = _ContactHTMLParser()
    try:
        parser.feed(html_text)
    except Exception:
        pass

    phones = []
    emails = []
    socials = {}
    contact_pages = []
    base_domain = domain_of(base_url)

    for href in parser.links:
        lower = href.lower()
        if lower.startswith("tel:"):
            cleaned = _clean_phone_candidate(href)
            if cleaned:
                phones.append(cleaned)
        elif lower.startswith("mailto:"):
            addr = href[7:].split("?")[0].strip()
            emails.extend(extract_emails_from_text(addr))
        elif lower.startswith(("http://", "https://")):
            found_socials = extract_socials_from_text(href)
            socials.update(found_socials)

            if domain_of(href) == base_domain:
                if any(
                    kw in lower
                    for kw in ("contact", "about", "reach-us", "get-in-touch")
                ):
                    if href not in contact_pages:
                        contact_pages.append(href)
        elif href.startswith("/"):
            if any(
                kw in lower
                for kw in ("contact", "about", "reach-us", "get-in-touch")
            ):
                full_url = urljoin(base_url, href)
                if full_url not in contact_pages:
                    contact_pages.append(full_url)

    ld_data = _extract_from_json_ld(parser.json_ld_blocks)
    phones.extend(ld_data["phones"])
    emails.extend(ld_data["emails"])
    socials.update(ld_data["socials"])

    visible_text = html_lib.unescape(" ".join(parser.text_parts))
    phones.extend(extract_phones_from_text(visible_text))
    emails.extend(extract_emails_from_text(visible_text))
    socials.update(extract_socials_from_text(html_text))

    address = ld_data["address"]
    if not address and parser.address_parts:
        address = ", ".join(parser.address_parts[:4])

    return {
        "phones": phones,
        "emails": emails,
        "socials": socials,
        "address": address,
        "opening_hours": ld_data["opening_hours"],
        "contact_pages": contact_pages[:2],
    }


async def fetch_website_contacts(url):
    """Fetch a business homepage and up to 1 contact page to extract details."""
    if not url or not url.startswith(("http://", "https://")):
        return {}

    collected = {
        "phones": [],
        "emails": [],
        "socials": {},
        "address": "",
        "opening_hours": "",
    }

    try:
        async with httpx.AsyncClient(
            timeout=6.5,
            follow_redirects=True,
            headers=BROWSER_HEADERS,
        ) as client:
            resp = await client.get(url)
            if resp.status_code >= 400:
                return collected

            content_type = resp.headers.get("content-type", "").lower()
            if "text/html" not in content_type and "application/xhtml" not in content_type:
                return collected

            html_text = resp.text[:400_000]
            first_pass = extract_contacts_from_html(html_text, str(resp.url))

            collected["phones"].extend(first_pass["phones"])
            collected["emails"].extend(first_pass["emails"])
            collected["socials"].update(first_pass["socials"])
            if first_pass["address"]:
                collected["address"] = first_pass["address"]
            if first_pass["opening_hours"]:
                collected["opening_hours"] = first_pass["opening_hours"]

            # If phone or email is still missing, check the site's contact page.
            if (not collected["phones"] or not collected["emails"]) and first_pass["contact_pages"]:
                contact_url = first_pass["contact_pages"][0]
                try:
                    c_resp = await client.get(contact_url)
                    if c_resp.status_code < 400:
                        c_pass = extract_contacts_from_html(
                            c_resp.text[:350_000],
                            str(c_resp.url),
                        )
                        collected["phones"].extend(c_pass["phones"])
                        collected["emails"].extend(c_pass["emails"])
                        collected["socials"].update(c_pass["socials"])
                        if not collected["address"] and c_pass["address"]:
                            collected["address"] = c_pass["address"]
                        if not collected["opening_hours"] and c_pass["opening_hours"]:
                            collected["opening_hours"] = c_pass["opening_hours"]
                except Exception:
                    pass

    except Exception:
        pass

    return collected


def _merge_contact_lists(existing_list, new_items, is_phone=False):
    merged = []
    seen = set()

    for item in existing_list + new_items:
        val = str(item or "").strip()
        if not val:
            continue
        if is_phone:
            digits = re.sub(r"\D", "", val)
            if not digits:
                continue
            key = digits[-9:] if len(digits) >= 9 else digits
        else:
            key = val.lower()

        if key not in seen:
            seen.add(key)
            merged.append(val)

    return merged


def _apply_extracted_contacts(business, extracted, source_label):
    """Merge newly extracted contact details into a business dict."""
    added_any = False

    existing_phones = []
    if business.get("phone"):
        existing_phones.append(business["phone"])
    existing_phones.extend(business.get("additional_phones") or [])

    new_phones = extracted.get("phones") or []
    merged_phones = _merge_contact_lists(existing_phones, new_phones, is_phone=True)
    if merged_phones:
        if not business.get("phone"):
            added_any = True
        elif len(merged_phones) > len(existing_phones):
            added_any = True
        business["phone"] = merged_phones[0]
        business["additional_phones"] = merged_phones[1:4]

    existing_emails = []
    if business.get("email"):
        existing_emails.append(business["email"])
    existing_emails.extend(business.get("additional_emails") or [])

    new_emails = extracted.get("emails") or []
    merged_emails = _merge_contact_lists(existing_emails, new_emails, is_phone=False)
    if merged_emails:
        if not business.get("email"):
            added_any = True
        elif len(merged_emails) > len(existing_emails):
            added_any = True
        business["email"] = merged_emails[0]
        business["additional_emails"] = merged_emails[1:4]

    socials = dict(business.get("social_links") or {})
    for platform, url in (extracted.get("socials") or {}).items():
        if url and not socials.get(platform):
            socials[platform] = url
            added_any = True

    if socials:
        business["social_links"] = socials
        if socials.get("whatsapp") and not business.get("whatsapp"):
            business["whatsapp"] = socials["whatsapp"]

    if extracted.get("address"):
        current_loc = business.get("location", "")
        search_loc = business.get("search_location", "")
        if not current_loc or current_loc == search_loc:
            business["location"] = extracted["address"]

    if extracted.get("opening_hours") and not business.get("opening_hours"):
        business["opening_hours"] = extracted["opening_hours"]

    if added_any and source_label:
        existing_sources = [
            s.strip()
            for s in str(business.get("contact_source") or "").split(",")
            if s.strip()
        ]
        if source_label not in existing_sources:
            existing_sources.append(source_label)
        business["contact_source"] = ", ".join(existing_sources)


# ---------------------------------------------------------------------------
# OSM Conversion & Discovery
# ---------------------------------------------------------------------------

def osm_element_to_business(element):
    tags = element.get("tags", {})
    name = tags.get("name")

    if not name:
        return None

    if element.get("type") == "node":
        latitude = element.get("lat")
        longitude = element.get("lon")
    else:
        center = element.get("center", {})
        latitude = center.get("lat")
        longitude = center.get("lon")

    category_fields = [
        "shop", "office", "amenity", "healthcare",
        "craft", "tourism", "leisure", "sport",
        "club", "industrial",
    ]

    category = next(
        (tags[field] for field in category_fields if tags.get(field)),
        "",
    )

    if tags.get("addr:full"):
        address = tags.get("addr:full")
    else:
        address_parts = [
            tags.get("addr:housenumber"),
            tags.get("addr:street"),
            tags.get("addr:place"),
            tags.get("addr:suburb") or tags.get("addr:neighbourhood"),
            tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"),
            tags.get("addr:district") or tags.get("addr:state"),
            tags.get("addr:postcode"),
            tags.get("addr:country"),
        ]
        address = ", ".join(part for part in address_parts if part)

    raw_phones = []
    for key in (
        "phone", "contact:phone", "mobile", "contact:mobile",
        "phone:mobile", "telephone", "contact:telephone",
    ):
        raw_phones.extend(split_multi_values(tags.get(key)))
    phones = _merge_contact_lists([], raw_phones, is_phone=True)

    raw_emails = []
    for key in ("email", "contact:email"):
        raw_emails.extend(split_multi_values(tags.get(key)))
    emails = _merge_contact_lists([], raw_emails, is_phone=False)

    website = (
        tags.get("website")
        or tags.get("contact:website")
        or tags.get("url")
        or tags.get("contact:url")
        or ""
    )

    whatsapp = tags.get("contact:whatsapp") or tags.get("whatsapp") or ""
    social_links = {}
    for platform, keys in (
        ("facebook", ("contact:facebook", "facebook")),
        ("instagram", ("contact:instagram", "instagram")),
        ("linkedin", ("contact:linkedin", "linkedin")),
        ("twitter", ("contact:twitter", "twitter")),
    ):
        val = next((tags.get(k) for k in keys if tags.get(k)), "")
        if val:
            social_links[platform] = val
    if whatsapp:
        social_links["whatsapp"] = whatsapp

    return {
        "business_name": name,
        "name": name,
        "location": address,
        "latitude": latitude,
        "longitude": longitude,
        "category": category,
        "phone": phones[0] if phones else "",
        "additional_phones": phones[1:4],
        "email": emails[0] if emails else "",
        "additional_emails": emails[1:4],
        "whatsapp": whatsapp,
        "social_links": social_links,
        "opening_hours": tags.get("opening_hours", ""),
        "website": website,
        "contact_source": "OpenStreetMap" if (phones or emails or whatsapp or social_links) else "",
        "source": "OpenStreetMap",
        "osm_id": f'{element.get("type")}/{element.get("id")}',
        "osm_tags": tags,
    }


async def find_businesses(
    location_info,
    business_type,
    radius=10000,
    max_leads=100,
):
    latitude = location_info["latitude"]
    longitude = location_info["longitude"]

    query = build_overpass_query(latitude, longitude, radius)
    elements = await fetch_overpass_data(query)

    businesses = []
    seen = set()

    for element in elements:
        business = osm_element_to_business(element)

        if not business:
            continue

        if not niche_matches_business(business, business_type):
            continue

        if not location_matches_osm_business(business, location_info, radius):
            continue

        unique_id = business.get("osm_id")
        if unique_id in seen:
            continue

        seen.add(unique_id)
        businesses.append(business)

    # Sort closest businesses first so the most location-accurate ones are kept.
    businesses.sort(key=lambda b: b.get("distance_meters", 999999))
    return businesses[:max_leads]


async def langsearch(query, count=10):
    if not LANGSEARCH_API_KEY:
        return []

    headers = {
        "Authorization": f"Bearer {LANGSEARCH_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "query": query,
        "freshness": "noLimit",
        "summary": True,
        "count": count,
    }

    try:
        async with httpx.AsyncClient(timeout=35) as client:
            response = await client.post(
                LANGSEARCH_URL,
                headers=headers,
                json=payload,
            )
            response.raise_for_status()
            return extract_langsearch_results(response.json())

    except (httpx.HTTPError, ValueError):
        return []


def result_value(item, *keys):
    for key in keys:
        value = item.get(key)
        if value:
            return str(value)
    return ""


def clean_business_title(title):
    """Remove common website title suffixes."""
    title = re.split(
        r"\s+[|–—-]\s+",
        title,
        maxsplit=1,
    )[0]

    return title.strip(" -|")


def looks_like_article(title, url):
    text = normalize_text(title)

    article_terms = {
        "top 10", "top 5", "top 20", "best restaurants", "best businesses",
        "list of", "directory", "near me",
        "things to do", "review", "reviews",
        "guide to", "how to", "news",
    }

    if any(term in text for term in article_terms):
        return True

    if is_directory_domain(url):
        return True

    return False


async def discover_web_businesses(location, location_info, business_type, max_leads):
    """Discover additional possible businesses through location-verified web search."""
    queries = [
        f'{business_type} in "{location}"',
        f'{business_type} "{location}" contact phone',
    ]

    discovered = []
    seen_urls = set()

    for query in queries:
        results = await langsearch(query, count=10)

        for item in results:
            if not isinstance(item, dict):
                continue

            title = result_value(item, "name", "title")
            url = result_value(item, "url", "link")
            snippet = result_value(item, "snippet", "description", "summary")

            if not title or not url:
                continue

            if not url.startswith(("http://", "https://")):
                continue

            if is_blocked_domain(url) or is_directory_domain(url):
                continue

            if looks_like_article(title, url):
                continue

            # Verify the result actually relates to the searched location.
            if not location_matches_web_result(title, url, snippet, location_info):
                continue

            if url in seen_urls:
                continue

            seen_urls.add(url)

            name = clean_business_title(title)
            if len(tokens(name)) < 1:
                continue

            snippet_phones = extract_phones_from_text(snippet)
            snippet_emails = extract_emails_from_text(snippet)
            snippet_socials = extract_socials_from_text(snippet)

            discovered.append({
                "business_name": name,
                "name": name,
                "location": location,
                "phone": snippet_phones[0] if snippet_phones else "",
                "additional_phones": snippet_phones[1:4],
                "email": snippet_emails[0] if snippet_emails else "",
                "additional_emails": snippet_emails[1:4],
                "whatsapp": snippet_socials.get("whatsapp", ""),
                "social_links": snippet_socials,
                "opening_hours": "",
                "website": url,
                "contact_source": "Web search" if (snippet_phones or snippet_emails or snippet_socials) else "",
                "source": "Web discovery",
                "web_discovery_url": url,
                "web_discovery_snippet": snippet,
                "category": business_type,
                "osm_id": "",
            })

            if len(discovered) >= max_leads:
                return discovered

    return discovered


def merge_businesses(osm_businesses, web_businesses):
    """Merge likely duplicates while retaining source and contact information."""
    merged = []
    name_index = {}

    for business in osm_businesses + web_businesses:
        name = normalize_text(business.get("business_name", ""))

        if not name:
            continue

        key = name

        if key not in name_index:
            copy = dict(business)
            copy["sources"] = [business.get("source", "")]
            name_index[key] = copy
            merged.append(copy)
        else:
            existing = name_index[key]

            source = business.get("source", "")
            if source and source not in existing["sources"]:
                existing["sources"].append(source)

            for field in ("location", "website", "whatsapp", "opening_hours"):
                if not existing.get(field) and business.get(field):
                    existing[field] = business[field]

            _apply_extracted_contacts(
                existing,
                {
                    "phones": ([business["phone"]] if business.get("phone") else [])
                    + (business.get("additional_phones") or []),
                    "emails": ([business["email"]] if business.get("email") else [])
                    + (business.get("additional_emails") or []),
                    "socials": business.get("social_links") or {},
                },
                business.get("contact_source") or "",
            )

    return merged


async def search_business_website(business):
    """Search for a business's website and harvest any contact info from snippets."""
    name = business.get("business_name", "")
    location = business.get("search_location") or business.get("location", "")
    niche = business.get("business_type", "")

    queries = [
        f'"{name}" "{location}" official website',
        f'"{name}" "{location}" {niche} contact phone email',
    ]

    candidates = []
    seen = set()
    harvested = {
        "phones": [],
        "emails": [],
        "socials": {},
    }

    name_words = tokens(name)

    for query in queries:
        items = await langsearch(query, count=5)

        for item in items:
            if not isinstance(item, dict):
                continue

            title = result_value(item, "name", "title")
            url = result_value(item, "url", "link")
            snippet = result_value(item, "snippet", "description", "summary")

            if not url or not url.startswith(("http://", "https://")):
                continue

            title_words = tokens(title)
            domain_words = tokens(domain_of(url).replace(".", " "))

            title_match = (
                bool(name_words)
                and (
                    name_words.issubset(title_words)
                    or normalize_text(name) in normalize_text(title)
                )
            )
            domain_match = bool(name_words) and name_words.issubset(domain_words)

            # Harvest phones, emails, and social URLs from matching results
            # (including social/directory pages, which often list phone/email).
            if title_match or domain_match:
                harvested["phones"].extend(extract_phones_from_text(snippet))
                harvested["emails"].extend(extract_emails_from_text(snippet))
                harvested["socials"].update(extract_socials_from_text(url))
                harvested["socials"].update(extract_socials_from_text(snippet))

            if is_blocked_domain(url) or is_directory_domain(url):
                continue

            if url in seen:
                continue
            seen.add(url)

            if not (title_match or domain_match):
                continue

            candidates.append({
                "title": title,
                "url": url,
                "snippet": snippet,
                "match_status": "name_match_unverified",
            })

    return candidates, harvested


def set_contact_status(business):
    phone = business.get("phone", "")
    email = business.get("email", "")
    whatsapp = business.get("whatsapp", "")
    socials = business.get("social_links") or {}

    if phone and email:
        status = "phone_and_email_available"
    elif phone:
        status = "phone_available"
    elif email:
        status = "email_available"
    elif whatsapp or socials:
        status = "social_or_whatsapp_available"
    else:
        status = "missing"

    business["contact_status"] = status
    business["has_contact_details"] = bool(phone or email or whatsapp or socials)

    if business["has_contact_details"]:
        business["contact_source"] = (
            business.get("contact_source") or "OpenStreetMap"
        )
    else:
        business["contact_source"] = ""

    return business


async def enrich_business(business):
    result = dict(business)

    result.setdefault("candidate_websites", [])
    result.setdefault("research_sources", [])
    result["website_checked"] = True

    osm_website = result.get("website", "")

    try:
        candidates, harvested = await search_business_website(result)
        result["candidate_websites"] = candidates
        result["research_sources"] = [
            {
                "title": item["title"],
                "url": item["url"],
            }
            for item in candidates
        ]
        _apply_extracted_contacts(result, harvested, "Web search")
        result["research_status"] = "completed"

    except Exception:
        result["research_status"] = "failed"

    # Scrape the business website (or top candidate) for direct contact details.
    target_site = osm_website or (
        result["candidate_websites"][0]["url"]
        if result.get("candidate_websites")
        else ""
    )
    if target_site and not is_blocked_domain(target_site) and not is_directory_domain(target_site):
        site_contacts = await fetch_website_contacts(target_site)
        _apply_extracted_contacts(result, site_contacts, "Website")

    if osm_website:
        result["website_status"] = "found"
        result["website_verification_status"] = "unverified"

    elif result["candidate_websites"]:
        result["website_status"] = "candidate_found"
        result["website_verification_status"] = "unverified"

    elif result["research_status"] == "failed":
        result["website_status"] = "research_failed"
        result["website_verification_status"] = "not_applicable"

    else:
        result["website_status"] = "not_found"
        result["website_verification_status"] = "not_applicable"

    result["is_potential_website_prospect"] = (
        not bool(osm_website)
        and not bool(result["candidate_websites"])
        and result["website_status"] == "not_found"
    )

    set_contact_status(result)

    return result


async def generate_business_leads(
    location,
    business_type,
    radius=None,
    max_leads=100,
    enrich=True,
):
    location_info = await find_location_info(location)
    effective_radius = radius if radius is not None else location_info["radius_meters"]

    # Run both discovery sources.
    osm_businesses, web_businesses = await asyncio.gather(
        find_businesses(
            location_info,
            business_type,
            effective_radius,
            max_leads,
        ),
        discover_web_businesses(
            location,
            location_info,
            business_type,
            max_leads,
        ),
    )

    # Keep web-only discovery records clearly identified.
    for business in osm_businesses + web_businesses:
        business["search_location"] = location
        business["business_type"] = business_type

        if not business.get("location"):
            business["location"] = location

    businesses = merge_businesses(
        osm_businesses,
        web_businesses,
    )

    businesses = businesses[:max_leads]

    if enrich:
        semaphore = asyncio.Semaphore(5)

        async def limited_enrich(business):
            async with semaphore:
                return await enrich_business(business)

        businesses = await asyncio.gather(
            *[limited_enrich(business) for business in businesses]
        )

    else:
        for business in businesses:
            business["website_status"] = (
                "found" if business.get("website") else "not_checked"
            )
            business["candidate_websites"] = []
            business["research_sources"] = []
            business["is_potential_website_prospect"] = False
            set_contact_status(business)

    # Prioritize prospects with contact details, then prospects without them.
    def sort_key(business):
        if business.get("is_potential_website_prospect"):
            return 0 if business.get("has_contact_details") else 1

        if business.get("website_status") == "candidate_found":
            return 2

        if business.get("website_status") == "found":
            return 3

        return 4

    businesses.sort(key=sort_key)

    prospects = [
        business for business in businesses
        if business.get("is_potential_website_prospect")
    ]

    website_candidates = [
        business for business in businesses
        if business.get("website_status") == "candidate_found"
    ]

    website_listed = [
        business for business in businesses
        if business.get("website_status") == "found"
    ]

    prospects_with_contacts = [
        business for business in prospects
        if business.get("has_contact_details")
    ]

    prospects_without_contacts = [
        business for business in prospects
        if not business.get("has_contact_details")
    ]

    return {
        "success": True,
        "search_location": location,
        "resolved_location": location_info["display_name"],
        "coordinates": {
            "latitude": location_info["latitude"],
            "longitude": location_info["longitude"],
        },
        "business_type": business_type,
        "radius_meters": effective_radius,
        "total_leads": len(businesses),
        "osm_leads_found": len(osm_businesses),
        "web_discovery_leads_found": len(web_businesses),
        "researched_leads": sum(
            1 for business in businesses
            if business.get("research_status") == "completed"
        ),
        "website_candidates": len(website_candidates),
        "businesses_with_website_listed": len(website_listed),
        "potential_website_prospects": len(prospects),
        "prospects_with_contact_details": len(prospects_with_contacts),
        "prospects_missing_contact_details": len(prospects_without_contacts),
        "potential_website_prospect_list": prospects,
        "businesses": businesses,
    }


async def test_langsearch():
    results = await langsearch(
        "pharmacies in Gulberg Lahore Pakistan",
        count=5,
    )

    print("LangSearch results:")
    for item in results:
        print(
            result_value(item, "name", "title"),
            result_value(item, "url", "link"),
        )

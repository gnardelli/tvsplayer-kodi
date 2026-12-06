# -*- coding: utf-8 -*-
"""M3U / M3U8 playlist parser (no Kodi dependencies, unit-testable).

Understands the usual IPTV-style format:
    #EXTM3U
    #EXTINF:-1 tvg-logo="http://.../logo.png" group-title="News" radio="false",Channel name
    #EXTVLCOPT:http-user-agent=Mozilla/5.0
    http://stream-address
Lines that are just an address (no #EXTINF) are accepted too.
"""
import re
import unicodedata

from . import net

TV = "tv"
RADIO = "radio"

# How the channels of a playlist are sorted into the TV / Radio menus
TYPE_AUTO = "auto"
TYPE_TV = "tv"
TYPE_RADIO = "radio"

_ATTRIBUTE = re.compile(r'([\w-]+)="([^"]*)"')
_ATTRIBUTE_SPAN = re.compile(r'[\w-]+="[^"]*"')
_AUDIO_EXTENSIONS = (".mp3", ".aac", ".ogg", ".opus", ".m4a", ".pls", ".flac", ".wav")


# ── Country of the channel (folder "By country"). Same rules as the website, Android and Samsung ──
# Two-letter codes recognised as tags ("IT: Rai 1", "[DE] ZDF"); UK like the guides (not GB)
_CODES = set(("IT DE AT CH FR BE NL LU ES PT UK IE DK SE NO FI IS PL CZ SK HU RO BG GR HR SI RS BA ME MK AL MT CY TR UA "
              "RU BY LT LV EE MD GE AM AZ US CA MX BR AR CL CO PE VE EC UY PY BO CR PA DO PR CU AU NZ IN PK BD LK JP KR CN TW HK "
              "TH VN PH ID MY SG IL AE SA QA KW EG MA DZ TN NG ZA KE IR IQ SY LB JO").split())
_CODE3 = {"ITA": "IT", "GER": "DE", "DEU": "DE", "FRA": "FR", "ESP": "ES", "SPA": "ES", "POR": "PT", "POL": "PL", "USA": "US",
          "GBR": "UK", "NLD": "NL", "HOL": "NL", "TUR": "TR", "GRE": "GR", "ROU": "RO", "ROM": "RO", "RUS": "RU", "UKR": "UA",
          "BRA": "BR", "MEX": "MX", "ARG": "AR", "CAN": "CA", "AUS": "AU", "IND": "IN", "ALB": "AL", "SRB": "RS", "HRV": "HR",
          "CRO": "HR", "CZE": "CZ", "HUN": "HU", "SWE": "SE", "NOR": "NO", "DNK": "DK", "FIN": "FI", "BEL": "BE", "SUI": "CH",
          "AUT": "AT", "IRL": "IE", "BUL": "BG", "BGR": "BG", "SVK": "SK", "SVN": "SI"}
# Words (lowercase, no accents) that tell a country in the name or the category
_WORDS = {"italy": "IT", "italia": "IT", "italian": "IT", "italiano": "IT", "italiana": "IT", "italiani": "IT", "ita": "IT",
          "usa": "US", "united states": "US", "uk": "UK", "united kingdom": "UK", "britain": "UK", "british": "UK",
          "england": "UK", "france": "FR", "french": "FR", "francais": "FR", "francaise": "FR", "germany": "DE",
          "german": "DE", "deutschland": "DE", "deutsch": "DE", "spain": "ES", "spanish": "ES", "espana": "ES",
          "portugal": "PT", "portuguese": "PT", "poland": "PL", "polska": "PL", "polish": "PL", "netherlands": "NL",
          "nederland": "NL", "dutch": "NL", "holland": "NL", "belgium": "BE", "belgique": "BE", "switzerland": "CH",
          "schweiz": "CH", "suisse": "CH", "svizzera": "CH", "austria": "AT", "osterreich": "AT", "greece": "GR",
          "greek": "GR", "turkey": "TR", "turkiye": "TR", "turkish": "TR", "romania": "RO", "romanian": "RO",
          "hungary": "HU", "magyar": "HU", "czech": "CZ", "czechia": "CZ", "cesko": "CZ", "bosnia": "BA", "macedonia": "MK", "montenegro": "ME", "belarus": "BY", "moldova": "MD", "armenia": "AM", "azerbaijan": "AZ", "taiwan": "TW", "singapore": "SG", "hong kong": "HK", "ecuador": "EC", "uruguay": "UY", "paraguay": "PY", "bolivia": "BO", "panama": "PA", "costa rica": "CR", "luxembourg": "LU", "iceland": "IS", "slovakia": "SK", "croatia": "HR", "hrvatska": "HR",
          "serbia": "RS", "albania": "AL", "shqip": "AL", "bulgaria": "BG", "ukraine": "UA", "russia": "RU",
          "russian": "RU", "sweden": "SE", "sverige": "SE", "swedish": "SE", "norway": "NO", "norge": "NO",
          "denmark": "DK", "danmark": "DK", "finland": "FI", "suomi": "FI", "ireland": "IE", "canada": "CA",
          "mexico": "MX", "brazil": "BR", "brasil": "BR", "argentina": "AR", "chile": "CL", "colombia": "CO",
          "peru": "PE", "venezuela": "VE", "india": "IN", "pakistan": "PK", "japan": "JP", "korea": "KR", "china": "CN",
          "australia": "AU", "new zealand": "NZ", "south africa": "ZA", "egypt": "EG", "israel": "IL", "iran": "IR",
          "philippines": "PH", "indonesia": "ID", "vietnam": "VN", "thailand": "TH", "malaysia": "MY", "malta": "MT",
          "cyprus": "CY", "slovenia": "SI", "lithuania": "LT", "latvia": "LV", "estonia": "EE", "morocco": "MA",
          "algeria": "DZ", "tunisia": "TN", "nigeria": "NG"}
# Languages of one country only (not English, Spanish, Arabic, French, German, Portuguese: too many countries)
_LANGS = {"italian": "IT", "ita": "IT", "it": "IT", "polish": "PL", "pol": "PL", "pl": "PL", "greek": "GR", "ell": "GR",
          "el": "GR", "turkish": "TR", "tur": "TR", "tr": "TR", "romanian": "RO", "ron": "RO", "ro": "RO",
          "hungarian": "HU", "hun": "HU", "hu": "HU", "czech": "CZ", "ces": "CZ", "cs": "CZ", "dutch": "NL", "nld": "NL",
          "nl": "NL", "swedish": "SE", "swe": "SE", "sv": "SE", "norwegian": "NO", "nor": "NO", "no": "NO", "nb": "NO",
          "danish": "DK", "dan": "DK", "da": "DK", "finnish": "FI", "fin": "FI", "fi": "FI", "japanese": "JP", "jpn": "JP",
          "ja": "JP", "korean": "KR", "kor": "KR", "ko": "KR", "ukrainian": "UA", "ukr": "UA", "uk": "UA",
          "croatian": "HR", "hrv": "HR", "hr": "HR", "serbian": "RS", "srp": "RS", "sr": "RS", "bulgarian": "BG",
          "bul": "BG", "bg": "BG", "albanian": "AL", "sqi": "AL", "sq": "AL", "hebrew": "IL", "heb": "IL", "he": "IL",
          "persian": "IR", "farsi": "IR", "fas": "IR", "fa": "IR", "thai": "TH", "tha": "TH", "th": "TH",
          "vietnamese": "VN", "vie": "VN", "vi": "VN", "indonesian": "ID", "ind": "ID", "id": "ID", "hindi": "IN",
          "hin": "IN", "hi": "IN", "slovak": "SK", "slk": "SK", "sk": "SK", "slovenian": "SI", "slv": "SI", "sl": "SI",
          "lithuanian": "LT", "lit": "LT", "lt": "LT", "latvian": "LV", "lav": "LV", "lv": "LV", "estonian": "EE",
          "est": "EE", "et": "EE"}
# National domains of the address (not those used as generic ones: .tv .io .co .me .fm .am .ly .to .cc…)
_TLDS = set(("it de at ch fr be nl es pt uk ie dk se no fi pl cz sk hu ro bg gr hr si rs ba al mt cy tr ua ru lt lv ee "
             "br ar mx cl pe jp kr cn tw in pk il ir eg ma za").split())
_TAG_START = re.compile(r"^[\[(|]?\s*([A-Z]{2,3})\s*(?:[\])|:]|\s-\s|\s\|)")
_TAG_END = re.compile(r"(?:[\[(|]|\s-|\s\|)\s*([A-Z]{2,3})\s*[\])|]?$")
_NOT_WORD = re.compile(r"[^a-z0-9]+")


def _plain(s):
    return unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode("ascii").lower()


def country_code(raw):
    c = (raw or "").strip().upper()
    if c == "GB":
        c = "UK"
    if c in _CODE3:
        return _CODE3[c]
    return c if c in _CODES else None


def _country_of_tvg_id(tvg_id):
    # National edition after the @ ("Cine666byPlutoTV.de@FR" -> FR): it wins over the channel's code
    feed = (tvg_id or "").split("@")[1].strip() if "@" in (tvg_id or "") else ""
    if re.match(r"^[A-Z]{2}$", feed) and country_code(feed):
        return country_code(feed)
    code = (tvg_id or "").split("@")[0]
    if "." not in code:
        return None
    c = code.rsplit(".", 1)[1].upper()
    if c == "GB":
        return "UK"
    return c if re.match(r"^[A-Z]{2}$", c) else None


def _tag(text):
    s = (text or "").strip()
    m = _TAG_START.search(s) or _TAG_END.search(s)
    return country_code(m.group(1)) if m else None


def _word(text):
    s = " " + _NOT_WORD.sub(" ", _plain(text)) + " "
    found = None
    for w, c in _WORDS.items():
        if " %s " % w not in s:
            continue
        if found and found != c:
            return None
        found = c
    return found


def _lang(value):
    return _LANGS.get(_plain(re.split(r"[;,|]", value or "")[0]).strip())


def _tld(url):
    m = re.match(r"^[a-z]+://([^/:?#]+)", url or "", re.IGNORECASE)
    if not m or re.match(r"^[\d.]+$", m.group(1)):
        return None
    t = m.group(1).lower().rsplit(".", 1)[-1]
    return country_code(t) if t in _TLDS else None


def country_of(attrs, name, group, url, use_domain=True):
    """Country of a channel from what the playlist says ("IT") or None."""
    first = re.split(r"[;,|\s]", attrs.get("tvg-country") or attrs.get("country") or "")[0]
    return (country_code(first) or _tag(name) or _word(name) or _country_of_tvg_id(attrs.get("tvg-id")) or _tag(group)
            or _word(group) or _lang(attrs.get("tvg-language") or attrs.get("language") or attrs.get("lang"))
            or (_tld(url) if use_domain else None))


def _host(url):
    m = re.match(r"^[a-z]+://([^/:?#]+)", url or "", re.IGNORECASE)
    return m.group(1).lower() if m else ""


def _add_domain_countries(entries):
    """National domain only for addresses of few channels: one used by 5+ channels of the playlist is a
    service (short links like jmp2.uk of the Pluto channels, CDNs), not the broadcaster."""
    counts = {}
    for e in entries:
        h = _host(e["url"])
        counts[h] = counts.get(h, 0) + 1
    for e in entries:
        if not e["country"] and counts[_host(e["url"])] < 5:
            e["country"] = _tld(e["url"].split("|")[0]) or ""
    return entries


COUNTRY_NAMES = {"IT": "Italy", "DE": "Germany", "AT": "Austria", "CH": "Switzerland", "FR": "France", "BE": "Belgium",
                 "NL": "Netherlands", "LU": "Luxembourg", "ES": "Spain", "PT": "Portugal", "UK": "United Kingdom",
                 "IE": "Ireland", "DK": "Denmark", "SE": "Sweden", "NO": "Norway", "FI": "Finland", "IS": "Iceland",
                 "PL": "Poland", "CZ": "Czechia", "SK": "Slovakia", "HU": "Hungary", "RO": "Romania", "BG": "Bulgaria",
                 "GR": "Greece", "HR": "Croatia", "SI": "Slovenia", "RS": "Serbia", "BA": "Bosnia", "ME": "Montenegro",
                 "MK": "North Macedonia", "AL": "Albania", "MT": "Malta", "CY": "Cyprus", "TR": "Turkey", "UA": "Ukraine",
                 "RU": "Russia", "BY": "Belarus", "LT": "Lithuania", "LV": "Latvia", "EE": "Estonia", "MD": "Moldova",
                 "GE": "Georgia", "AM": "Armenia", "AZ": "Azerbaijan", "US": "United States", "CA": "Canada", "MX": "Mexico",
                 "BR": "Brazil", "AR": "Argentina", "CL": "Chile", "CO": "Colombia", "PE": "Peru", "VE": "Venezuela",
                 "EC": "Ecuador", "UY": "Uruguay", "PY": "Paraguay", "BO": "Bolivia", "CR": "Costa Rica", "PA": "Panama",
                 "DO": "Dominican Republic", "PR": "Puerto Rico", "CU": "Cuba", "AU": "Australia", "NZ": "New Zealand",
                 "IN": "India", "PK": "Pakistan", "BD": "Bangladesh", "LK": "Sri Lanka", "JP": "Japan", "KR": "South Korea",
                 "CN": "China", "TW": "Taiwan", "HK": "Hong Kong", "TH": "Thailand", "VN": "Vietnam", "PH": "Philippines",
                 "ID": "Indonesia", "MY": "Malaysia", "SG": "Singapore", "IL": "Israel", "AE": "United Arab Emirates",
                 "SA": "Saudi Arabia", "QA": "Qatar", "KW": "Kuwait", "EG": "Egypt", "MA": "Morocco", "DZ": "Algeria",
                 "TN": "Tunisia", "NG": "Nigeria", "ZA": "South Africa", "KE": "Kenya", "IR": "Iran", "IQ": "Iraq",
                 "SY": "Syria", "LB": "Lebanon", "JO": "Jordan"}


def parse(text, default_group, type_mode=TYPE_AUTO):
    """Returns a list of entries: dict(name, logo, group, url, type, country)."""
    entries = []
    name = None
    attrs = {}
    group_line = None
    headers = {}

    for raw in text.splitlines():
        line = raw.strip().lstrip("﻿")
        if not line:
            continue
        upper = line.upper()
        if upper.startswith("#EXTINF"):
            header = line.split(":", 1)[1] if ":" in line else ""
            attrs = {k.lower(): v for k, v in _ATTRIBUTE.findall(header)}
            name = _display_name(header)
        elif upper.startswith("#EXTGRP:"):
            group_line = line.split(":", 1)[1].strip()
        elif upper.startswith("#EXTVLCOPT:"):
            # Stream headers some providers need (converted to Kodi's "url|Header=value" syntax)
            option = line.split(":", 1)[1]
            key, _, value = option.partition("=")
            key = key.strip().lower()
            if key == "http-user-agent":
                headers["User-Agent"] = value.strip()
            elif key == "http-referrer":
                headers["Referer"] = value.strip()
        elif line.startswith("#"):
            continue  # #EXTM3U, comments, unknown tags
        else:
            url = line
            title = (name or "").strip() or attrs.get("tvg-name", "").strip() or \
                url.split("?")[0].rstrip("/").rsplit("/", 1)[-1] or url
            group = attrs.get("group-title", "").strip() or (group_line or "").strip() or default_group
            country = country_of(attrs, title, group, url, use_domain=False) or ""
            url = net.with_headers(url, headers)
            entries.append({
                "name": title,
                "logo": attrs.get("tvg-logo", "").strip(),
                "group": group,
                "url": url,
                "type": _type_of(type_mode, attrs, group, url),
                "country": country,
            })
            name, attrs, group_line, headers = None, {}, None, {}
    return _add_domain_countries(entries)


_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_QUALITY = re.compile(r"[\s\-|]+(hd|fhd|uhd|sd|hevc|h\.?26[45]|\d{3,4}p)$", re.IGNORECASE)


def clean_name(raw):
    """The channel's name without what only tells one link from another, so the same channel is one
    row: "News (576p) [Geo-blocked]", "News HD" -> "News". Same as cleanName() of the website and the apps."""
    s = re.sub(r"\s+", " ", _BRACKETS.sub(" ", raw or "")).strip()
    while True:
        t = _QUALITY.sub("", s).strip()
        if t == s:
            break
        s = t
    return s or (raw or "")


def _display_name(header):
    """Name of an #EXTINF line: '-1 tvg-name="a,b",Name' -> 'Name'.

    The name starts after the last key="value" attribute, at the first comma outside quotes and
    brackets: works with user-agent=Mozilla/5.0 (KHTML, like Gecko) Chrome/... without quotes or
    with only one (same rule as tvsplayer.app, Android and Samsung).
    """
    start = 0
    for m in _ATTRIBUTE_SPAN.finditer(header):
        start = m.end()
    in_quotes, depth, first = False, 0, -1
    for i in range(start, len(header)):
        c = header[i]
        if c == '"':
            in_quotes = not in_quotes
        elif in_quotes:
            continue
        elif c == "(":
            depth += 1
        elif c == ")":
            depth = max(0, depth - 1)
        elif c == ",":
            if depth == 0:
                return header[i + 1:].strip()
            if first < 0:
                first = i
    return header[first + 1:].strip() if first >= 0 else ""   # bracket never closed


def is_hls_stream(text):
    """The address is a single HLS stream (one channel), not a playlist of channels."""
    return re.search(r"#EXT-X-(STREAM-INF|TARGETDURATION|MEDIA-SEQUENCE)", text[:8192], re.I) is not None


# Whole names that say nothing about the channel ("index", "master", "playlist_720", "chunklist_w1"...).
# Anchored and with a separator before the number, so real names such as "video24" or "livetv" are kept.
_GENERIC_NAME = re.compile(
    r"^(index|master|playlist|chunklist|stream|live|main|mono|manifest|video|hls)([_\-]\w*\d\w*)?$", re.I)


def _clean_part(part):
    try:
        from urllib.parse import unquote
        part = unquote(part)
    except Exception:
        pass
    return re.sub(r"[_+]+", " ", re.sub(r"\.(m3u8?|ts|mp4)$", "", part, flags=re.I)).strip()


def single(url, group, type_mode=TYPE_AUTO):
    """An HLS stream as a one-channel playlist. Name: the file name or, if generic, the nearest folder
    that is not ("/ch1/index.m3u8" -> "ch1"), and only then the site, so two streams from one site
    stay two channels. Type as chosen for the playlist (automatic: the same rules as parse())."""
    path = re.sub(r"^[a-z][a-z0-9+.\-]*://[^/]*", "", url.split("?")[0].split("#")[0], flags=re.I)
    name = ""
    for part in reversed([p for p in path.split("/") if p]):
        part = _clean_part(part)
        if part and not _GENERIC_NAME.match(part.replace(" ", "_")):
            name = part
            break
    if not name:
        host = re.match(r"^https?://([^/:?#]+)", url, re.I)
        name = re.sub(r"^www\.", "", host.group(1), flags=re.I) if host else url
    return [{"name": name, "logo": "", "group": group, "url": url, "type": _type_of(type_mode, {}, group, url)}]


def _type_of(type_mode, attrs, group, url):
    if type_mode == TYPE_TV:
        return TV
    if type_mode == TYPE_RADIO:
        return RADIO
    path = url.split("|")[0].split("?")[0].lower()
    radio = attrs.get("radio", "").lower() == "true" or \
        attrs.get("tvg-type", "").lower() == "radio" or \
        "radio" in group.lower() or \
        path.endswith(_AUDIO_EXTENSIONS)
    return RADIO if radio else TV

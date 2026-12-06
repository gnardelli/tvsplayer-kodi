# -*- coding: utf-8 -*-
"""Local storage (JSON files in the add-on's profile folder). No Kodi dependencies.

playlists.json      [{id, name, source, kind, type_mode, count, updated}]
entries_<id>.json   [{name, logo, group, url, type}]   (channels of one playlist)
favorites.json      [{name, logo, group, url, type}]
checks.json         {url: [1 works / 0 not, when]}   (link that played last is tried first)
"""
import io
import json
import os
import re
import tempfile
import time
import uuid

from . import m3u

KIND_URL = "url"
KIND_FILE = "file"
KIND_RADIO = "radiobrowser"

_SCHEME_HOST = re.compile(r"^([a-z][a-z0-9+.-]*://)([^/?#]+)(.*)$", re.IGNORECASE)


def same_source(source):
    """Address of a playlist to compare: spaces, upper case in the host and a final "/" do not count
    (same rule as the website and the apps)."""
    s = (source or "").strip()
    m = _SCHEME_HOST.match(s)
    if m:
        s = m.group(1).lower() + m.group(2).lower() + m.group(3)
    return s.rstrip("/")


class Store(object):

    def __init__(self, data_dir):
        self.dir = data_dir
        if not os.path.isdir(data_dir):
            os.makedirs(data_dir)

    # ── files ────────────────────────────────────────────────────────────
    def _path(self, name):
        return os.path.join(self.dir, name)

    def _load(self, name, default):
        try:
            with io.open(self._path(name), "r", encoding="utf-8") as f:
                return json.load(f)
        except (IOError, OSError, ValueError):
            return default

    def _save(self, name, data):
        """Write to a unique temporary file, then replace the old file in one step: an interrupted
        save never leaves the data missing."""
        fd, tmp = tempfile.mkstemp(prefix=name + ".", suffix=".tmp", dir=self.dir)
        try:
            with io.open(fd, "w", encoding="utf-8") as f:
                f.write(json.dumps(data, ensure_ascii=False))
            os.replace(tmp, self._path(name))
        except Exception:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise

    # ── playlists ────────────────────────────────────────────────────────
    def playlists(self):
        return self._load("playlists.json", [])

    def playlist(self, playlist_id):
        return next((p for p in self.playlists() if p["id"] == playlist_id), None)

    def add_playlist(self, name, source, kind, type_mode):
        playlist = {"id": uuid.uuid4().hex[:12], "name": name, "source": source, "kind": kind,
                    "type_mode": type_mode, "count": 0, "updated": 0}
        self._save("playlists.json", self.playlists() + [playlist])
        return playlist

    def find_playlist(self, source):
        """The playlist already in the list with this address / file / radio country, or None."""
        key = same_source(source)
        return next((p for p in self.playlists() if same_source(p["source"]) == key), None)

    def dedupe_playlists(self):
        """Playlists added twice (before this was checked): the first stays, with its channels.
        Returns how many were removed."""
        keep, gone = [], []
        for p in self.playlists():
            twin = next((q for q in keep if same_source(q["source"]) == same_source(p["source"])), None)
            if twin is None:
                keep.append(p)
                continue
            gone.append(p)
            if not twin.get("count") and p.get("count"):
                self._save("entries_%s.json" % twin["id"], self.entries(p["id"]))
                twin["count"], twin["updated"] = p["count"], p.get("updated", 0)
        if gone:
            self._save("playlists.json", keep)
            for p in gone:
                try:
                    os.remove(self._path("entries_%s.json" % p["id"]))
                except OSError:
                    pass
        return len(gone)

    def save_entries(self, playlist_id, entries):
        self._save("entries_%s.json" % playlist_id, entries)
        playlists = self.playlists()
        for p in playlists:
            if p["id"] == playlist_id:
                p["count"] = len(entries)
                p["updated"] = int(time.time())
        self._save("playlists.json", playlists)

    def delete_playlist(self, playlist_id):
        self._save("playlists.json", [p for p in self.playlists() if p["id"] != playlist_id])
        try:
            os.remove(self._path("entries_%s.json" % playlist_id))
        except OSError:
            pass

    def entries(self, playlist_id):
        return self._load("entries_%s.json" % playlist_id, [])

    # ── channels (entries merged across playlists) ───────────────────────
    def _all_channels(self, stream_type):
        """Same cleaned name and category = one channel ("News (576p)", "News HD" -> "News"); the same
        channel in other categories or playlists gets all the links with that name (fallback)."""
        merged = {}
        order = []
        for p in self.playlists():
            for e in self.entries(p["id"]):
                if e["type"] != stream_type:
                    continue
                name = m3u.clean_name(e["name"])
                key = (e["group"], name.lower())
                channel = merged.get(key)
                if channel is None:
                    channel = {"name": name, "group": e["group"], "logo": e["logo"],
                               "type": stream_type, "links": [], "pls": [], "country": ""}
                    merged[key] = channel
                    order.append(key)
                if p["id"] not in channel["pls"]:
                    channel["pls"].append(p["id"])
                if not channel["logo"] and e["logo"]:
                    channel["logo"] = e["logo"]
                if not channel["country"]:
                    # Saved before the country: from what there is
                    channel["country"] = e["country"] if "country" in e else (
                        m3u.country_of({}, e["name"], e["group"], e["url"].split("|")[0], use_domain=False) or "")
                if e["url"] not in channel["links"]:
                    channel["links"].append(e["url"])
        channels = [merged[k] for k in order]
        _main_country(channels)
        by_name = {}
        for c in channels:
            by_name.setdefault(c["name"].lower(), []).append(c)
        for same in by_name.values():
            if len(same) > 1:
                links = []
                for c in same:
                    links += [u for u in c["links"] if u not in links]
                for c in same:
                    c["links"] = list(links)
        return channels

    def countries(self, stream_type):
        """[(country or "?", channel_count)], most first, unknown ("?") at the end."""
        counts = {}
        for c in self.channels(stream_type):
            k = c["country"] or "?"
            counts[k] = counts.get(k, 0) + 1
        return sorted(counts.items(), key=lambda kv: (kv[0] == "?", -kv[1]))

    def channels(self, stream_type, group=None, query=None, playlist_id=None, country=None):
        """group None = all categories: a channel that is in several of them only once.
        playlist_id: only the channels of that playlist (search in one playlist).
        country: only the channels of that country ("?" = unknown)."""
        query = (query or "").lower()
        seen = set()
        out = []
        for c in self._all_channels(stream_type):
            if playlist_id and playlist_id not in c["pls"]:
                continue
            if country and (c["country"] or "?") != country:
                continue
            if query and query not in c["name"].lower():
                continue
            if group is not None:
                if c["group"] == group:
                    out.append(c)
                continue
            k = c["name"].lower()
            if k not in seen:
                seen.add(k)
                out.append(c)
        return out

    def channel(self, stream_type, group, name):
        return next((c for c in self.channels(stream_type, group) if c["name"] == name), None)

    def groups(self, stream_type, playlist_id=None, country=None):
        """[(group, channel_count)] in playlist order (of one playlist / one country: "?" = unknown)."""
        counts = {}
        order = []
        for c in self._all_channels(stream_type):
            if playlist_id and playlist_id not in c["pls"]:
                continue
            if country and (c["country"] or "?") != country:
                continue
            if c["group"] not in counts:
                counts[c["group"]] = 0
                order.append(c["group"])
            counts[c["group"]] += 1
        return [(g, counts[g]) for g in order]

    def has_channels(self):
        return any(p.get("count") for p in self.playlists())

    # ── favorites ────────────────────────────────────────────────────────
    def favorites(self):
        return self._load("favorites.json", [])

    def add_favorite(self, item):
        favorites = [f for f in self.favorites() if f["url"] != item["url"]]
        self._save("favorites.json", favorites + [item])

    def remove_favorite(self, url):
        self._save("favorites.json", [f for f in self.favorites() if f["url"] != url])

    def move_favorite(self, url, offset):
        """Up / down among the favourites of the same type (TV and radio are two separate lists)."""
        favorites = self.favorites()
        i = next((n for n, f in enumerate(favorites) if f["url"] == url), None)
        if i is None:
            return
        j = i + offset
        while 0 <= j < len(favorites) and favorites[j]["type"] != favorites[i]["type"]:
            j += offset
        if not 0 <= j < len(favorites):
            return
        favorites[i], favorites[j] = favorites[j], favorites[i]
        self._save("favorites.json", favorites)

    # ── links that work (learned while playing) ──────────────────────────
    def checks(self):
        return self._load("checks.json", {})

    def set_check(self, url, works):
        checks = self.checks()
        checks[url] = [1 if works else 0, int(time.time())]
        if len(checks) > 3000:   # the newest 3000
            for k in sorted(checks, key=lambda k: checks[k][1])[:len(checks) - 3000]:
                del checks[k]
        self._save("checks.json", checks)

    def ordered_links(self, links):
        """In the order they are tried: the one that worked last first, the ones that did not work last
        (results older than 7 days do not count). Same order as the website and the apps."""
        checks = self.checks()
        now = time.time()

        def rank(item):
            index, url = item
            r = checks.get(url)
            if not r or now - r[1] > 7 * 86400:
                return (1, 0, index)
            return (0, -r[1], index) if r[0] == 1 else (2, 0, index)
        return [url for _i, url in sorted(enumerate(links), key=rank)]


def _main_country(channels):
    """Channels without any hint: the country of almost all the others of their playlist (at least 10
    with a country and 80% the same). Same as the website and the other apps."""
    per_pl = {}
    for c in channels:
        if c["country"]:
            for pid in c["pls"]:
                per_pl.setdefault(pid, {})
                per_pl[pid][c["country"]] = per_pl[pid].get(c["country"], 0) + 1
    main = {}
    for pid, counts in per_pl.items():
        total = sum(counts.values())
        best = max(counts, key=counts.get)
        if total >= 10 and counts[best] >= total * 0.8:
            main[pid] = best
    for c in channels:
        if not c["country"]:
            c["country"] = next((main[p] for p in c["pls"] if p in main), "")

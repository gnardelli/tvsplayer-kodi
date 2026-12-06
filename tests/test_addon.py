# -*- coding: utf-8 -*-
"""End-to-end test of the add-on logic outside Kodi (fake Kodi modules + a local web server).

Run from the project root:  python kodi/tests/test_addon.py
Uses the internet only for the Radio Browser part (skip with --offline).
"""
import os
import shutil
import sys
import threading

try:
    from http.server import HTTPServer, SimpleHTTPRequestHandler
except ImportError:  # pragma: no cover
    raise SystemExit("Python 3 required")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_kodi as K  # noqa: E402  (installs the fake xbmc* modules)

sys.path.insert(0, os.path.join(K.ADDON_DIR, "resources", "lib"))
from tvsplayer import m3u  # noqa: E402
from tvsplayer.plugin import run  # noqa: E402

OFFLINE = "--offline" in sys.argv
BASE = "plugin://plugin.video.tvsplayer/"

# ── local web server with a test playlist and a "working" stream ─────────
WWW = os.path.join(HERE, "_www")
PLAYLIST = u"""#EXTM3U
#EXTINF:-1 tvg-logo="http://logo/news.png" group-title="News",News One
http://127.0.0.1:9/dead.m3u8
#EXTINF:-1 group-title="News",News One
http://127.0.0.1:{port}/stream.m3u8
#EXTINF:-1 group-title="Sport",Sport, "Live" HD
#EXTVLCOPT:http-user-agent=MyAgent/1.0
http://127.0.0.1:{port}/sport.m3u8
#EXTINF:-1 radio="true" group-title="Music",Radio Rock
http://127.0.0.1:{port}/rock.mp3
#EXTINF:-1 group-title="Radio Italia",Radio Pop
http://127.0.0.1:{port}/pop.aac
http://127.0.0.1:{port}/plain-entry.m3u8
"""


class Quiet(SimpleHTTPRequestHandler):
    def __init__(self, *a, **k):
        SimpleHTTPRequestHandler.__init__(self, *a, directory=WWW, **k)

    def log_message(self, *a):
        pass


def start_server():
    server = HTTPServer(("127.0.0.1", 0), Quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def call(query="", handle=1):
    """Runs the add-on like Kodi does for a menu/action; returns the listed items."""
    del K.DIRECTORY[:]
    run([BASE, str(handle), "?" + query if query else ""])
    return list(K.DIRECTORY)


def labels(items):
    return [i[1] for i in items]


def check(condition, message):
    print(("  OK   " if condition else "  FAIL ") + message)
    if not condition:
        check.failed += 1


check.failed = 0


def main():
    for d in (K.PROFILE, WWW):
        shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d)
    port = start_server()
    with open(os.path.join(WWW, "list.m3u"), "w", encoding="utf-8") as f:
        f.write(PLAYLIST.format(port=port))
    for name in ("stream.m3u8", "sport.m3u8", "rock.mp3", "pop.aac", "plain-entry.m3u8"):
        open(os.path.join(WWW, name), "w").write("#EXTM3U\n")

    print("1. M3U parser")
    entries = m3u.parse(PLAYLIST.format(port=port), "Default")
    check(len(entries) == 6, "6 entries read")
    check(entries[2]["name"] == 'Sport, "Live" HD', "name with comma and quotes")
    check(entries[2]["url"].endswith("|User-Agent=MyAgent/1.0"), "#EXTVLCOPT user agent → Kodi header")
    check([e["type"] for e in entries] == ["tv", "tv", "tv", "radio", "radio", "tv"], "TV / radio detection")
    check(entries[5]["group"] == "Default" and entries[5]["name"] == "plain-entry.m3u8", "plain address line")
    ua = m3u.parse('#EXTM3U\n#EXTINF:-1 tvg-id="x" http-user-agent=Mozilla/5.0 (X11; Linux) AppleWebKit '
                   '(KHTML, like Gecko) Chrome/120" group-title="News",Rai 1 HD\nhttp://a\n', "D")
    check(ua[0]["name"] == "Rai 1 HD" and ua[0]["group"] == "News", "name after an unquoted user agent with brackets (1.2.0): %s" % ua[0]["name"])
    check(m3u.is_hls_stream("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:6\nseg1.ts") and not m3u.is_hls_stream(PLAYLIST), "single HLS stream told apart from a playlist")
    one = m3u.single("https://www.example.com/live/Channel_One.m3u8?token=1", "Links")
    gen = m3u.single("https://cdn.example.org/hls/index.m3u8", "Links")
    check(one[0]["name"] == "Channel One" and gen[0]["name"] == "cdn.example.org" and one[0]["type"] == "tv", "one-channel playlist named after file or site")
    ch1 = m3u.single("https://cdn.example.com/ch1/index.m3u8", "cdn.example.com")
    ch2 = m3u.single("https://cdn.example.com/ch2/index.m3u8", "cdn.example.com")
    check(ch1[0]["name"] == "ch1" and ch2[0]["name"] == "ch2", "two generic streams from one site keep two names (folder): %s, %s" % (ch1[0]["name"], ch2[0]["name"]))
    check(m3u.single("https://x.tv/video24.m3u8", "G")[0]["name"] == "video24" and
          m3u.single("https://x.tv/livetv/playlist_720.m3u8", "G")[0]["name"] == "livetv", "real names kept, numbered generic names skipped")
    check(m3u.single("https://r.example/a/index.m3u8", "G", m3u.TYPE_RADIO)[0]["type"] == "radio" and
          m3u.single("https://r.example/a/index.m3u8", "My Radio")[0]["type"] == "radio" and
          m3u.single("https://r.example/a/index.m3u8", "G", m3u.TYPE_TV)[0]["type"] == "tv", "single stream honours Radio only / TV only / automatic")

    print("2. First start")
    if OFFLINE:
        K.ANSWERS[:] = [False]                       # decline the radio stations
    else:
        K.ANSWERS[:] = [True, "PRESELECTED"]         # accept; take the preselected country
    # "PRESELECTED" → answer the select with the index the add-on preselected (Italy, Kodi language "it")
    original_select = K.Dialog.select

    def select(self, heading, items, preselect=-1, *a, **k):
        if K.ANSWERS and K.ANSWERS[0] == "PRESELECTED":
            K.ANSWERS.pop(0)
            K.LOG.append(("select-preselected", items[preselect]))
            return preselect
        return original_select(self, heading, items, *a, **k)

    K.Dialog.select = select
    root = call()
    check(labels(root) == ["TV", "Radio", "Favourites", "Search", "Playlists", "TVS Player in the browser and on Android"],
          "main menu")
    check(K.SETTINGS["first_run_done"] == "true", "radio offered only once")
    if not OFFLINE:
        picked = [v for k, v in K.LOG if k == "select-preselected"]
        check(picked and picked[0].startswith("Ital"), "Italy preselected from Kodi language: %s" % picked)
        radio = call("action=groups&type=radio")
        check(len(radio) > 3 and radio[0][1].startswith("All ("), "radio categories: %s" % labels(radio)[:5])
    asked_before = len([k for k, v in K.LOG if k == "yesno"])
    call()
    asked_after = len([k for k, v in K.LOG if k == "yesno"])
    check(asked_after == asked_before, "second start does not ask again")

    print("3. Add playlist by web address")
    K.ANSWERS[:] = ["http://127.0.0.1:%d/list.m3u" % port, "My list", 0]   # address, name, Automatic
    call("action=pl_add_url")
    notes = [v for k, v in K.LOG if k == "notify"]
    check(notes and notes[-1] == "My list: 6 channels", "loaded: %s" % notes[-1:])
    tv = call("action=groups&type=tv")
    # 3 channels: the two "News One" entries are one channel with 2 links
    check(labels(tv) == ["All (3)", "News (1)", "Sport (1)", "My list (1)"], "TV categories %s" % labels(tv))

    print("3b. Filter by playlist (1.1.0)")
    pls = call("action=playlists")
    my_id = [i[0] for i in pls if i[1] == "My list"][0].split("id=")[1]
    menu = labels(call("action=playlist&id=" + my_id))
    check(menu[:2] == ["TV channels of this playlist", "Radio stations of this playlist"], "playlist menu %s" % menu)
    only = labels(call("action=groups&type=tv&pl=" + my_id))
    check(only == ["All (3)", "News (1)", "Sport (1)", "My list (1)"], "categories of that playlist %s" % only)
    check(labels(call("action=channels&type=tv&group=&pl=" + my_id)) == labels(call("action=channels&type=tv&group=")),
          "channels of that playlist")

    print("4. Channels and fallback")
    channels = call("action=channels&type=tv&group=News")
    check(labels(channels) == ["News One"] and channels[0][2] == "2 links", "duplicate merged: 2 links")
    check(channels[0][4].get("IsPlayable") == "true", "playable item")
    play_url = channels[0][0]
    del K.RESOLVED[:]
    run([play_url.split("?")[0], "1", "?" + play_url.split("?")[1]])
    check(K.RESOLVED and K.RESOLVED[-1][0] and K.RESOLVED[-1][1].endswith("/stream.m3u8"),
          "dead first link skipped, second plays: %s" % K.RESOLVED[-1:])

    print("5. Favourites")
    K.ANSWERS[:] = [1]                                   # which link? → second
    call("action=fav_add&type=tv&group=News&name=News+One")
    K.ANSWERS[:] = []
    call("action=fav_add&type=radio&group=Music&name=Radio+Rock")
    favs = call("action=favorites")
    check(labels(favs) == ["News One", "Radio Rock"], "two favourites")
    rock_url = "http://127.0.0.1:%d/rock.mp3" % port
    call("action=fav_move&offset=-1&url=" + rock_url)
    check(labels(call("action=favorites")) == ["Radio Rock", "News One"], "moved up")
    call("action=fav_remove&url=" + rock_url)
    check(labels(call("action=favorites")) == ["News One"], "removed")

    print("6. Search")
    K.ANSWERS[:] = ["radio"]
    call("action=search_ask", handle=-1)
    update = [v for k, v in K.LOG if k == "builtin"][-1]
    check("q=radio" in update and "replace" not in update, "opens the results with the query: %s" % update)
    K.ANSWERS[:] = ["radio"]
    check("Radio Rock" in labels(call("action=search")), "old address: asks and lists at once")
    found = call("action=search&q=radio")
    # (online, the free Italian stations from the first start match "radio" too)
    check(labels(found)[-2:] == ["Radio Rock", "Radio Pop"] and "News One" not in labels(found),
          "found the test radios (%d results)" % len(found))

    print("7. Playlists menu and delete")
    pls = call("action=playlists")
    check(labels(pls)[-3:] == ["[B]+ Add M3U playlist (web address)[/B]", "[B]+ Add M3U playlist (file)[/B]",
                               "[B]+ Add free radio stations by country[/B]"], "add entries listed")
    my_id = [i[0] for i in pls if i[1] == "My list"][0].split("id=")[1]
    K.ANSWERS[:] = [True]
    call("action=pl_delete&id=" + my_id)
    check("My list" not in labels(call("action=playlists")), "playlist deleted")
    check(labels(call("action=favorites")) == ["News One"], "favourites stay after delete")

    print("8. Errors are friendly")
    K.ANSWERS[:] = ["http://127.0.0.1:9/nothing.m3u", "Broken", 0]
    call("action=pl_add_url")
    oks = [v for k, v in K.LOG if k == "ok"]
    check(oks and oks[-1].startswith("Could not load the playlist"), "error dialog shown")
    check("Broken" not in labels(call("action=playlists")), "failed playlist not kept")

    print("9. Review fixes (1.0.1)")
    from tvsplayer import net, store  # noqa: E402
    referer = "https://site.example/page?token=a&expires=b"
    text = "#EXTM3U\n#EXTINF:-1,Protected\n#EXTVLCOPT:http-referrer=%s\nhttp://h/p.m3u8\n" % referer
    url = m3u.parse(text, "G")[0]["url"]
    check(net._split_kodi_url(url)[1].get("Referer") == referer, "Referer with & survives: %s" % url)

    latin = os.path.join(WWW, "latin1.m3u")
    with open(latin, "wb") as f:
        f.write(u"#EXTM3U\n#EXTINF:-1 group-title=\"Città\",Caffè TV\nhttp://h/c.m3u8\n"
                u"#EXTINF:-1 group-title=\"Città\",Caffè TV\nhttp://h/c2.m3u8\n".encode("latin-1"))
    K.ANSWERS[:] = [latin, "Latin", 0]
    call("action=pl_add_file")
    names = labels(call("action=channels&type=tv&group=" + u"Città"))
    check(names == [u"Caffè TV"], "Latin-1 file keeps accents: %s" % names)

    s = store.Store(K.PROFILE)
    s.add_favorite({"name": "Keep", "logo": "", "group": "G", "url": "http://k", "type": "tv"})
    leftovers = [n for n in os.listdir(K.PROFILE) if n.endswith(".tmp")]
    check(any(f["name"] == "Keep" for f in s.favorites()) and not leftovers, "safe save, no temp files left")

    original, original_poor = net.is_reachable, net.is_poor_connection
    net.is_reachable = lambda u, timeout=4: False      # every link too slow / not answering
    net.is_poor_connection = lambda: False
    try:
        K.RESOLVED[:] = []
        call(u"action=play&type=tv&group=Città&name=Caffè+TV")   # 2 links
        check(K.RESOLVED and K.RESOLVED[-1][0], "slow links: Kodi still tries the first one")

        print("10. Poor connection (1.1.0)")
        net.is_poor_connection = lambda: True
        call(u"action=play&type=tv&group=Città&name=Caffè+TV")
        notes = [v for k, v in K.LOG if k == "notify"]
        check(notes and notes[-1].startswith("Poor internet connection"), "says so: %s" % notes[-1:])
    finally:
        net.is_reachable, net.is_poor_connection = original, original_poor
    check(net.is_poor_connection() is False, "real check on this PC's internet: not poor")

    print("11. About: TVS Player Pro QR code (1.2.0)")
    del K.LOG[:]
    call("action=about")
    shows = [v for k, v in K.LOG if k == "builtin" and v.startswith("ShowPicture(")]
    check(bool(shows) and shows[0].endswith("pro_qr.png)") and os.path.exists(shows[0][12:-1]),
          "QR picture shown: %s" % shows[:1])

    print("\n%s" % ("ALL TESTS PASSED" if not check.failed else "%d TEST(S) FAILED" % check.failed))
    shutil.rmtree(K.PROFILE, ignore_errors=True)
    shutil.rmtree(WWW, ignore_errors=True)
    sys.exit(1 if check.failed else 0)


if __name__ == "__main__":
    main()

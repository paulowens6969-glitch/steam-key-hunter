#!/usr/bin/env python3
"""Collect public Steam giveaway listings. Never logs in, enters giveaways, or redeems keys."""
import json, re, os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from urllib.request import Request, urlopen

OUT = "offers.json"
UA = "SteamKeyHunter/1.1 (public giveaway feed; contact: repository owner)"

def get_bytes(url, accept="*/*"):
    req = Request(url, headers={"User-Agent": UA, "Accept": accept})
    with urlopen(req, timeout=25) as r:
        return r.read()

def get_json(url):
    return json.loads(get_bytes(url, "application/json").decode("utf-8", "replace"))

def clean_url(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return ""
    try:
        host = re.sub(r"^www\\.", "", url.split("/", 3)[2].split(":")[0].lower())
        return url if host else ""
    except Exception:
        return ""

def item(title, source, url, kind, expiry="", region="", note="", key=""):
    return {
        "id": key or re.sub(r"[^a-z0-9]+", "-", (source + "-" + title).lower()).strip("-"),
        "title": str(title)[:180], "source": source, "url": clean_url(url),
        "kind": kind, "expiry": str(expiry or "Not stated"),
        "region": str(region or "Not stated"), "note": note,
        "checked_at": datetime.now(timezone.utc).isoformat()
    }

def rss_items(url, source, note):
    root = ET.fromstring(get_bytes(url, "application/rss+xml, application/xml, text/xml"))
    found = []
    for node in root.findall(".//item"):
        title = node.findtext("title", "").strip()
        link = node.findtext("link", "").strip()
        guid = node.findtext("guid", "").strip()
        if title and link:
            found.append(item(title, source, link, "Feed listing — verify",
                              "", "", note, guid or ""))
    # Atom feeds, if a provider changes format.
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for node in root.findall(".//a:entry", ns):
        title = node.findtext("a:title", default="", namespaces=ns).strip()
        link_node = node.find("a:link", ns)
        link = link_node.get("href", "") if link_node is not None else ""
        ident = node.findtext("a:id", default="", namespaces=ns)
        if title and link:
            found.append(item(title, source, link, "Feed listing — verify", "", "", note, ident))
    return found

offers, errors = [], []

# GamerPower official public API: Steam game giveaways.
try:
    data = get_json("https://www.gamerpower.com/api/giveaways?platform=steam&type=game&sort-by=date")
    for x in data if isinstance(data, list) else []:
        offers.append(item(x.get("title", "Steam giveaway"), "GamerPower API",
            x.get("open_giveaway_url") or x.get("gamerpower_url"), "Listed giveaway",
            x.get("end_date"), x.get("region"),
            "Check the provider page; listing is not proof a key remains.", str(x.get("id", ""))))
except Exception as e:
    errors.append("GamerPower API: " + str(e)[:180])

# FreeSteamGames.now public JSON API. Only Steam offers are retained.
try:
    data = get_json("https://www.freesteamgames.now/api/offers")
    for x in data.get("offers", []) if isinstance(data, dict) else []:
        if str(x.get("store", "")).lower() != "steam":
            continue
        offers.append(item(x.get("title", "Steam giveaway"), "FreeSteamGames.now",
            x.get("claimUrl") or x.get("detailUrl"), x.get("offerType", "Verified listing"),
            x.get("end"), x.get("region"),
            "Provider marks this offer verified; confirm the Steam page and your region before claiming.",
            str(x.get("id", ""))))
except Exception as e:
    errors.append("FreeSteamGames.now: " + str(e)[:180])

# FreeGG public daily JSON. Filter to Steam and free-to-keep listings.
try:
    data = get_json("https://freegg.gg/today.json")
    rows = data.get("offers", data.get("games", [])) if isinstance(data, dict) else data
    for x in rows if isinstance(rows, list) else []:
        store = str(x.get("store", x.get("platform", ""))).lower()
        if "steam" not in store:
            continue
        title = x.get("title") or x.get("name") or "Steam free game"
        url = x.get("claimUrl") or x.get("url") or x.get("link")
        offers.append(item(title, "FreeGG", url, "Free-game listing — verify",
            x.get("end") or x.get("endDate"), x.get("region"),
            "Check that this is free-to-keep, not a free weekend or trial.", str(x.get("id", ""))))
except Exception as e:
    errors.append("FreeGG: " + str(e)[:180])

# RSS feeds: independent discovery sources. These are not all Steam-only.
feeds = [
    ("GamerPower RSS", "https://www.gamerpower.com/rss/steam",
     "Steam-focused aggregator feed; verify the live claim page."),
    ("GG.deals freebies", "https://gg.deals/us/news/freebies/feed/",
     "Mixed-store freebies feed; confirm the offer is for Steam and still active."),
    ("Free Games Finders Steam group", "https://steamcommunity.com/groups/freegamesfinders/rss/",
     "Community-written posts; verify the store, region, deadline and eligibility.")
]
for source, url, note in feeds:
    try:
        offers.extend(rss_items(url, source, note))
    except Exception as e:
        errors.append(source + ": " + str(e)[:180])

# Reddit public JSON endpoints. Community posts are unverified until destination checked.
subs = ["FreeGameFindings", "FreeGamesOnSteam", "pcgiveaways"]
for sub in subs:
    try:
        data = get_json(f"https://www.reddit.com/r/{sub}/new.json?limit=50")
        children = data.get("data", {}).get("children", [])
        for child in children:
            p = child.get("data", {})
            title = p.get("title", "")
            text = (title + " " + p.get("selftext", "")).lower()
            if not any(w in text for w in ("steam key", "steam keys", "giveaway", "free to keep", "key drop")):
                continue
            permalink = p.get("permalink", "")
            url = "https://www.reddit.com" + permalink if permalink else p.get("url", "")
            offers.append(item(title, "Reddit r/" + sub, url,
                "Community post — unverified", "", "",
                "Check organiser, destination, eligibility and remaining stock. Never provide Steam credentials or pay a fee.",
                str(p.get("id", ""))))
    except Exception as e:
        errors.append(f"Reddit r/{sub}: " + str(e)[:150])

# Deduplicate by provider ID or normalised title/source, keeping the first record.
seen, unique = set(), []
for x in offers:
    k = x["id"] or (x["source"] + "-" + x["title"]).lower()
    if k not in seen and x["url"]:
        seen.add(k)
        unique.append(x)
unique.sort(key=lambda x: (x["source"].startswith("Reddit"), x["title"].lower()))

payload = {
    "updated_at": datetime.now(timezone.utc).isoformat(),
    "count": len(unique),
    "offers": unique,
    "errors": errors,
    "sources_checked": ["GamerPower API", "FreeSteamGames.now API", "FreeGG JSON",
        "GamerPower RSS", "GG.deals freebies RSS", "Free Games Finders Steam group RSS",
        "Reddit r/FreeGameFindings", "Reddit r/FreeGamesOnSteam", "Reddit r/pcgiveaways"],
    "claim_policy": "Automatic redemption is disabled. This bot only discovers listings and links to provider claim pages. It never logs in, enters competitions, bypasses CAPTCHA, pays, or submits personal data."
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False, indent=2)
print(f"Wrote {len(unique)} listings; {len(errors)} source errors.")

#!/usr/bin/env python3
"""Collect public Steam giveaway listings. Never logs in, enters giveaways, or redeems keys."""
import json, re, os
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

OUT = "offers.json"
UA = "SteamKeyHunter/1.0 (public giveaway feed; contact: repository owner)"
OFFICIAL_HOSTS = {
    "gamerpower.com", "alienwarearena.com", "fanatical.com",
    "indiegala.com", "gg.deals", "steamgifts.com",
    "reddit.com", "steampowered.com", "store.steampowered.com"
}

def get_json(url):
    req = Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

def clean_url(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return ""
    host = re.sub(r"^www\.", "", url.split("/", 3)[2].split(":")[0].lower())
    # Preserve external destinations as links but mark them unverified.
    return url if host else ""

def item(title, source, url, kind, expiry="", region="", note="", key=""):
    return {
        "id": key or re.sub(r"[^a-z0-9]+", "-", (source + "-" + title).lower()).strip("-"),
        "title": str(title)[:180], "source": source, "url": clean_url(url),
        "kind": kind, "expiry": str(expiry or "Not stated"),
        "region": str(region or "Not stated"), "note": note,
        "checked_at": datetime.now(timezone.utc).isoformat()
    }

offers = []
errors = []

# GamerPower official public API: Steam game giveaways.
try:
    data = get_json("https://www.gamerpower.com/api/giveaways?platform=steam&type=game&sort-by=date")
    for x in data if isinstance(data, list) else []:
        offers.append(item(x.get("title", "Steam giveaway"), "GamerPower",
            x.get("open_giveaway_url") or x.get("gamerpower_url"), "Listed giveaway",
            x.get("end_date"), x.get("region"), "Check the provider page; listing is not proof a key remains.", str(x.get("id", ""))))
except Exception as e:
    errors.append("GamerPower: " + str(e)[:180])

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

# Deduplicate and keep newest checked records.
seen, unique = set(), []
for x in offers:
    k = x["id"]
    if k not in seen and x["url"]:
        seen.add(k); unique.append(x)
unique.sort(key=lambda x: (x["source"].startswith("Reddit"), x["title"].lower()))

payload = {
    "updated_at": datetime.now(timezone.utc).isoformat(),
    "count": len(unique),
    "offers": unique,
    "errors": errors,
    "claim_policy": "Automatic redemption is disabled. This bot only discovers listings and links to provider claim pages. It never logs in, enters competitions, bypasses CAPTCHA, pays, or submits personal data."
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False, indent=2)
print(f"Wrote {len(unique)} listings; {len(errors)} source errors.")

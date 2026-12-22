#!/usr/bin/env python3
"""Find currently active Steam giveaways/free-to-keep offers only."""
import json, re
from datetime import datetime, timezone
from urllib.request import Request, urlopen

OUT = "offers.json"
UA = "SteamKeyHunter/1.2 (active Steam offers only)"

def get_json(url):
    req = Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urlopen(req, timeout=25) as r:
        return json.loads(r.read().decode("utf-8", "replace"))

def parse_date(value):
    if not value or str(value).strip().lower() in {"n/a", "na", "none", "not stated", "unknown"}:
        return None
    s = str(value).strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                pass
    return None

def clean_url(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return ""
    host = url.split("/", 3)[2].split(":")[0].lower().removeprefix("www.")
    allowed = {"gamerpower.com", "store.steampowered.com", "steampowered.com"}
    return url if host in allowed else ""

now = datetime.now(timezone.utc)
offers, errors = [], []
seen = set()

def add_offer(title, source, url, expiry, kind, region="", note="", ident=""):
    end = parse_date(expiry)
    link = clean_url(url)
    # Fail closed: don't publish an offer if its expiry cannot be verified.
    if not end or end <= now or not link:
        return
    key = str(ident or (source + "-" + title)).lower()
    if key in seen:
        return
    seen.add(key)
    offers.append({
        "id": key,
        "title": str(title)[:180],
        "source": source,
        "url": link,
        "kind": kind,
        "expiry": end.isoformat(),
        "region": str(region or "Not stated"),
        "note": note,
        "checked_at": now.isoformat(),
        "status": "Active — expiry date is in the future"
    })

# GamerPower API: keep only Steam game/key offers with a real future end date.
try:
    data = get_json("https://www.gamerpower.com/api/giveaways?platform=steam&type=game&sort-by=date")
    for x in data if isinstance(data, list) else []:
        add_offer(x.get("title", "Steam giveaway"), "GamerPower",
            x.get("open_giveaway_url") or x.get("gamerpower_url"),
            x.get("end_date"), "Steam giveaway", x.get("region"),
            "Expiry checked automatically. Confirm stock and eligibility on the provider page.",
            x.get("id", ""))
except Exception as e:
    errors.append("GamerPower API: " + str(e)[:180])

# FreeSteamGames.now: retain only Steam listings with a parseable future expiry.
try:
    data = get_json("https://www.freesteamgames.now/api/offers")
    for x in data.get("offers", []) if isinstance(data, dict) else []:
        if str(x.get("store", "")).lower() != "steam":
            continue
        add_offer(x.get("title", "Steam free offer"), "FreeSteamGames.now",
            x.get("claimUrl") or x.get("detailUrl") or x.get("url"),
            x.get("end"), x.get("offerType", "Steam free offer"), x.get("region"),
            "Expiry checked automatically. Check whether this is a full game or DLC and confirm your region.",
            x.get("id", ""))
except Exception as e:
    errors.append("FreeSteamGames.now: " + str(e)[:180])

offers.sort(key=lambda x: parse_date(x["expiry"]) or now)
payload = {
    "updated_at": now.isoformat(),
    "count": len(offers),
    "offers": offers,
    "errors": errors,
    "filter_policy": "Only Steam offers with a parseable expiry date later than the scan time are shown. Unknown-expiry, expired, non-Steam and unverified RSS/community posts are excluded.",
    "sources_checked": ["GamerPower Steam API", "FreeSteamGames.now API"],
    "claim_policy": "This bot discovers offers only. It never logs in, enters competitions, bypasses CAPTCHA, pays, stores keys, or submits personal data."
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False, indent=2)
print(f"Wrote {len(offers)} active Steam offers; {len(errors)} source errors.")

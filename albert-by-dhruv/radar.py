"""Albert review radar (unsolicited concept by Dhruv Paleja).
Pulls the public App Store review feed, tags themes, writes radar.json.
Run daily in CI; swap the regex tagger for a Claude call to get finer labels."""
import json, re, collections, datetime, urllib.request
APP = 1057771088  # Albert: Budgeting and Banking
NEG = {
 "Hard to cancel": r"cancel|unsubscrib|deactivat|close (my|the) account|delete (my|the) account",
 "Charged without knowing": r"never (signed|agreed|knew)|didn.?t know|unaware|without (my )?(permission|consent)|tricked|kept? (charging|taking)|still (charg|tak|draft)|charged me",
 "Price jump": r"increas|went up|price|8\.49|39\.99|\$40",
 "Refund refused": r"refund",
 "Support / AI, no human": r"support|customer service|\bbot\b|\bai\b|human|agent|respond",
 "Linking failed": r"connect|link(ing)? (my )?(bank|account)|plaid|verify|verification",
 "Advance / cash": r"advance|borrow|loan|instant",
}
POS = {"Advance helped": r"advance|borrow|cash|instant", "Budgeting/saving": r"budget|sav|track",
       "Genius/AI helpful": r"genius|assistant|\bai\b", "Easy to use": r"easy|simple|user.?friendly"}
rows = []
for p in range(1, 11):
    u = f"https://itunes.apple.com/us/rss/customerreviews/page={p}/id={APP}/sortby=mostrecent/json"
    feed = json.load(urllib.request.urlopen(u, timeout=30)).get("feed", {})
    for e in feed.get("entry", []):
        if "im:rating" not in e: continue
        s = int(e["im:rating"]["label"]); t = (e["title"]["label"] + " " + e["content"]["label"]).lower()
        rows.append({"stars": s, "date": e["updated"]["label"][:10], "title": e["title"]["label"],
                     "text": e["content"]["label"][:600], "ver": e["im:version"]["label"],
                     "themes": [k for k, v in (NEG if s <= 2 else POS).items() if re.search(v, t)]})
wk = collections.defaultdict(lambda: [0, 0])
for r in rows:
    d = datetime.date.fromisoformat(r["date"]); k = (d - datetime.timedelta(days=d.weekday())).isoformat()
    wk[k][0 if r["stars"] <= 2 else 1] += 1
json.dump({"reviews": rows, "weekly": sorted(wk.items())}, open("radar.json", "w"))
print(len(rows), collections.Counter(t for r in rows if r["stars"] <= 2 for t in r["themes"]).most_common())

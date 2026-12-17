"""MOGO Stickers calendar and milestone adapter (explicitly opted in).
Only public JSON-LD and factual reward rows; never use private endpoints or images.
"""
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from lxml import html
import event_engine as engine

ORIGIN = "https://mogostickers.com"
CALENDAR = ORIGIN + "/monopoly-go/events"
AGENT = "GOTrackerBot"
UTC = timezone.utc
MON = {m.lower(): i for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
CLOCK = r"(\d{1,2}):(\d{2})\s*(AM|PM)"
MAX_BYTES = 5_000_000
SLUG = re.compile(r"/monopoly-go/events/[a-z0-9-]+$")
FLASH = {"Builder Bash", "Builders Bash", "High Roller", "Cash Boost",
         "Mega Heist", "Sticker Boom", "Rent Frenzy", "Free Parking",
         "Lucky Chance", "Wheel Boost", "Roll Match", "Board Rush",
         "Landmark Rush", "Cash Grab", "Golden Blitz"}


def stamp(d):
    return d.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def utc(s):
    if not isinstance(s, str):
        raise ValueError("Missing UTC date")
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError("Missing timezone")
    return d.astimezone(UTC)


def number(s):
    s = str(s).strip()
    if not re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d+", s):
        raise ValueError("Invalid number")
    n = int(s.replace(",", ""))
    if n > 10**12:
        raise ValueError("Number too large")
    return n


def cls(node, name):
    return node.xpath(".//*[contains(concat(' ',normalize-space(@class),' '), ' " + name + " ')]")


def only(seq):
    if len(seq) != 1:
        raise ValueError("Expected one element")
    return seq[0]


def txt(node):
    return " ".join(" ".join(node.itertext()).split())


def ld(root, typ):
    result = []
    for element in root.xpath('//script[@type="application/ld+json"]'):
        try:
            obj = json.loads(element.text or "")
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("@type") == typ:
            result.append(obj)
    return only(result)


def safe_url(url):
    p = urlsplit(url)
    if p.scheme != "https" or p.netloc != "mogostickers.com" or p.query or p.fragment:
        raise ValueError("Unexpected source URL")
    if p.path not in ("/robots.txt", "/monopoly-go/events") and not SLUG.fullmatch(p.path):
        raise ValueError("Unexpected source path")
    return url


class Client:
    def __init__(self):
        import requests
        from protego import Protego
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": AGENT, "Accept": "text/html,text/plain"})
        self.last = 0.0
        self.delay = 5.0
        self.rules = None
        raw = self.get(ORIGIN + "/robots.txt", robots=True).decode("utf-8-sig")
        if "user-agent:" not in raw.lower():
            raise ValueError("robots.txt not verified")
        self.rules = Protego.parse(raw)
        rate = self.rules.request_rate(AGENT)
        self.delay = max(self.delay, self.rules.crawl_delay(AGENT) or 0,
                         rate.seconds / rate.requests if rate and rate.requests else 0)
        if self.delay > 30:
            raise ValueError("Source crawl rate too restrictive")

    def get(self, url, robots=False):
        safe_url(url)
        if not robots and (self.rules is None or not self.rules.can_fetch(url, AGENT)):
            raise ValueError("robots.txt disallows URL")
        time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
        self.last = time.monotonic()
        # Do not follow redirects, retry errors or bypass bot mitigation.
        with self.session.get(url, timeout=(10, 25), stream=True, allow_redirects=False) as r:
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            content = bytearray()
            for chunk in r.iter_content(65536):
                content.extend(chunk)
                if len(content) > MAX_BYTES:
                    raise ValueError("Response exceeds limit")
            return bytes(content)


def category(badge, name):
    if badge == "Event":
        return "main"
    if badge in ("Tycoon Class", "Tournament"):
        return "tournament"
    if badge == "Partner Event":
        return "partner"
    if badge == "Tycoon Racers":
        return "race"
    if badge in FLASH or name in FLASH:
        return "flash"
    return "other"


def clock(text):
    m = re.search(CLOCK, text)
    if not m or not 1 <= int(m[1]) <= 12 or int(m[2]) > 59:
        raise ValueError("Bad clock")
    return int(m[1]) % 12 + (12 if m[3] == "PM" else 0), int(m[2])


def md(text):
    m = re.search(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+(\d{1,2})\b", text)
    return (MON[m[1].lower()], int(m[2])) if m else None


def end_time(range_text, start, offset=0):
    # Work in the independently verified calendar offset, then convert to UTC.
    delta = timedelta(minutes=offset)
    start = start + delta
    parts = range_text.split(" to ")
    if len(parts) != 2:
        raise ValueError("Missing time range")
    a, b = parts
    if clock(a) != (start.hour, start.minute) or md(a) not in (None, (start.month, start.day)):
        raise ValueError("Calendar clock inconsistent with confirmed offset")
    h, m = clock(b)
    explicit = md(b)
    if explicit:
        choices = []
        for year in (start.year, start.year + 1):
            try:
                dt = datetime(year, *explicit, h, m, tzinfo=UTC)
            except ValueError:
                continue
            if start < dt <= start + timedelta(days=31):
                choices.append(dt)
        return only(choices) - delta
    end = start.replace(hour=h, minute=m, second=0, microsecond=0)
    return (end + timedelta(days=1) if end <= start else end) - delta


def duration(card):
    m = re.search(r"\b(\d+)\s*([mh])\s+timer\b", txt(card))
    return int(m[1]) * (60 if m[2] == "h" else 1) if m else None


def calendar(data):
    root = html.fromstring(data)
    raw = ld(root, "ItemList")["itemListElement"]
    entries = [(x["name"], utc(x["startDate"])) for x in raw]
    result = []
    seen = set()
    prepared = []
    offsets = set(range(-12*60, 14*60+1))
    anchored = 0
    cards = cls(root, "event-card") + cls(root, "ev-card-body")
    if not cards or len(cards) > 500:
        raise ValueError("Calendar layout not recognized")
    for card in cards:
        live = bool(cls(card, "event-name"))
        h = only(cls(card, "event-name" if live else "ev-card-name"))
        link = only(h.xpath(".//a[@href]"))
        source = safe_url(urljoin(ORIGIN, link.get("href")))
        if source in seen:
            continue
        name = txt(link)
        badge = txt(cls(card, "event-badge" if live else "ev-type-badge")[0])
        times = txt(only(cls(card, "event-time" if live else "ev-time-range")))
        candidates = [s for n, s in entries if n == f"{name} ({badge})"]
        # The URL provides the event's published date (UTC) and sometimes an exact UTC clock.
        slug = urlsplit(source).path
        d = re.search(r"-(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)-(\d{1,2})-(20\d{2})(?:-(\d{2})-(\d{2})-utc)?$", slug)
        if not d:
            raise ValueError("Unknown event URL date")
        candidates = [s for s in candidates if (s.year, s.month, s.day) == (int(d[3]), MON[d[1]], int(d[2]))]
        day = datetime(int(d[3]), MON[d[1]], int(d[2]), tzinfo=UTC)
        if d[4]:
            explicit = day.replace(hour=int(d[4]), minute=int(d[5]))
            if candidates and explicit not in candidates:
                raise ValueError("JSON-LD and URL disagree")
            candidates = [explicit]
        start = only(candidates) if candidates else None
        first = times.split(" to ")[0]
        if start is not None:
            wall_clock = clock(first)
            wall_date = md(first)
            offsets = {o for o in offsets if
                       ((start + timedelta(minutes=o)).hour, (start + timedelta(minutes=o)).minute)==wall_clock
                       and (wall_date is None or ((start+timedelta(minutes=o)).month,
                                                (start+timedelta(minutes=o)).day)==wall_date)}
            anchored += 1
        prepared.append((source, name, badge, times, day, start, duration(card)))
        seen.add(source)
    if not anchored or len(offsets) != 1:
        raise ValueError("Calendar timezone ambiguous or changes within schedule")
    offset = offsets.pop()
    for source, name, badge, times, day, start, length in prepared:
        if start is None:
            h, minute = clock(times.split(" to ")[0])
            total = (h*60+minute-offset) % 1440
            start = day.replace(hour=total//60, minute=total%60)
        end = end_time(times, start, offset)
        result.append(dict(id=source.rsplit("/", 1)[-1], name=name, type=category(badge, name),
                           start=stamp(start), end=stamp(end), source=source,
                           durationMinutes=length))
    if not result:
        raise ValueError("No matching events")
    return sorted(result, key=lambda e: (e["start"], e["id"]))


def reward(row):
    reward_node = only(cls(row, "ep-row-reward"))
    image = only(reward_node.xpath(".//img[@alt]"))
    kind = image.get("alt").strip()
    label = txt(reward_node)
    q = re.fullmatch(r"x\s*([\d,]+)", label, re.I)
    amount = number(q[1]) if q else None
    if kind.casefold() == "dice":
        if amount is None:
            raise ValueError("Missing dice amount")
        return f"Кубики ×{amount}", amount, 0
    if re.search(r"flags|tokens|partner token|compass|pickaxe|hammer|shovel|peg-e", kind, re.I) and amount is not None:
        display = "Флаги" if "flag" in kind.lower() else "Жетоны"
        return f"{display} ×{amount}", 0, amount
    if kind.casefold() == "cash":
        return "Деньги", 0, 0
    if "sticker pack" in kind.casefold():
        return "Набор наклеек " + label, 0, 0
    return (kind + (" · " + label if label and label != kind else ""))[:180], 0, None


def detail(data, e):
    root = html.fromstring(data)
    meta = ld(root, "Event")
    if safe_url(meta["url"]) != e["source"] or meta["name"] != "Monopoly GO " + e["name"]:
        raise ValueError("Detail identity mismatch")
    if utc(meta["startDate"]) != utc(e["start"]) or utc(meta["endDate"]) != utc(e["end"]):
        raise ValueError("Detail schedule mismatch")
    rows = cls(root, "ep-row")
    if not rows:
        return None
    stats = {}
    for stat in cls(root, "ep-stat"):
        label = stat.xpath("./span")
        value = stat.xpath("./strong")
        if len(label) == len(value) == 1:
            stats[txt(label[0])] = txt(value[0])
    count = number(stats["Milestones"])
    if count != len(rows) or not 1 <= count <= 500:
        raise ValueError("Incomplete milestone list")
    levels = []
    for i, row in enumerate(rows, 1):
        if number(txt(only(cls(row, "ep-row-n")))) != i:
            raise ValueError("Non-contiguous milestones")
        goal = number(txt(only(only(cls(row, "ep-row-pts")).xpath("./strong"))))
        name, dice, tokens = reward(row)
        levels.append(dict(level=i, goal=goal, reward=name, dice=dice, tokens=tokens))
    if sum(l["goal"] for l in levels) != number(stats["Points to finish"]):
        raise ValueError("Milestone points sum mismatch")
    if sum(l["dice"] for l in levels) != number(stats["Dice in rewards"]):
        raise ValueError("Dice sum mismatch")
    return dict(id="mogo:" + e["id"], name=e["name"], type=e["type"],
                start=e["start"], end=e["end"], levels=levels,
                totalLevels=count, complete=True, source=e["source"])



STATE = Path("mogo-sync.json")
INTERVAL = timedelta(hours=24)


def due(state, now):
    last = state.get("lastAttemptAt")
    return not last or now >= utc(last) + INTERVAL


def sync_times(base, calendar_rows):
    """Update published times for matching MOGO IDs, retaining rewards and IDs."""
    by_id = {"mogo:" + row["id"]: row for row in calendar_rows}
    events = []
    for event in base["events"]:
        row = by_id.get(event["id"])
        if row and all(event.get(k) == row.get(k) for k in ("source", "name", "type")):
            event = {**event, "start": row["start"], "end": row["end"]}
        events.append(event)
    return engine.validate({**base, "events": events})


def read_state():
    return json.loads(STATE.read_text()) if STATE.exists() else {}


def report_status(status):
    report_path = Path("source-status.json")
    report = json.loads(report_path.read_text()) if report_path.exists() else {}
    report.setdefault("sources", {})["MOGO"] = status
    engine.atomic(report_path, report)
    print(json.dumps(status, ensure_ascii=False))
    if status["status"] == "error":
        print("::warning::MOGO source unavailable; last valid data preserved")


def reserve(now=None):
    """Reserve one collection window before any HTTP request; commit state first."""
    now = now or datetime.now(UTC)
    state = read_state()
    if os.getenv("MOGO_ALLOWED", "true").strip().lower() != "true":
        report_status({"status": "disabled"})
        return ""
    if not due(state, now):
        status = dict(state.get("result") or {"status": "error", "message": "Previous daily run interrupted"})
        if status["status"] == "checking":
            status = {"status": "error", "message": "Previous daily run interrupted"}
        status.update(lastAttemptAt=state["lastAttemptAt"],
                      nextAttemptAt=stamp(utc(state["lastAttemptAt"]) + INTERVAL))
        if state.get("lastSuccessAt"):
            status["checkedAt"] = state["lastSuccessAt"]
        report_status(status)
        return ""
    token = stamp(now)
    engine.atomic(STATE, {**state, "lastAttemptAt": token, "result": {"status": "checking"}})
    report_status({"status": "checking", "lastAttemptAt": token, "nextAttemptAt": stamp(now + INTERVAL)})
    return token


def collect(token):
    state = read_state()
    if not token or state.get("lastAttemptAt") != token or state.get("result", {}).get("status") != "checking":
        raise RuntimeError("Daily source collection must be reserved first")
    if os.getenv("MOGO_ALLOWED", "true").strip().lower() != "true":
        report_status({"status": "disabled"})
        return
    if not timedelta(0) <= datetime.now(UTC) - utc(token) < timedelta(minutes=30):
        raise RuntimeError("Expired daily source reservation")
    try:
        client = Client()
        rows = calendar(client.get(CALENDAR))
        schedule_path = Path("mogo-schedule.json")
        old = json.loads(schedule_path.read_text())
        previous = {e["id"]: e for e in old.get("events", [])}
        for e in rows:
            if e["durationMinutes"] is None and e["id"] in previous:
                e["durationMinutes"] = previous[e["id"]].get("durationMinutes")
        engine.atomic(schedule_path, {"updatedAt": stamp(datetime.now(UTC)), "events": rows})
        path = Path("events.json")
        base = engine.validate(json.loads(path.read_text()))
        merged = sync_times(base, rows)
        now = datetime.now(UTC)
        candidates = [e for e in rows if e["type"] in ("main", "tournament") and
                      utc(e["end"]) > now and utc(e["start"]) < now + timedelta(hours=48)]
        warnings = []
        imported = 0
        for e in candidates[:8]:
            # Full tables cannot be shortened or silently replaced by conflicting data.
            try:
                result = detail(client.get(e["source"]), e)
                if result:
                    merged = engine.merge(merged, {"events": [result]})
                    imported += 1
                else:
                    warnings.append(e["id"] + ": rewards not published")
            except RuntimeError as exc:
                warnings.append(e["id"] + ": " + str(exc))
                break
            except (ValueError, KeyError) as exc:
                warnings.append(e["id"] + ": " + str(exc)[:100])
        if merged != base:
            merged["updatedAt"] = stamp(now)
            engine.atomic(path, merged)
        status = {"status": "schedule" if not warnings else "partial",
                  "checkedAt": stamp(now),
                  "rows": len(rows), "rewardTables": imported, "warnings": warnings}
    except Exception as exc:
        status = {"status": "error", "message": str(exc)[:250]}

    if status["status"] in ("schedule", "partial"):
        state["lastSuccessAt"] = status["checkedAt"]
    elif state.get("lastSuccessAt"):
        status["checkedAt"] = state["lastSuccessAt"]
    status.update(lastAttemptAt=token, nextAttemptAt=stamp(utc(token) + INTERVAL))
    state["result"] = status
    engine.atomic(STATE, state)
    report_status(status)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--reserve", action="store_true")
    parser.add_argument("--collect", metavar="TOKEN")
    args = parser.parse_args()
    if args.reserve:
        token = reserve()
        if os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                output.write("token=" + token + "\n")
    elif args.collect:
        collect(args.collect)
    else:
        parser.error("Use --reserve and --collect only through the daily workflow")

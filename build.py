#!/usr/bin/env python3
"""Build Louie .ics feeds from the artifact's `entries` collection.

Usage: python3 build.py entries.json outdir
entries.json: list of {"id":..., "data":{...}} (as db_list returns) or {"docs":[...]}.
Writes louie.ics (shared), rasmus.ics and christina.ics (shared + personal reminders).
Mirrors the rules in the "Louies veckor" page (renderFeed / giveDeadlines).
"""
import hashlib, json, re, sys
from datetime import date, datetime, timedelta, timezone

NAME = {"R": "Rasmus", "C": "Christina"}
OTHER = {"R": "C", "C": "R"}
T = {
    "morning": ("am", 0, "lämnar Louie", ("06:45", "08:30")),
    "afternoon": ("pm", 0, "hämtar Louie", ("15:30", "17:30")),
    "offerdag": ("dag", 0, "har Louie dagistid", ("08:30", "15:30")),
    "offerday": ("day", 0, "har Louie hela dygnet", None),
    "needmorning": ("am", 1, "lämnar Louie", ("06:45", "08:30")),
    "needafternoon": ("pm", 1, "hämtar Louie", ("15:30", "17:30")),
    "needdag": ("dag", 1, "har Louie dagistid", ("08:30", "15:30")),
    "needday": ("day", 1, "har Louie hela dygnet", None),
    "evening": ("eve", 0, "har Louie kväll och natt", ("17:30", "06:45")),
    "needevening": ("eve", 1, "har Louie kväll och natt", ("17:30", "06:45")),
}
PT = {"am": ("06:45", "08:30"), "dag": ("08:30", "15:30"), "pm": ("15:30", "17:30"), "eve": ("17:30", "06:45")}
MONTHS = ["januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober", "november", "december"]
WD = ["mån", "tis", "ons", "tor", "fre", "lör", "sön"]
HM = re.compile(r"^\d\d:\d\d$")
DT = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def pd(s): return date.fromisoformat(s)
def monday(d): return d - timedelta(days=d.weekday())
def fmt(d): return f"{WD[d.weekday()]} {d.day} {MONTHS[d.month-1][:3]}"
def jul_holder(y): return "R" if y % 2 == 0 else "C"
def jul_monday(y): return monday(date(y, 12, 24))


def week_owner(mon):
    jm = jul_monday(mon.year)
    if mon == jm: return jul_holder(mon.year)
    if mon == jm + timedelta(7): return OTHER[jul_holder(mon.year)]
    iy, w, _ = mon.isocalendar()
    return jul_holder(iy - 1) if w % 2 == 1 else OTHER[jul_holder(iy - 1)]


def week_tag(mon):
    jm = jul_monday(mon.year)
    return "jul" if mon == jm else "nyår" if mon == jm + timedelta(7) else ""


def easter(y):
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4; f = (b + 8) // 25; g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30; i = c // 4; k = c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451; mo = (h + l - 7 * m + 114) // 31; da = (h + l - 7 * m + 114) % 31 + 1
    return date(y, mo, da)


def holidays(y):
    H = {}; E = easter(y)
    def sat(m, d1):
        for i in range(7):
            d = date(y, m, d1) + timedelta(i)
            if d.weekday() == 5: return d
    for d, n in [(date(y, 1, 1), "Nyårsdagen"), (date(y, 1, 6), "Trettondedag jul"), (E - timedelta(2), "Långfredag"),
                 (E - timedelta(1), "Påskafton"), (E, "Påskdagen"), (E + timedelta(1), "Annandag påsk"), (date(y, 5, 1), "Första maj"),
                 (E + timedelta(39), "Kristi himmelsfärdsdag"), (date(y, 6, 6), "Sveriges nationaldag"), (E + timedelta(49), "Pingstdagen"),
                 (sat(6, 20) - timedelta(1), "Midsommarafton"), (sat(6, 20), "Midsommardagen"), (sat(10, 31), "Alla helgons dag"),
                 (date(y, 12, 24), "Julafton"), (date(y, 12, 25), "Juldagen"), (date(y, 12, 26), "Annandag jul"), (date(y, 12, 31), "Nyårsafton")]:
        H[d] = n
    return H


def load(path):
    raw = json.load(open(path, encoding="utf-8"))
    docs = raw.get("docs", raw) if isinstance(raw, dict) else raw
    out = []
    for d in docs:
        x = d.get("data", d); i = d.get("id", "")
        if not isinstance(x, dict) or x.get("by") not in NAME or not isinstance(x.get("date"), str) or not DT.match(x["date"]): continue
        x = dict(x); x["id"] = str(i); x["d"] = pd(x["date"])
        out.append(x)
    return out


def esc(s): return str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    b = line.encode("utf-8"); out = []
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80: cut -= 1
        out.append(b[:cut].decode()); b = b[cut:]
    out.append(b.decode())
    return "\r\n ".join(out)


VTZ = """BEGIN:VTIMEZONE
TZID:Europe/Stockholm
BEGIN:DAYLIGHT
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
TZNAME:CEST
DTSTART:19700329T020000
RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU
END:DAYLIGHT
BEGIN:STANDARD
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
TZNAME:CET
DTSTART:19701025T030000
RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU
END:STANDARD
END:VTIMEZONE"""


class Cal:
    def __init__(self, name):
        self.name = name; self.ev = []

    def add(self, key, summary, d, t=None, end_d=None, alarm=None, desc=None):
        uid = hashlib.sha1(key.encode()).hexdigest()[:20] + "@louie"
        L = ["BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + STAMP, "SUMMARY:" + esc(summary)]
        if t:
            s, e = t
            ed = d + timedelta(1) if e <= s else d
            L += [f"DTSTART;TZID=Europe/Stockholm:{d:%Y%m%d}T{s.replace(':','')}00",
                  f"DTEND;TZID=Europe/Stockholm:{ed:%Y%m%d}T{e.replace(':','')}00"]
        else:
            L += [f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{(end_d or d + timedelta(1)):%Y%m%d}", "TRANSP:TRANSPARENT"]
        if desc: L.append("DESCRIPTION:" + esc(desc))
        if alarm is not None:
            L += ["BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:" + esc(summary), "TRIGGER:" + alarm, "END:VALARM"]
        L.append("END:VEVENT")
        self.ev.append(L)

    def text(self):
        L = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//louie//veckor//SV", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:" + esc(self.name), "X-WR-TIMEZONE:Europe/Stockholm", "REFRESH-INTERVAL;VALUE=DURATION:PT4H",
             "X-PUBLISHED-TTL:PT4H"] + VTZ.split("\n")
        for e in self.ev: L += e
        L.append("END:VCALENDAR")
        return "\r\n".join(fold(l) for l in L) + "\r\n"


def build(entries, today, outdir):
    start = monday(today) - timedelta(28); end = today + timedelta(400)
    lockowner = {e["d"]: e.get("holder") for e in entries if e.get("type") == "owner" and e.get("status") == "locked" and e.get("holder") in NAME}
    def day_owner(d): return lockowner.get(d) or week_owner(monday(d))

    shared = Cal("Louie")
    # who has Louie: merge consecutive days with the same owner
    d = start; run_s = d; run_o = day_owner(d)
    while d <= end:
        nd = d + timedelta(1); no = day_owner(nd) if nd <= end else None
        if no != run_o or nd > end or nd.weekday() == 0:
            mon = monday(run_s); tag = week_tag(mon)
            shared.add(f"wk|{run_s}|{run_o}", f"Louie hos {NAME[run_o]}" + (f" ({tag})" if tag else "") + f", v.{mon.isocalendar()[1]}", run_s, end_d=nd)
            run_s = nd; run_o = no
        d = nd

    seen = set()
    for e in sorted(entries, key=lambda x: (x["d"], x["id"])):
        if e.get("status") != "locked" or e["d"] < start or e["d"] > end: continue
        ty = e.get("type")
        if ty in ("sitter", "selfsit"):
            part = e.get("part")
            t = (e.get("from"), e.get("to")) if part == "we" else PT.get(part)
            if not t or not all(t) or not all(HM.match(x) for x in t): t = None
            who = "Barnvakt" + (": " + e["note"] if ty == "sitter" and e.get("note") else "") if ty == "sitter" else NAME[e["by"]] + " har Louie (i stället för barnvakt)"
            shared.add("s|" + e["id"], who, e["d"], t); continue
        if ty == "owner":
            continue  # shown through the week events
        if ty not in T: continue
        slot, need, ld, dt = T[ty]
        doer = OTHER[e["by"]] if need else e["by"]
        k = (e["d"], slot, doer)
        if k in seen: continue
        seen.add(k)
        partner = next((y for y in entries if y["d"] == e["d"] and y.get("status") == "locked" and y.get("type") in T and T[y["type"]][0] == slot and HM.match(str(y.get("tf"))) and HM.match(str(y.get("tt")))), None)
        ct = (e["tf"], e["tt"]) if HM.match(str(e.get("tf"))) and HM.match(str(e.get("tt"))) else ((partner["tf"], partner["tt"]) if partner else None)
        summ = f"{NAME[doer]} {ld}" + (f" ({e['note']})" if e.get("note") else "") + (" – AVVIKANDE TID" if ct else "")
        shared.add(f"p|{e['d']}|{slot}|{doer}", summ, e["d"], ct or dt)

    nd_seen = set()
    for e in entries:
        if e.get("type") == "nodagis" and start <= e["d"] <= end and e["d"] not in nd_seen:
            nd_seen.add(e["d"]); shared.add(f"nd|{e['d']}", f"Ingen dagis, Louie hos {NAME[day_owner(e['d'])]}", e["d"], PT["dag"])
        if e.get("type") == "away" and start <= e["d"] <= end:
            shared.add(f"away|{e['d']}|{e['by']}", f"{NAME[e['by']]} bortrest", e["d"])
    for y in range(start.year, end.year + 1):
        for hd, n in holidays(y).items():
            if start <= hd <= end:
                shared.add(f"hol|{hd}", n + (", dagis stängt" if hd.weekday() < 5 else ""), hd)

    files = {"louie.ics": shared.text()}
    for p, fname in (("R", "rasmus.ics"), ("C", "christina.ics")):
        c = Cal(f"Louie – {NAME[p]}"); c.ev = list(shared.ev)
        rem_end = today + timedelta(120)
        # Friday deadline in own week for the other's week 17 days later
        f = monday(today) + timedelta(4)
        while f <= rem_end:
            tm = f + timedelta(17)
            if f >= today and week_owner(monday(f)) == p and week_owner(tm) == OTHER[p]:
                c.add(f"rp|{p}|{f}", f"Påminnelse: erbjud pass för {NAME[OTHER[p]]}s vecka {tm.isocalendar()[1]} ({fmt(tm)}–{fmt(tm + timedelta(6))})", f, ("09:00", "09:15"), alarm="-PT0M")
            f += timedelta(7)
        m = date(today.year, today.month, 1)
        while m <= rem_end:
            nm = date(m.year + (m.month == 12), m.month % 12 + 1, 1); last = nm - timedelta(1)
            tg = date(nm.year + (nm.month == 12), nm.month % 12 + 1, 1)
            if today <= last <= rem_end:
                c.add(f"rm|{p}|{last}", f"Påminnelse: ange heldagar och dagistid för {MONTHS[tg.month-1]}", last, ("09:00", "09:15"), alarm="-PT0M")
            m = nm
        for (dd, mm, tx) in [(1, 1, "Avstämning av VAB-dagar"), (1, 7, "Avstämning av VAB-dagar"), (1, 2, "Sommarönskemål mailas senast idag"),
                             (20, 2, "Sommarönskemål stäms av senast idag"), (1, 4, "Sommaren ska vara klar senast idag"), (1, 11, "Exakta datum för jul och nyår bestäms senast idag")]:
            for y in (today.year, today.year + 1):
                x = date(y, mm, dd)
                if today <= x <= rem_end: c.add(f"rf|{p}|{x}|{tx}", "Påminnelse: " + tx, x, ("09:00", "09:15"), alarm="-PT0M")
        # lock reminders: proposals from the other parent waiting for p, grouped per lock deadline
        groups = {}
        for e in entries:
            if e.get("status") != "proposed" or e["by"] == p or e.get("type") not in list(T) + ["sitter", "selfsit", "owner"]: continue
            if e["d"] < today: continue
            ty = e["type"]; slot = T[ty][0] if ty in T else None
            created = pd(str(e.get("created", "2000-01-01"))[:10]) if DT.match(str(e.get("created", ""))[:10]) else today
            if slot in ("am", "pm", "eve"): give = monday(e["d"]) - timedelta(17)
            elif slot in ("day", "dag"): give = date(e["d"].year, e["d"].month, 1) - timedelta(1); give = date(give.year, give.month, 1) - timedelta(1)
            else: give = created
            lk = max(give, created) + timedelta(2)
            if lk < today: lk = today
            groups.setdefault(lk, []).append(e)
        for lk, es in groups.items():
            c.add(f"rl|{p}|{lk}|{len(es)}", f"Påminnelse: lås {len(es)} förslag från {NAME[OTHER[p]]} senast idag", lk, ("09:00", "09:15"), alarm="-PT0M",
                  desc="Öppna Louies veckor och lås eller avböj: " + ", ".join(sorted({fmt(x['d']) for x in es})))
        chg = [e for e in entries if isinstance(e.get("change"), dict) and e["change"].get("by") == OTHER[p] and e.get("status") == "locked"]
        if chg:
            c.add(f"rc|{p}|{today}|{len(chg)}", f"Påminnelse: godkänn {len(chg)} ändring(ar) från {NAME[OTHER[p]]}", today, ("18:00", "18:15"), alarm="-PT0M")
        files[fname] = c.text()
    for n, txt in files.items():
        open(f"{outdir}/{n}", "w", encoding="utf-8", newline="").write(txt)
    return files


STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

if __name__ == "__main__":
    ents = load(sys.argv[1])
    today = date.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else datetime.now(timezone(timedelta(hours=1))).date()
    fs = build(ents, today, sys.argv[2])
    for n, t in fs.items(): print(n, t.count("BEGIN:VEVENT"), "events")

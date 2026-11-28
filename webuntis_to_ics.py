#!/usr/bin/env python3
"""
Download the public (no-login) timetable of a WebUntis site and turn it into an .ics
file that you can filter by group / subject / lab subgroup and import into Google Calendar.

DISCLAIMER: this project was generated with the help of artificial intelligence and is
provided "as is", without warranty. The author is not responsible for how you use this
script, nor for whether that use complies with the terms or usage policies of WebUntis
(Untis GmbH) or of the institution whose timetable you query. See DISCLAIMER.md.

Usage (your site's subdomain goes in --school or in the WEBUNTIS_SCHOOL variable):
    # 1) List the available groups and their ids
    python3 webuntis_to_ics.py --school YOUR_SITE --list-classes

    # 2) Export the timetable of one group
    python3 webuntis_to_ics.py --school YOUR_SITE --class-id 12345 --weeks 16 --output timetable.ics

    # 3) Exclude subjects you do not care about (partial, case-insensitive match)
    python3 webuntis_to_ics.py --school YOUR_SITE --class-id 12345 --exclude "Elective" "English" --output timetable.ics
"""

import argparse
import os
import re
import sys
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

import requests
from icalendar import Calendar, Event

# Filled in by configure() from --school / WEBUNTIS_SCHOOL.
SCHOOL = None
BASE = None
TZ = ZoneInfo("Europe/Madrid")

# Typical subgroup codes: GO-1, GL-2, GA-3... (letters + dash + number)
SUBGROUP_PATTERN = re.compile(r"^[A-Z]{1,3}-\d+$")

HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "User-Agent": "Mozilla/5.0 (compatible; webuntis-ics-sync/1.0)",
}


def configure(school: str) -> None:
    """
    Set the site to query. 'school' is the WebUntis subdomain, i.e. the part that appears
    in https://<school>.webuntis.com. It is also sent in the 'anonymous-school' header.
    """
    global SCHOOL, BASE
    SCHOOL = school.strip().lower()
    BASE = f"https://{SCHOOL}.webuntis.com"
    HEADERS["anonymous-school"] = SCHOOL


def get_session() -> requests.Session:
    """Create a session and obtain the anonymous cookies the API needs."""
    s = requests.Session()
    s.headers.update(HEADERS)
    # Visiting the public timetable page sets the anonymous session cookies
    s.get(f"{BASE}/timetable/class", timeout=15)
    return s


def get_current_school_year(session: requests.Session) -> dict:
    r = session.get(f"{BASE}/WebUntis/api/rest/view/v1/app/data", timeout=15)
    r.raise_for_status()
    return r.json()["currentSchoolYear"]


def guess_school_year_id(session: requests.Session, current_id: int, target_date: date, max_offset: int = 5) -> int:
    """
    WebUntis identifies each academic year with its own id, which is NOT necessarily
    consecutive (e.g. the next year may jump from 34 to 36). There is no known public
    endpoint that lists all years, so we brute-force ids around the current one until we
    find one that has groups for target_date.
    """
    for offset in range(0, max_offset + 1):
        for candidate in {current_id + offset, current_id - offset}:
            if candidate <= 0:
                continue
            session.headers["X-Webuntis-Api-School-Year-Id"] = str(candidate)
            r = session.get(
                f"{BASE}/WebUntis/api/rest/view/v1/timetable/filter",
                params={
                    "resourceType": "CLASS",
                    "timetableType": "STANDARD",
                    "start": target_date.isoformat(),
                    "end": target_date.isoformat(),
                },
                timeout=15,
            )
            if r.status_code == 200 and r.json().get("classes"):
                return candidate
    raise RuntimeError(
        f"Could not find a valid school-year-id for {target_date} after trying "
        f"{current_id - max_offset}..{current_id + max_offset}. "
        f"Pass it manually with --school-year-id (look at the "
        f"X-Webuntis-Api-School-Year-Id header in your browser when selecting that year)."
    )


def list_classes(session: requests.Session, school_year_id: int, today: date):
    session.headers["X-Webuntis-Api-School-Year-Id"] = str(school_year_id)
    r = session.get(
        f"{BASE}/WebUntis/api/rest/view/v1/timetable/filter",
        params={
            "resourceType": "CLASS",
            "timetableType": "STANDARD",
            "start": today.isoformat(),
            "end": (today + timedelta(days=5)).isoformat(),
        },
        timeout=15,
    )
    r.raise_for_status()
    return r.json()["classes"]


def fetch_entries(session: requests.Session, class_id: int, start: date, end: date, school_year_id: int):
    """The API only accepts short date ranges (~1 week), so we page week by week."""
    session.headers["X-Webuntis-Api-School-Year-Id"] = str(school_year_id)
    all_days = []
    cur = start
    while cur <= end:
        week_end = min(cur + timedelta(days=6), end)
        r = session.get(
            f"{BASE}/WebUntis/api/rest/view/v1/timetable/entries",
            params={
                "start": cur.isoformat(),
                "end": week_end.isoformat(),
                "format": 57,
                "resourceType": "CLASS",
                "resources": class_id,
                "periodTypes": "",
                "timetableType": "STANDARD",
                "layout": "START_TIME",
            },
            timeout=15,
        )
        r.raise_for_status()
        all_days.extend(r.json().get("days", []))
        cur = week_end + timedelta(days=1)
    return all_days


def pos_value(entry, key):
    """Extract the longName of a position (position1=teacher, position2=subject, position3=room...)."""
    pos = entry.get(key)
    if not pos:
        return None
    cur = pos[0].get("current")
    return cur.get("longName") if cur else None


def is_irregular(entry):
    """
    Detect whether an event is 'irregular': extra, cancelled, moved, or carrying a
    comment/substitution (room change, etc.). Deliberately generic: any status/type other
    than the normal one, or any non-empty note/substitution text, counts as irregular.
    These events are ALWAYS shown, without applying the --include/--exclude/--groups
    filters, so you do not miss important notices.
    """
    status = (entry.get("status") or "REGULAR").upper()
    etype = (entry.get("type") or "NORMAL_TEACHING_PERIOD").upper()
    note = (entry.get("notesAll") or "").strip()
    subst = (entry.get("substitutionText") or "").strip()
    status_detail = (entry.get("statusDetail") or "").strip() if entry.get("statusDetail") else ""
    return (
        status != "REGULAR"
        or etype != "NORMAL_TEACHING_PERIOD"
        or bool(note)
        or bool(subst)
        or bool(status_detail)
        or entry.get("moved") is not None
    )


def irregular_note(entry):
    """Join all the available information about the change into a single string."""
    parts = []
    status = entry.get("status")
    if status and status.upper() != "REGULAR":
        parts.append(f"Status: {status}")
    etype = entry.get("type")
    if etype and etype.upper() != "NORMAL_TEACHING_PERIOD":
        parts.append(f"Type: {etype}")
    for key in ("statusDetail", "substitutionText", "notesAll"):
        val = entry.get(key)
        if val:
            parts.append(str(val).strip())
    return " | ".join(p for p in parts if p)


def build_ics(days, exclude_terms=None, include_terms=None, keep_groups=None, calendar_name="Timetable"):
    cal = Calendar()
    cal.add("prodid", "-//webuntis-to-ics-sync//EN")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", calendar_name)
    cal.add("x-wr-timezone", "Europe/Madrid")

    exclude_terms = [t.lower() for t in exclude_terms or []]
    include_terms = [t.lower() for t in include_terms or []]
    keep_groups = set(keep_groups or [])
    seen_uids = set()

    for day in days:
        for entry in day.get("gridEntries", []):
            subject = pos_value(entry, "position2") or "Class"
            teacher = pos_value(entry, "position1") or ""
            room = pos_value(entry, "position3") or ""
            info = pos_value(entry, "position4") or entry.get("lessonInfo") or ""
            irregular = is_irregular(entry)

            if not irregular:
                # Allow-list of enrolled subjects (if given, everything else is dropped)
                if include_terms and not any(term in subject.lower() for term in include_terms):
                    continue
                # Deny-list of terms to exclude
                if any(term in subject.lower() for term in exclude_terms):
                    continue
                # Subgroup filter: if the session code looks like a subgroup (GO-1, GL-2...)
                # and is not in your list of subgroups, it is dropped. Lectures (or any other
                # info that does not match that pattern) are always kept, because they
                # concern the whole group.
                if keep_groups and SUBGROUP_PATTERN.match(info) and info not in keep_groups:
                    continue
            # Irregular events (cancelled, added, moved, with a comment) are always shown,
            # without going through any of the filters above.

            dur = entry["duration"]
            dtstart = datetime.fromisoformat(dur["start"]).replace(tzinfo=TZ)
            dtend = datetime.fromisoformat(dur["end"]).replace(tzinfo=TZ)

            uid = f"{'-'.join(map(str, entry['ids']))}@webuntis-ics-sync"
            if uid in seen_uids:
                continue
            seen_uids.add(uid)

            ev = Event()
            ev.add("uid", uid)
            summary = subject
            desc_lines = [f"Teacher: {teacher}"] if teacher else []
            if info:
                desc_lines.append(info)
            if irregular:
                summary = f"****** {subject}"
                note = irregular_note(entry)
                if note:
                    desc_lines.append(f"⚠️ {note}")
            ev.add("summary", summary)
            ev.add("dtstart", dtstart)
            ev.add("dtend", dtend)
            ev.add("location", room)
            ev.add("description", "\n".join(desc_lines))
            cal.add_component(ev)

    return cal


def main():
    ap = argparse.ArgumentParser(
        description="Turn the public WebUntis timetable into an .ics file. "
                    "Generated with AI, no warranty; see DISCLAIMER.md.")
    ap.add_argument("--school", default=os.environ.get("WEBUNTIS_SCHOOL"),
                     help="WebUntis subdomain of your site: the YOUR_SITE part of "
                          "https://YOUR_SITE.webuntis.com. It can also be given with the "
                          "WEBUNTIS_SCHOOL environment variable. Required.")
    ap.add_argument("--class-id", type=int, nargs="+", help="One or more group ids "
                     "(e.g. --class-id 12345 67890 to merge two groups into one .ics). "
                     "Use --list-classes to see them.")
    ap.add_argument("--list-classes", action="store_true", help="List the available groups and exit")
    ap.add_argument("--weeks", type=int, default=16, help="Weeks ahead to export (default 16)")
    ap.add_argument("--exclude", nargs="*", default=[], help="Subject terms to exclude")
    ap.add_argument("--include", nargs="*", default=[],
                     help="Allow-list: if given, ONLY subjects whose name contains one of "
                          "these terms are included (handy to keep just what you are enrolled "
                          "in). Partial, case-insensitive match.")
    ap.add_argument("--groups", nargs="*", default=[],
                     help="Subgroups to keep, e.g. --groups GO-2 GL-1. Sessions with a "
                          "subgroup code (GO-1, GL-2...) that is NOT in this list are "
                          "dropped; lectures / whole-group sessions are always kept.")
    ap.add_argument("--output", default="timetable.ics", help="Output .ics file")
    ap.add_argument("--school-year-id", type=int, default=None,
                     help="Force a specific school-year-id (look at the "
                          "X-Webuntis-Api-School-Year-Id header in your browser when "
                          "choosing the year). If omitted, it is detected automatically.")
    ap.add_argument("--for-date", default=None,
                     help="Date (YYYY-MM-DD) used only with --list-classes to list the "
                          "groups of a specific academic year (e.g. 2026-09-15)")
    ap.add_argument("--as-of", default=None,
                     help="Pretend 'today' is this date (YYYY-MM-DD). Useful to test the "
                          "script in the middle of an academic year without running into "
                          "the end-of-year boundary (e.g. --as-of 2027-03-01)")
    args = ap.parse_args()

    if not args.school:
        ap.error("missing --school (or the WEBUNTIS_SCHOOL environment variable): it is "
                 "the subdomain of your site in https://<site>.webuntis.com")
    configure(args.school)

    today = date.fromisoformat(args.as_of) if args.as_of else date.today()

    session = get_session()
    current_year = get_current_school_year(session)
    current_school_year_id = current_year["id"]

    if args.list_classes:
        year_id = args.school_year_id
        if year_id is None:
            target = date.fromisoformat(args.for_date) if args.for_date else today
            year_id = guess_school_year_id(session, current_school_year_id, target)
        else:
            session.headers["X-Webuntis-Api-School-Year-Id"] = str(year_id)
        classes = list_classes(session, year_id, today)
        for c in classes:
            cl = c["class"]
            print(f"{cl['id']:>8}  {cl['longName']}")
        return

    if not args.class_id:
        print("Missing --class-id (or use --list-classes to see them)", file=sys.stderr)
        sys.exit(1)

    school_year_id = args.school_year_id or current_school_year_id
    start = today
    end = start + timedelta(weeks=args.weeks)

    if args.school_year_id is None:
        # No forced id: do not cross the boundary of the current academic year,
        # because the same class-id is not valid in the next year.
        year_end = date.fromisoformat(current_year["dateRange"]["end"])
        if end > year_end:
            print(f"Warning: school year {current_year['name']} ends on {year_end}. "
                  f"Trimming the timetable to that date (use --school-year-id "
                  f"for the next year when it becomes available).")
            end = year_end

    days = []
    for cid in args.class_id:
        print(f"Downloading timetable of group {cid}...")
        days.extend(fetch_entries(session, cid, start, end, school_year_id))

    cal = build_ics(days, exclude_terms=args.exclude, include_terms=args.include,
                     keep_groups=args.groups)

    with open(args.output, "wb") as f:
        f.write(cal.to_ical())

    n_events = len(cal.subcomponents)
    print(f"Generated {args.output} with {n_events} events.")


if __name__ == "__main__":
    main()

"""Deadlines after a ZBA vote, counted the way New Hampshire statutes say.

Sources (gc.nh.gov, read 2026-11-30 and 2026-12-09):
- RSA 677:2: motion for rehearing within 30 days after the board's vote, "counted in calendar
  days beginning with the date following the date upon which the board voted".
- RSA 677:4: appeal to superior court within 30 days after the vote denying rehearing.
- RSA 679:6, I: appeal to the Housing Appeals Board within 30 days of the final decision.
- RSA 676:5, I: appeal of an administrative decision to the ZBA within 30 days (since 2025).
- RSA 21:35, I: the starting day is excluded; II: a filing date that falls on a Saturday, Sunday
  or legal holiday is timely if received the next business day.
- RSA 288:1 and 288:2: NH legal holidays; a holiday on a Sunday is observed on Monday.
- RSA 676:3, II and RSA 91-A:2, II (read 2026-12-11): minutes and the written decision on file
  within 5 business days of the vote; business days are Monday to Friday, excluding holidays.
"""

from datetime import date, timedelta

RULES = {
    "rehearing": {
        "days": 30, "from": "the date of the ZBA's vote on the application",
        "statute": "RSA 677:2",
        "url": "https://gc.nh.gov/rsa/html/LXIV/677/677-2.htm",
        "quote": "Within 30 days after any order or decision of the zoning board of adjustment ... "
                 "This 30-day time period shall be counted in calendar days beginning with the date "
                 "following the date upon which the board voted to approve or disapprove the application "
                 "in accordance with RSA 21:35",
        "notes": ["A motion for rehearing is required before any appeal to court (RSA 677:3, I).",
                  "Every ground must be stated in the motion; grounds not raised are lost on appeal "
                  "unless the court allows them for good cause (RSA 677:3, I).",
                  "Who may file: the selectmen, any party to the action, or an abutter as defined in "
                  "RSA 672:3 (RSA 677:2 as amended 2024).",
                  "If the minutes with the written decision were not filed within 5 business days after "
                  "the vote (RSA 676:3, II), the motion can be amended within 30 days after the decision "
                  "was actually filed. The filing deadline itself does not move."],
    },
    "superior_court": {
        "days": 30, "from": "the date of the ZBA's vote denying the motion for rehearing",
        "statute": "RSA 677:4",
        "url": "https://gc.nh.gov/rsa/html/LXIV/677/677-4.htm",
        "quote": "may apply, by petition, to the superior court within 30 days after the date upon which "
                 "the board voted to deny the motion for rehearing",
        "notes": ["Have a New Hampshire land-use attorney handle a court appeal."],
    },
    "hab": {
        "days": 30, "from": "the date of the town's final decision (after rehearing)",
        "statute": "RSA 679:6, I",
        "url": "https://gc.nh.gov/rsa/html/LXIV/679/679-6.htm",
        "quote": "Appeals shall be filed with the board within 30 days of the final decision of a "
                 "municipal board, committee, or commission.",
        "notes": ["The Housing Appeals Board hears appeals of final municipal decisions \"regarding "
                  "questions of housing and housing development\" (RSA 679:5, I), after local remedies, "
                  "including rehearing, are exhausted (RSA 679:5, IV).",
                  "Choosing the Housing Appeals Board gives up an appeal to superior court on the same "
                  "decision (RSA 679:7, I). Filing fee $250 (RSA 679:13). [CONFIRM] forms and current "
                  "filing instructions on the Board's own website."],
    },
    "admin_appeal": {
        "days": 30, "from": "the date of the administrative decision being appealed",
        "statute": "RSA 676:5, I",
        "url": "https://gc.nh.gov/rsa/html/LXIV/676/676-5.htm",
        "quote": "Such appeal shall be taken within 30 days by filing with the officer from whom the "
                 "appeal is taken and with the board a notice of appeal specifying the grounds thereof.",
        "notes": ["The statute does not say from which event the 30 days run; the state's ZBA handbook "
                  "says from the decision's issuance. [CONFIRM] with the town and an attorney."],
    },
}


def _nth_weekday(year, month, weekday, n):
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    d = date(year, month + 1, 1) - timedelta(days=1) if month < 12 else date(year, 12, 31)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def nh_legal_holidays(year):
    """RSA 288:1 holidays for a year, with RSA 288:2's Sunday rule. Thanksgiving: fourth Thursday
    of November (the day customarily appointed). Election day: even years only."""
    days = {
        date(year, 1, 1): "New Year's Day",
        _nth_weekday(year, 1, 0, 3): "Martin Luther King, Jr. Civil Rights Day",
        _nth_weekday(year, 2, 0, 3): "Washington's Birthday",
        _last_weekday(year, 5, 0): "Memorial Day",
        date(year, 7, 4): "Independence Day",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 10, 0, 2): "Columbus Day",
        date(year, 11, 11): "Veterans Day",
        _nth_weekday(year, 11, 3, 4): "Thanksgiving Day",
        date(year, 12, 25): "Christmas Day",
    }
    if year % 2 == 0:  # biennial election: Tuesday after the first Monday in November
        days[_nth_weekday(year, 11, 0, 1) + timedelta(days=1)] = "State general election day"
    for d, name in list(days.items()):
        if d.weekday() == 6:
            days[d + timedelta(days=1)] = name + " (observed)"
    return days


RECORDS_DUE_AFTER = {"rehearing", "superior_court"}  # votes on an application or denying rehearing


def national_holidays(year):
    """Federal holidays that RSA 288:1 does not list, and the weekdays on which a federal holiday
    falling on a weekend is observed (5 U.S.C. 6103). RSA 91-A:2, II excludes "national and state
    holidays" from business days; counting these too gives the later, safer date."""
    days = {}
    fixed = {date(year, 1, 1): "New Year's Day", date(year, 6, 19): "Juneteenth",
             date(year, 7, 4): "Independence Day", date(year, 11, 11): "Veterans Day",
             date(year, 12, 25): "Christmas Day", date(year + 1, 1, 1): "New Year's Day"}
    for d, name in fixed.items():
        if d.weekday() == 5:
            days[d - timedelta(days=1)] = name + " (federal observance)"
        elif d.weekday() == 6:
            days[d + timedelta(days=1)] = name + " (federal observance)"
        elif d.year == year:
            days[d] = name
    return {d: n for d, n in days.items() if d.year == year}


def add_business_days(d0, n, extra_closed=()):
    """The nth business day after d0: weekends, national and NH legal holidays and extra closed
    days skipped."""
    d, left = d0, n
    while left:
        d += timedelta(days=1)
        if (d.weekday() < 5 and d not in nh_legal_holidays(d.year) and d not in national_holidays(d.year)
                and d not in extra_closed):
            left -= 1
    return d


def compute(start, kind, extra_closed=()):
    """start: ISO date string of the vote or decision. Returns a dict with the due date and its basis."""
    if kind not in RULES:
        raise ValueError(f"type must be one of {', '.join(RULES)}")
    r = RULES[kind]
    try:
        d0 = date.fromisoformat(str(start).strip())
    except ValueError:
        raise ValueError(f"vote_date must be a full date as YYYY-MM-DD, not {start!r}.")
    if not 1900 <= d0.year <= 2200:
        raise ValueError(f"The vote date {start} is out of range.")
    raw = d0 + timedelta(days=r["days"])   # RSA 21:35, I: start day excluded, last day included
    try:
        closed = {date.fromisoformat(x) for x in extra_closed}
    except ValueError:
        raise ValueError(f"holidays must be dates as YYYY-MM-DD: {list(extra_closed)}")
    due, rolled = raw, []
    while True:
        hol = {**nh_legal_holidays(due.year)}
        if due.weekday() >= 5:
            rolled.append(f"{due.isoformat()} is a {'Saturday' if due.weekday() == 5 else 'Sunday'}")
        elif due in hol:
            rolled.append(f"{due.isoformat()} is a legal holiday ({hol[due]}, RSA 288:1)")
        elif due in closed:
            rolled.append(f"{due.isoformat()} is a day the office is closed (given by you)")
        else:
            break
        due += timedelta(days=1)
    out = {
        "type": kind,
        "counted_from": f"{d0.isoformat()} ({r['from']})",
        "day_30": raw.isoformat(),
        "due": due.isoformat(),
        "due_weekday": due.strftime("%A"),
        "rolled_forward": rolled,
        "rule": f"{r['statute']}: {r['days']} calendar days, starting the day after {d0.isoformat()} "
                f"(RSA 21:35, I). A filing date on a weekend or legal holiday moves to the next business "
                f"day (RSA 21:35, II).",
        "statute_quote": r["quote"],
        "source": r["url"],
        "notes": r["notes"],
        "confirm": "[CONFIRM] Check this date with the town office and a New Hampshire land-use attorney. "
                   "File early: the motion must be received by the deadline, not mailed by it.",
    }
    if kind in RECORDS_DUE_AFTER:
        rd = add_business_days(d0, 5, closed)
        out["records_due"] = {
            "date": rd.isoformat(),
            "what": "The minutes of the meeting with the written decision (reasons and any conditions) "
                    "should be on file and open to inspection by this date: 5 business days after the vote.",
            "rule": "RSA 676:3, II and RSA 91-A:2, II (business days: Monday to Friday, excluding national "
                    "and state holidays; a federal holiday observed on a Friday or Monday is not counted).",
            "if_late": ("If they were filed later, RSA 677:2 allows a motion for rehearing to be amended within "
                        "30 days after the date they were actually filed. Note the date you saw or received them."
                        if kind == "rehearing" else
                        "Note the date you saw or received them, and tell your attorney if they were late. "
                        "The 30 days for the court appeal still run from the vote."),
        }
    return out

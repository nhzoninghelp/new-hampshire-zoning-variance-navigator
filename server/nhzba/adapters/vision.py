"""Vision Government Solutions property cards (gis.vgsi.com/<town>/).

One card is looked up at a time, at the user's request: the address (or map/lot) goes to the
site's own address look-up, then the parcel page is read. Nothing is crawled in bulk.
"""
import html as htmlmod
import re

from .. import fetch

SPAN_RE = re.compile(r'<span id="MainContent_(lbl[A-Za-z0-9]+)"[^>]*>(.*?)</span>', re.S)
BLDG_SPAN_RE = re.compile(r'<span id="MainContent_ctl(\d+)_(lbl[A-Za-z0-9]+)"[^>]*>(.*?)</span>', re.S)
TABLE_RE = re.compile(r'<table[^>]*id="MainContent_((?:ctl\d+_)?[A-Za-z0-9]+)"[^>]*>(.*?)</table>', re.S)
ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S)
CELL_RE = re.compile(r"<t[hd][^>]*>(.*?)</t[hd]>", re.S)

# Fields worth returning (others, such as owner mailing addresses, are left out).
FIELDS = {"lblLocation": "location", "lblMblu": "mblu", "lblPid": "pid", "lblGenAssessment": "total_value",
          "lblBldCount": "buildings", "lblUseCodeDescription": "use", "lblZone": "zone",
          "lblLndSize": "land_acres", "lblLndFront": "frontage_ft", "lblPrcTopo": "topography",
          "lblPrcUtil": "utilities", "lblSaleDate": "last_sale_date", "lblBp": "book_page"}
BLDG_FIELDS = {"lblYearBuilt": "year_built", "lblBldArea": "living_area_sf", "lblHeading": "heading"}
TABLES = {"grdSales": "sales", "grdSub": "building_sub_areas", "grdXf": "extra_features",
          "grdOb": "outbuildings", "grdHistoryValuesAsmt": "assessment_history", "tblLand": "land_lines",
          "grdPermits": "permits", "grdCns": "construction"}


def _text(s):
    return " ".join(htmlmod.unescape(re.sub(r"<br\s*/?>", " ", re.sub(r"<(?!br)[^>]+>", "", s))).split())


def _base(url):
    return url.rstrip("/") + "/"


def _mblu_variants(map_lot):
    parts = [p for p in re.split(r"[\s/\-]+", map_lot.strip()) if p]
    seen = []
    for width in (None, 3, 4):
        v = "/  ".join(p.zfill(width) if width and p.isdigit() else p for p in parts)
        if v not in seen:
            seen.append(v)
    return seen


def lookup(cfg, address=None, map_lot=None):
    """Return candidate parcels [{pid, value, mblu, source}] from the site's own look-up."""
    base = _base(cfg["url"])
    found = []
    if address:
        body, _, _ = fetch.get(base + "async.asmx/GetDataAddress",
                               json_body={"inVal": address.upper().strip(), "src": "i_address"})
        found = _candidates(body)
    if not found and map_lot:
        for v in _mblu_variants(map_lot):
            body, _, _ = fetch.get(base + "async.asmx/GetData", json_body={"inVal": v})
            found = _candidates(body)
            if found:
                break
    return found


def _candidates(body):
    import json
    try:
        d = json.loads(body.decode("utf-8", "replace")).get("d") or []
    except ValueError:
        raise fetch.FetchError("site_changed", "The property-card look-up answered in an unexpected format.")
    return [{"pid": x.get("id"), "value": (x.get("value") or "").strip(), "source": x.get("source"),
             "mblu": " ".join((x.get("mblu") or "").split()) or None}
            for x in d if x.get("id") not in (None, "", "0")]


def parcel_url(cfg, pid):
    return _base(cfg["url"]) + f"Parcel.aspx?pid={int(pid)}"


# Sketch sub-areas: which ones sit on the ground under a roof (building footprint) and which don't.
# Judged by the description, because the codes differ between towns; anything else is left for
# the user to decide, never guessed.
_NOT_FOOTPRINT = re.compile(r"basement|\bunder\b|upper|attic|half story|1/2 story|3/4 story|loft|deck|patio|slab|"
                            r"terrace|balcony|pool|overhang", re.I)
_FOOTPRINT = re.compile(r"first floor|1st floor|garage|porch|canopy|carport|breezeway|sunroom|"
                        r"sun room|three season|vestibule|bay window|addition", re.I)
_OWNER_COLS = {"owner", "owners", "grantor", "grantee", "buyer", "seller", "co-owner"}


def footprint_from_sub_areas(rows):
    """Sum the ground-level roofed sub-areas. Returns the total and the parts in each group."""
    inc, exc, check = [], [], []
    for r in rows or []:
        desc, code = r.get("Description", ""), r.get("Code", "")
        try:
            gross = int(r.get("Gross Area", "").replace(",", ""))
        except ValueError:
            continue
        if not (desc or code):
            continue  # the total line
        item = f"{code} {desc} {gross:,} sf".strip()
        if _NOT_FOOTPRINT.search(desc):
            exc.append(item)
        elif _FOOTPRINT.search(desc):
            inc.append((item, gross))
        else:
            check.append(item)
    if not inc:
        return None
    return {"sf": sum(g for _, g in inc), "included": [i for i, _ in inc], "excluded": exc,
            "not_classified": check,
            "note": "Roofed ground-level parts from the card's sketch. Check the ordinance's definition of "
                    "building coverage; add any not_classified part that is roofed and on the ground."}


def parse_parcel(page_html):
    card = {}
    for key, raw in SPAN_RE.findall(page_html):
        if key in FIELDS:
            v = _text(raw)
            if v:
                card[FIELDS[key]] = v
    bldgs = {}
    for n, key, raw in BLDG_SPAN_RE.findall(page_html):
        if key in BLDG_FIELDS and _text(raw):
            bldgs.setdefault(n, {})[BLDG_FIELDS[key]] = _text(raw)
    if bldgs:
        card["buildings_detail"] = list(bldgs.values())
    for tid, body in TABLE_RE.findall(page_html):
        name = TABLES.get(re.sub(r"^ctl\d+_", "", tid))
        if not name:
            continue
        rows = [[_text(c) for c in CELL_RE.findall(r)] for r in ROW_RE.findall(body)]
        rows = [r for r in rows if any(r)]
        if len(rows) > 1:
            head, data = rows[0], rows[1:]
            keep = [i for i, h in enumerate(head) if h.strip().lower() not in _OWNER_COLS]  # no names
            card.setdefault(name, []).extend({head[i]: r[i] for i in keep} for r in data if len(r) == len(head))
    for k in ("construction",):  # [{"Field": "Style:", "Description": "Cape"}] -> {"Style": "Cape"}
        if card.get(k) and all(set(r) == {"Field", "Description"} for r in card[k]):
            card[k] = {r["Field"].rstrip(":"): r["Description"] for r in card[k] if r["Field"]}
    fp = footprint_from_sub_areas(card.get("building_sub_areas"))
    if fp:
        card["footprint_from_sub_areas"] = fp
    return card

"""New Hampshire Zoning Variance & ZBA Navigator: local MCP server (stdio, JSON-RPC 2.0). Standard library only.

This file only translates MCP requests into calls to the `nhzba` library. All tools are
read-only: they fetch public town records politely, keep a cache in the plugin's own data
folder, and never send, file or submit anything.
"""

import base64
import datetime
import copy
import json
import re
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from nhzba import config, fetch, pdf, registry, service  # noqa: E402

PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]

S = {"type": "string"}
DATE = {"type": "string", "pattern": r"^\d{4}(-\d{2}-\d{2})?$",
        "description": "Date as YYYY-MM-DD (a year alone also works for ranges)."}
_TYPES = {"string": (str,), "integer": (int,), "number": (int, float), "boolean": (bool,), "array": (list,),
          "object": (dict,)}
TOWN = {"type": "string", "description": "New Hampshire town or city name, e.g. \"Bedford\"."}


class InvalidParams(Exception):
    pass


def check_args(schema, args):
    """A plain message for the arguments a tool cannot take, or None."""
    if not isinstance(args, dict):
        return "Arguments must be an object."
    props = schema["properties"]
    extra = sorted(set(args) - set(props))
    if extra:
        return f"Unknown argument(s): {', '.join(extra)}. This tool takes: {', '.join(props)}."
    missing = [k for k in schema["required"] if args.get(k) in (None, "")]
    if missing:
        return f"Missing required argument(s): {', '.join(missing)}."
    for k, v in args.items():
        p = props[k]
        if v is None:
            continue
        if p.get("type") == "integer" and isinstance(v, str) and v.strip().isdigit():
            v = args[k] = int(v)  # "3" for 3: harmless, and some clients send numbers as text
        elif p.get("type") == "boolean" and v in ("true", "false"):
            v = args[k] = v == "true"
        want = _TYPES.get(p.get("type"))
        if want and (not isinstance(v, want) or (isinstance(v, bool) and bool not in want)):
            return f"{k} must be a{'n' if p['type'][0] in 'aeio' else ''} {p['type']}."
        if p.get("type") == "array" and p.get("items", {}).get("type") == "string" and not all(isinstance(x, str) for x in v):
            return f"{k} must be a list of strings."
        enum = p.get("enum")
        if enum and v not in enum:
            return f"{k} must be one of: {', '.join(map(str, enum))}."
        if "minimum" in p and v < p["minimum"] or "maximum" in p and v > p["maximum"]:
            return (f"{k} must be between {p['minimum']} and {p['maximum']}." if "maximum" in p and "minimum" in p
                    else f"{k} must be at least {p['minimum']}." if "minimum" in p else f"{k} must be at most {p['maximum']}.")
        if p.get("pattern") and not re.fullmatch(p["pattern"], v):
            return f"{k} must be a date as YYYY-MM-DD (or a year alone), not {v!r}." if p is DATE else f"{k} is malformed."
        if p is DATE and len(v) == 10:
            try:
                datetime.date.fromisoformat(v)
            except ValueError:
                return f"{k} is not a real date: {v}."
    return None


def tool(name, title, description, props, required=()):
    return {
        "name": name, "title": title, "description": description,
        "inputSchema": {"type": "object", "properties": props, "required": list(required),
                        "additionalProperties": False},
        "annotations": {"title": title, "readOnlyHint": True, "destructiveHint": False,
                        "idempotentHint": True, "openWorldHint": True},
    }


TOOLS = [
    tool("find_town_sources", "Find a town's official sources",
         "Returns the town registry entry for a New Hampshire town: official addresses of its zoning "
         "ordinance, Zoning Board of Adjustment page, Rules of Procedure, agendas and minutes archive, "
         "meeting video, assessor property cards, GIS, forms and fees, each with the date it was last "
         "verified. Sources the plugin may not open itself (eCode360 codes, CivicClerk portals, folder "
         "listings) are returned under link_only with how the user can save them. For a town not in the "
         "registry it says so and lists what to look for on the town's own website. Registry addresses "
         "can go out of date when towns change websites.",
         {"town": TOWN}, ["town"]),
    tool("list_zba_meetings", "List ZBA meetings",
         "Lists Zoning Board of Adjustment meetings between two dates with links to each agenda and "
         "minutes file (and, where a town posts them, letters of decision, packets and notices), as shown "
         "on the town's own archive, and whether each is already saved locally. Only covers what the "
         "town has posted online; archive depth differs by town. Years kept on a platform the plugin "
         "links to but does not open are returned under other_archives. Large ranges return an "
         "estimate first and need confirm=true.",
         {"town": TOWN, "from": DATE, "to": DATE,
          "confirm": {"type": "boolean", "description": "Set after the user has agreed to the estimate."}},
         ["town"]),
    tool("get_meeting_document", "Get a meeting's documents or video link",
         "Returns the text of a ZBA meeting's agenda or minutes, page by page with page numbers and the "
         "source link, fetched once and then served from the local cache. Pages without a text layer are "
         "flagged for reading as images. For type 'video' it returns the town's video link only; video "
         "is never downloaded.",
         {"town": TOWN, "date": DATE, "type": {"type": "string", "enum": ["agenda", "minutes", "video"]}},
         ["town", "date", "type"]),
    tool("get_document_text", "Read a document's text",
         "Returns the text layer of a PDF or web page from an official address (or of a PDF or Word file "
         "on this computer), page by page with page numbers, plus page count. Text only: scanned pages come back empty and flagged so the page "
         "image can be read instead. Fetched once, then cached locally.",
         {"url": {"type": "string", "description": "https address of the document, or a local PDF/Word file path."},
          "pages": {"type": "string", "description": "Optional pages, e.g. \"1-3,7\"."}},
         ["url"]),
    tool("get_document_page", "Show a document page as an image",
         "Renders one page of a PDF (an official https address, or a file path on this computer) as a "
         "PNG image, optionally cropped to a region given as fractions of the page, so plans, scanned "
         "minutes and tables can be read closely. The longest side is at most 2400 pixels. No text "
         "recognition is done. Needs the plugin's PDF reading tools or poppler. For a Word (.docx) file, "
         "returns the page's text instead (pages as marked by the file's page breaks).",
         {"url": {"type": "string", "description": "https address or local file path of the PDF."},
          "page": {"type": "integer", "minimum": 1},
          "region": {"type": "object", "description": "Crop box as fractions of the page (0 = left/top).",
                     "properties": {"x0": {"type": "number"}, "y0": {"type": "number"},
                                    "x1": {"type": "number"}, "y1": {"type": "number"}},
                     "required": ["x0", "y0", "x1", "y1"]},
          "dpi": {"type": "integer", "minimum": 72, "maximum": 400}},
         ["url", "page"]),
    tool("check_quotes", "Check quotes against the record",
         "Checks that each quote appears word for word on the cited page of a public town record "
         "(an official https address) or in a New Hampshire statute the navigator holds (its "
         "official gc.nh.gov address). Returns found, not found (with the pages where the words do appear), or an "
         "error for each quote. Matching ignores case, curly quotes, spacing and line-end hyphens only. "
         "Use it before a draft relies on a quote; the user's own files are checked by reading them.",
         {"quotes": {"type": "array", "description": "Up to 40 quotes to check.",
                     "items": {"type": "object", "properties": {
                         "url": {"type": "string", "description": "https address of the record or statute."},
                         "page": {"type": "integer", "minimum": 1,
                                  "description": "Page of the document (leave out for a statute or to search all pages)."},
                         "quote": {"type": "string", "description": "The exact words as written in the draft."}},
                         "required": ["url", "quote"]}}},
         ["quotes"]),
    tool("get_nh_statute", "Get a New Hampshire statute",
         "Returns the words of a New Hampshire statute the navigator relies on (RSA 674:33 variances "
         "and hardship, 674:33-a equitable waiver, 674:19, 676:3 decisions, 676:5 appeals, 676:7 "
         "notice, 677:2, 677:3, 677:4 and 677:6 rehearing and appeal, 679 Housing Appeals Board, 21:35 "
         "counting time, 21:53 verified mail, 672:3 abutters, 91-A:2 and 91-A:4 minutes and public "
         "records, 288:1 holidays), quoted from the NH General Court's official site with the "
         "address and the date checked. Without a section it lists the sections held.",
         {"section": {"type": "string", "description": "e.g. \"677:2\" or \"RSA 674:33\"."}}),
    tool("search_zba_cases", "Search ZBA cases",
         "Finds Zoning Board of Adjustment cases in a town by street, ordinance section or words in the "
         "relief requested, between two dates. Reads the agendas first (case number, address, map/lot, "
         "relief, sections), then only the minutes of matching meetings for the decision and vote. Each "
         "row links to its agenda and minutes page. Decisions and votes found by pattern are marked; "
         "missing ones are listed as unverified; a case heard on one night and decided on a later one is "
         "marked decided_later; a case heard on one night and voted at a later deliberation session carries "
         "decided_on (the vote date, which starts any appeal deadline). Rows matched by address, applicant "
         "name or a later meeting rather than case number carry a check note; a row whose minutes hold a later "
         "motion with the other outcome (split or revised requests) carries also_voted. Work is saved and resumable; large first-time jobs "
         "return an estimate and need confirm=true. Covers only towns whose archive this version can read.",
         {"town": TOWN, "street": {"type": "string", "description": "Street name; several separated by ';'."},
          "section": {"type": "string", "description": "Ordinance section(s), comma-separated."},
          "text": {"type": "string", "description": "Words to find in the relief requested."},
          "from": DATE, "to": DATE, "confirm": {"type": "boolean"}},
         ["town"]),
    tool("index_status", "Show indexing progress",
         "Shows saved progress of agenda indexing jobs and which meeting years are cached per town, and "
         "whether full-text search is available.",
         {"town": TOWN}),
    tool("search_index", "Search saved documents",
         "Full-text search over documents already saved on this computer (agendas, minutes, ordinances, "
         "rules). Returns matching pages with a snippet and link. Never fetches anything new.",
         {"query": S, "town": TOWN, "kind": {"type": "string",
                                             "enum": ["agenda", "minutes", "ordinance", "rules", "other"]}},
         ["query"]),
    tool("get_property_card", "Get an assessor property card",
         "Returns an assessor property card (location, map/lot, zone, land area, year built, building "
         "sub-areas, extra features, outbuildings, sales and assessment history; not owner mailing "
         "details) for an address or map/lot, one card per request, where the town's card site allows "
         "automated access (Vision). If several parcels match it lists them to choose from. Where the "
         "site doesn't allow it, returns the card site link and how to save cards by hand. Card values "
         "are the assessor's records, not a survey.",
         {"town": TOWN, "address": S, "map_lot": S}, ["town"]),
    tool("deadline", "Compute a filing deadline",
         "Computes the last day to file after a ZBA vote under New Hampshire law: motion for rehearing "
         "(RSA 677:2), superior court appeal (RSA 677:4), Housing Appeals Board (RSA 679:6) or appeal of an "
         "administrative decision (RSA 676:5). Counts calendar days from the day after the vote (RSA 21:35) "
         "and moves a weekend or NH legal holiday to the next business day. For a vote on an application or "
         "on a rehearing, also gives the date the minutes and written decision are due (5 business days, "
         "RSA 676:3, II). Returns the statute text and link. A calculation only, not legal advice.",
         {"vote_date": DATE, "type": {"type": "string",
                                      "enum": ["rehearing", "superior_court", "hab", "admin_appeal"]},
          "holidays": {"type": "array", "items": S,
                       "description": "Extra days the office is closed (YYYY-MM-DD)."}},
         ["vote_date", "type"]),
]


HOSTED_NOTE = ("The hosted service reads large parts of a town's archive during its nightly update, not on "
               "request, so this covers what is already saved. Try a narrower date range, or ask again "
               "tomorrow.")


# The hosted connector never reads files on the user's computer: describe only what it does there.
def hosted_tools(tools):
    out = copy.deepcopy(tools)
    for t in out:
        d = t["description"]
        d = d.replace(" (or of a PDF or Word file on this computer)", "")
        d = d.replace(" (an official https address, or a file path on this computer)", " from an official https address")
        d = d.replace("fetched once and then served from the local cache", "fetched once and then served from the cache")
        d = d.replace("Fetched once, then cached locally.", "Fetched once, then cached.")
        d = d.replace("and whether each is already saved locally", "and whether each is already saved")
        d = d.replace(" Large ranges return an estimate first and need confirm=true.", "")
        d = d.replace("Work is saved and resumable; large first-time jobs return an estimate and need confirm=true. ", "")
        d = d.replace("documents already saved on this computer", "documents already saved by the service")
        d = d.replace(" Needs the plugin's PDF reading tools or poppler.", "")
        t["description"] = d
        props = t["inputSchema"]["properties"]
        if "url" in props:
            props["url"]["description"] = "https address of the document on an official town source."
        props.pop("confirm", None)
    return out


if config.HOSTED:
    TOOLS = hosted_tools(TOOLS)


def call(name, a):
    fetch.start_budget(config.HOSTED_FETCH_BUDGET if config.HOSTED else None)
    if config.HOSTED and "confirm" in a:
        a = {**a, "confirm": False}
    res = _call(name, a)
    if config.HOSTED and isinstance(res, dict) and res.get("needs_confirm"):
        res = {k: v for k, v in res.items() if k != "needs_confirm"}
        res["message"] = HOSTED_NOTE
    return res


def _call(name, a):
    if name == "find_town_sources":
        return service.find_town_sources(a["town"])
    if name == "list_zba_meetings":
        return service.list_zba_meetings(a["town"], a.get("from"), a.get("to"), a.get("confirm", False))
    if name == "get_meeting_document":
        return service.get_meeting_document(a["town"], a["date"], a["type"])
    if name == "get_document_text":
        return service.get_document_text(a["url"], a.get("pages"))
    if name == "get_document_page":
        return service.get_document_page(a["url"], a["page"], a.get("region"), a.get("dpi", 150))
    if name == "search_zba_cases":
        return service.search_zba_cases(a["town"], a.get("street"), a.get("section"), a.get("text"),
                                        a.get("from"), a.get("to"), a.get("confirm", False))
    if name == "index_status":
        return service.index_status(a.get("town"))
    if name == "search_index":
        return service.search_index(a["query"], a.get("town"), a.get("kind"))
    if name == "get_property_card":
        return service.get_property_card(a["town"], a.get("address"), a.get("map_lot"))
    if name == "check_quotes":
        return service.check_quotes(a["quotes"])
    if name == "get_nh_statute":
        return service.get_nh_statute(a.get("section"))
    if name == "deadline":
        return service.deadline(a["vote_date"], a["type"], a.get("holidays"))
    raise KeyError(name)


def result_content(name, res):
    content = []
    if name == "get_document_page" and res.get("path"):
        data = Path(res["path"]).read_bytes()
        content.append({"type": "image", "data": base64.b64encode(data).decode(), "mimeType": "image/png"})
        res = {k: v for k, v in res.items() if k != "path"}
    content.append({"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1)})
    return content


def handle(msg):
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if not isinstance(params, dict):
        raise InvalidParams("params must be an object")
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nh-town-sources", "title": "NH town sources", "version": config.VERSION},
                "instructions": "Read-only access to New Hampshire towns' public zoning records: registry of "
                                "official sources, ZBA agendas and minutes, document pages and deadlines."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        spec = next((t for t in TOOLS if t["name"] == name), None)
        if spec is None:
            raise InvalidParams(f"Unknown tool: {name}")
        if config.HOSTED and isinstance(args, dict):
            args.pop("confirm", None)  # long jobs run in the nightly update, not on request
        problem = check_args(spec["inputSchema"], args)
        if problem:
            return {"content": [{"type": "text", "text": f"{problem} [invalid_arguments]"}], "isError": True}
        try:
            res = call(name, args)
            return {"content": result_content(name, res), "isError": False}
        except (fetch.FetchError, LookupError, ValueError, KeyError, pdf.ReadingToolsMissing, RuntimeError) as e:
            code = getattr(e, "code", type(e).__name__)
            return {"content": [{"type": "text", "text": f"{e} [{code}]"}], "isError": True}
        except Exception as e:  # report, don't crash the server
            traceback.print_exc(file=sys.stderr)
            return {"content": [{"type": "text", "text": f"Internal error: {type(e).__name__}: {e}"}],
                    "isError": True}
    if mid is None:
        return None  # notification
    raise NotImplementedError(method)


def respond(msg):
    """The JSON-RPC response for one message, or None for a notification."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
    mid = msg.get("id")
    try:
        res = handle(msg)
        if mid is None:
            return None
        return {"jsonrpc": "2.0", "id": mid, "result": res}
    except InvalidParams as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": str(e)}}
    except NotImplementedError as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {e}"}}
    except Exception as e:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(e)}}


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        out = respond(msg)
        if out is None:
            continue
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()

if __name__ == "__main__":
    main()

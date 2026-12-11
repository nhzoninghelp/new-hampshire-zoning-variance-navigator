"""Platforms this plugin links to but does not open itself.

Their robots.txt asks Anthropic's agents (ClaudeBot, anthropic-ai) not to fetch, or the listing
sits behind an admin address the town's robots.txt rules out. The plugin gives the user the
right address and reads the files they save or the single document links they paste.
"""

GUIDES = {
    "civicclerk": {
        "why": "The CivicClerk portal's robots.txt asks Anthropic's agents not to fetch it.",
        "how_to": ["Open the portal link in your browser and pick the meeting.",
                   "Download the agenda, minutes or notice of decision (PDF) into the case folder's "
                   "inputs/records/ folder.",
                   "Then ask Claude to read the saved files."],
    },
    "ecode360": {
        "why": "eCode360's robots.txt asks Anthropic's agents not to fetch it, and its terms allow "
               "personal use only.",
        "how_to": ["Open the code link in your browser and go to the zoning chapter.",
                   "Use the site's Print or Download button to save the chapter (or the sections you "
                   "need) as PDF into the case folder's inputs/ordinance/ folder.",
                   "Note the 'current through' or amendment date shown on the page.",
                   "Then ask Claude to read the saved file. It stays on your computer."],
    },
    "civicplus_documentcenter": {
        "why": "The folder listing loads from an admin address that the town's robots.txt rules out. "
               "Single documents (DocumentCenter/View/...) can be opened.",
        "how_to": ["Open the folder link for the year in your browser.",
                   "Copy the links of the decisions you need (they look like .../DocumentCenter/View/1234/...) "
                   "and paste them to Claude, or save the PDFs into the case folder's inputs/records/ folder."],
    },
}


def describe(cfg, years=None):
    """A link-out note for one archive or ordinance entry from the registry."""
    g = GUIDES.get(cfg.get("adapter"), {"why": "This site is not opened automatically.",
                                        "how_to": ["Open the link in your browser and save what you need."]})
    out = {"platform": cfg.get("adapter"), "url": cfg.get("url"), "automatic": False, **g}
    if cfg.get("folders") and years:
        out["folders"] = {str(y): cfg["folders"][str(y)] for y in years if str(y) in cfg["folders"]}
    for k in ("note", "years", "edition"):
        if cfg.get(k):
            out[k] = cfg[k]
    return out

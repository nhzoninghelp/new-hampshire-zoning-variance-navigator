"""The plugin folder must pass the Claude directory's automatic text check.

A port of the rules that refused earlier submissions: no addresses outside the plugin README,
LICENSE and plugin.json address fields; no command wording, variables, options, code blocks or
markdown links; only md/json/LICENSE files plus the icon named in plugin.json.
"""

import json
import re
import struct
import unittest
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent / "plugin"
LINK_FIELDS = {"homepage", "repository", "documentationUrl", "supportUrl", "privacyPolicyUrl", "url", "icon"}
ADDRESS = [
    ("web address", r"https?://|\bwww\."),
    ("domain", r"\b[a-z0-9-]+(\.[a-z0-9-]+)*\.(it|com|org|net|gov|edu|io|eu|us|info|app|dev|ai|md|json|py|pdf|png)\b"),
    ("email", r"[\w.+-]+@[\w-]+\.[\w.-]+"),
]
COMMAND = [
    ("download", r"\bdownload"), ("link wording", r"\blinks?\b|\blinked\b"), ("install", r"\binstall"),
    ("package or shell tool", r"\b(npm|npx|pnpm|yarn|bunx|pip|pipx|uvx|brew|apt|apt-get|curl|wget|sudo|chmod|bash|powershell|python3?)\b"),
    ("git command", r"\bgit (clone|pull|push|checkout)\b"), ("variable", r"\$[A-Za-z_]{2,}|\$\{"),
    ("settings or credentials", r"\.mcp\.json|settings(\.local)?\.json|\.env\b|\bcredentials?\b|\bsettings?\b|\btokens?\b|api key"),
    ("hooks or agents", r"\bhooks?\b|SessionStart|PreToolUse|PostToolUse|UserPromptSubmit|\bagents?\b|CLAUDE\.md|AGENTS\.md"),
    ("script or shell", r"\bscripts?\b|\bshell\b|\bterminal\b|command line"), ("option", r"(^|\s)--[a-z][a-z-]+"),
    ("character code", r"&#\d+;|&[a-z]{2,8};"), ("page code", r"\b(window|document|location|navigator)\.[a-z]"),
    ("markdown link", r"\[[^\]\n]*\]\([^)\n]*\)"), ("query", r"\?[a-z]+="),
]
CASE_SENSITIVE = {"email", "variable"}


def strings(v, key=""):
    if isinstance(v, str):
        return [] if key in LINK_FIELDS else [v]
    if isinstance(v, list):
        return [s for x in v for s in strings(x, key)]
    if isinstance(v, dict):
        return [s for k, x in v.items() for s in strings(x, k)]
    return []


def findings():
    manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8"))
    icon = manifest.get("icon")
    out = []
    for p in sorted(PLUGIN.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(PLUGIN).as_posix()
        if rel == icon:
            continue
        if p.suffix not in (".md", ".json") and p.name != "LICENSE":
            out.append((rel, 0, "file type", p.name))
            continue
        raw = p.read_text("utf-8")
        text = "\n".join(strings(json.loads(raw))) if p.suffix == ".json" else raw
        open_text = rel in ("README.md", "LICENSE")
        rules = ([] if open_text else ADDRESS) + ([] if rel == "LICENSE" else COMMAND)
        for i, line in enumerate(text.split("\n"), 1):
            probe = re.sub(r"https?://\S+", "", line) if open_text else line
            for label, rx in rules:
                if re.search(rx, probe, 0 if label in CASE_SENSITIVE else re.I):
                    out.append((rel, i, label, line.strip()[:100]))
        if p.suffix == ".md":
            lines = raw.split("\n")
            for i, line in enumerate(lines):
                if re.match(r"\s*(```|~~~)", line) or (re.match(r"( {4}|\t)\S", line) and i and not lines[i - 1].strip()):
                    out.append((rel, i + 1, "code block", line.strip()[:100]))
    return out


# Address-like words in the plugin at its first publication. Once live, an update that "names a
# new web address" is refused (the check counts paths, at-sign ids and names with an ending), so
# adding to this list means the update may need an appeal.
KNOWN_ADDRESS_LIKE = {
    'analysis/criteria-selfcheck',
    '.claude-plugin/icon.png',
    '/',
    '//github.com/nhzoninghelp/new-hampshire-zoning-variance-navigator',
    '//mcp.nhzoninghelp.com/mcp',
    '//nhzoninghelp.com',
    '//nhzoninghelp.com/contact',
    '//nhzoninghelp.com/privacy',
    '1-1/2031',
    'analysis/',
    'analysis/application-review',
    'analysis/board-profile',
    'analysis/hearing-review',
    'analysis/plan-findings',
    'analysis/relief-needed',
    'and/or',
    'data/',
    'data/abutters',
    'data/neighborhood',
    'data/prior-cases',
    'e.g',
    'engineer/',
    'engineer/engagement-checklist',
    'engineer/findings',
    'engineer/questions',
    'exhibits/',
    'exhibits/exhibits',
    'exports/',
    'exports/verification_vN',
    'grant/deny',
    'hearing/',
    'hearing/correct-the-record',
    'hearing/outline',
    'inputs/',
    'inputs/<file>',
    'inputs/cards/',
    'inputs/ordinance/',
    'letters/',
    'letters/mailing-labels',
    'letters/abutter-explanation',
    'letters/support-letter',
    'main/',
    'main/criteria',
    'main/motion',
    'map/lot',
    'map/lot.',
    'p.N',
    'records/',
    'records/ordinance-<edition>',
    'records/property-history',
    'sources/',
    'sources/sources',
    'yes/no.',
}
ADDRESS_LIKE = re.compile(r"[\w@/<>.-]*[@/][\w@/<>.-]*|[\w@/<>-]+(?:\.[A-Za-z][\w-]*)+")


class PluginPolicy(unittest.TestCase):
    def test_text_passes_directory_check(self):
        found = findings()
        self.assertFalse(found, "\n" + "\n".join(f"{r}:{n} [{lab}] {t}" for r, n, lab, t in found))

    def test_no_new_address_like_words(self):
        found = set()
        for p in PLUGIN.rglob("*"):
            if p.is_file() and (p.suffix in (".md", ".json") or p.name == "LICENSE"):
                found |= set(ADDRESS_LIKE.findall(p.read_text("utf-8")))
        self.assertEqual(sorted(found - KNOWN_ADDRESS_LIKE), [])

    def test_sizes_and_readme_length(self):
        for p in PLUGIN.rglob("*"):
            if p.is_file():
                self.assertLess(p.stat().st_size, 256 * 1024, p.name)
        self.assertGreaterEqual(len((PLUGIN / "README.md").read_text("utf-8").split()), 40)

    def test_icon(self):
        icon = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8")).get("icon")
        self.assertTrue(icon, "plugin.json names no icon")
        data = (PLUGIN / icon).read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        w, h = struct.unpack(">II", data[16:24])
        self.assertTrue(w == h and 512 <= w <= 2048, (w, h))

    def test_connector_is_https(self):
        servers = json.loads((PLUGIN / ".mcp.json").read_text("utf-8"))
        servers = servers.get("mcpServers", servers)
        for name, s in servers.items():
            self.assertEqual(s.get("type"), "http", name)
            self.assertTrue(s.get("url", "").startswith("https://"), name)
            self.assertNotIn("command", s, name)

    def test_no_version_field(self):
        manifest = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text("utf-8"))
        self.assertNotIn("version", manifest)


if __name__ == "__main__":
    unittest.main()

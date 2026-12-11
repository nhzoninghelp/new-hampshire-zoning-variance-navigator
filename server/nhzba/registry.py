"""Town registry: one JSON file per town with official URLs. Public entries ship with the
plugin; local entries (a user's own additions) override public ones with the same id."""

import json
import re

from . import config


def _norm(name):
    return re.sub(r"[^a-z]", "", (name or "").lower().replace("town of", "").replace("city of", ""))


def _load_dir(d, origin):
    out = {}
    for f in sorted(d.glob("*.json")):
        try:
            e = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError) as ex:
            out[f.stem] = {"id": f.stem, "_error": f"registry file {f.name} is not valid JSON: {ex}"}
            continue
        e["_origin"] = origin
        out[e.get("id", f.stem)] = e
    return out


def all_towns():
    towns = _load_dir(config.PUBLIC_REGISTRY_DIR, "public")
    for d in config.overlay_registry_dirs():
        towns.update(_load_dir(d, "local"))
    return towns


def find(town):
    """Return the registry entry for a town name or id, or None."""
    key = _norm(town)
    for tid, e in all_towns().items():
        if key in (_norm(tid), _norm(e.get("name"))):
            return e
    return None


def require(town):
    e = find(town)
    if not e:
        raise LookupError(f"{town} is not in the town registry. Find the town's official pages "
                          f"(zoning ordinance, ZBA agendas and minutes) and confirm them with the user.")
    if "_error" in e:
        raise LookupError(e["_error"])
    return e


def public_view(e):
    """Entry without internal fields, for tool output."""
    return {k: v for k, v in e.items() if not k.startswith("_")} | {"registry_origin": e.get("_origin")}

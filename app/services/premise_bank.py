"""Picks each story's premise in code, so variety never depends on the model."""
import json
import random
from pathlib import Path

_TEMPLATES = Path(__file__).parent.parent / "templates"
_PREMISES_PATH = _TEMPLATES / "premises.json"
_BANK = json.loads(_PREMISES_PATH.read_text())
LEGENDS = json.loads((_TEMPLATES / "legends.json").read_text())["legends"]
LEGEND_FORMAT = "legend"
# Legends read like a told tale: to the viewer, or as a folktale about someone.
_LEGEND_POVS = ["second_person", "third_person"]

# The first telling of a legend is the classic one. When the bank runs out and a
# legend comes back, it returns from an angle it has not been told from yet.
FIRST_ANGLE = "classic"
LEGEND_ANGLES = {
    FIRST_ANGLE: "The classic telling: an ordinary person meets the legend on one ordinary night.",
    "broke_the_rule": "The night someone knew the rule and broke it anyway, and why they did it.",
    "kept_the_rule": "Someone who kept the rule perfectly all night, and what surviving cost them.",
    "first_night": "How the legend began: the very first night, before anyone had a rule for it.",
    "skeptic": "Someone who laughed at the legend and went out to prove it false.",
    "tonight": "The legend in today's world (a phone, a night shift, a delivery ride), with its old rule unchanged.",
    "witness": "Someone who watched it happen to another person and could not stop it.",
    "rescue": "Someone who goes after a person the legend has already taken.",
    "bargain": "Someone who tries to use the legend, or strike a deal with it.",
}
_REPEAT_ANGLES = [angle for angle in LEGEND_ANGLES if angle != FIRST_ANGLE]


def _fresh(pool: list[str], recent_values: list[str], rng: random.Random) -> str:
    """Choose from pool, excluding as many recent values as possible (newest first wins)."""
    remaining = list(pool)
    for value in recent_values:
        if value in remaining and len(remaining) > 1:
            remaining.remove(value)
    return rng.choice(remaining)


def legends_for(niche: str) -> list[dict]:
    return [legend for legend in LEGENDS if niche in legend["niches"]]


def pick_premise(niche: str, recent: list[dict] | None = None, rng: random.Random | None = None) -> dict:
    """Retell a real legend when the niche has any; otherwise build an original premise."""
    if legends_for(niche):
        return pick_legend_premise(niche, recent, rng)
    return pick_original_premise(niche, recent, rng)


def pick_legend_premise(niche: str, recent: list[dict] | None = None, rng: random.Random | None = None) -> dict:
    """A legend nobody has heard from this channel lately, in any niche (newest first)."""
    rng = rng or random
    recent = [p for p in (recent or []) if isinstance(p, dict)]
    pool = legends_for(niche)
    by_name = {legend["name"]: legend for legend in pool}
    name = _fresh(list(by_name), [p.get("legend") for p in recent], rng)
    legend = by_name[name]
    pov = _fresh(list(_LEGEND_POVS), [p.get("pov") for p in recent[:1]], rng)
    return {
        "niche": niche,
        "legend": legend["name"],
        "origin": legend["origin"],
        # setting/threat keep older readers of stored premises working.
        "setting": f"{legend['origin']} folklore",
        "threat": legend["name"],
        "protagonist": "",
        "pov": pov,
        "format": LEGEND_FORMAT,
        "ending": "",
        "angle": pick_angle(name, recent, rng),
    }


def pick_angle(legend_name: str, recent: list[dict], rng: random.Random | None = None) -> str:
    """Classic the first time; after that, the angle this legend has gone longest without."""
    told = [p.get("angle") or FIRST_ANGLE for p in recent if isinstance(p, dict) and p.get("legend") == legend_name]
    if not told:
        return FIRST_ANGLE
    return _fresh(list(_REPEAT_ANGLES), told, rng or random)


def legend_details(premise: dict) -> dict | None:
    """The legend behind a premise, or None for an original story."""
    name = (premise or {}).get("legend")
    return next((legend for legend in LEGENDS if legend["name"] == name), None)


def pick_original_premise(niche: str, recent: list[dict] | None = None, rng: random.Random | None = None) -> dict:
    """Return a premise whose setting + threat pair is unused in `recent` (newest first)."""
    rng = rng or random
    recent = [p for p in (recent or []) if isinstance(p, dict)]
    niche_bank = _BANK["niches"].get(niche) or _BANK["niches"]["horror"]
    same_niche = [p for p in recent if p.get("niche") == niche]

    used_pairs = {(p.get("setting"), p.get("threat")) for p in same_niche}
    setting = _fresh(niche_bank["settings"], [p.get("setting") for p in same_niche], rng)
    threat = _fresh(niche_bank["threats"], [p.get("threat") for p in same_niche], rng)
    if (setting, threat) in used_pairs:
        unused = [
            (s, t) for s in niche_bank["settings"] for t in niche_bank["threats"]
            if (s, t) not in used_pairs
        ]
        if unused:
            setting, threat = rng.choice(unused)

    pov = _fresh(list(_BANK["pov"]), [p.get("pov") for p in recent[:2]], rng)
    story_format = _fresh(list(_BANK["formats"]), [p.get("format") for p in recent[:2]], rng)
    ending = _fresh(list(_BANK["endings"]), [p.get("ending") for p in recent[:3]], rng)
    protagonist = _fresh(_BANK["protagonists"], [p.get("protagonist") for p in recent[:6]], rng)
    return {
        "niche": niche,
        "setting": setting,
        "threat": threat,
        "protagonist": protagonist,
        "pov": pov,
        "format": story_format,
        "ending": ending,
    }


def describe_premise(premise: dict, include_ending: bool = True) -> str:
    """Render a premise as the mandatory prompt block."""
    legend = legend_details(premise)
    if legend:
        return "\n".join([
            f"* Legend to retell: {legend['name']} ({legend['origin']} folklore)",
            f"* The lore: {legend['lore']}",
            f"* The rule people pass on: {legend['rule']}",
            f"* Narration: {_BANK['pov'][premise['pov']]}",
            f"* Angle: {LEGEND_ANGLES.get(premise.get('angle') or FIRST_ANGLE, LEGEND_ANGLES[FIRST_ANGLE])}",
            "* Protagonist: one ordinary person who belongs where this legend is told, with a "
            "local name and one concrete detail. Keep the legend's own details accurate.",
        ])
    lines = [
        f"* Setting: {premise['setting']}",
        f"* Central threat: {premise['threat']}",
        f"* Protagonist: {premise['protagonist']}",
        f"* Narration: {_BANK['pov'][premise['pov']]}",
        f"* Story format: {_BANK['formats'][premise['format']]}",
    ]
    if include_ending:
        lines.append(f"* Ending type: {_BANK['endings'][premise['ending']]}")
    return "\n".join(lines)

"""Choose a double-foot transport carriage and verify the first locked article.

Distances come from the card's own source-edge trace.  A foot is recorded by
its source row (Y) and by how far its toe protrudes past the carriage zero
line.  The carriage advances from the observation-frame entry side, so a foot
contacts the fragment after ``edge_distance - protrusion`` millimetres.  The
first contact stops the carriage; the other foot's remaining gap is the spread
of those travel values and must not exceed two millimetres for the floating
foot to take it up.
"""
from image_lab.validation import Invalid, integer, number, object_value, timestamp

CLEARANCE_LIMIT_MM = 2.0
TOLERANCE_MM = 0.5
EPSILON = 1e-9

DEFAULT_SPECS = {
    "A": ({"row": 172, "protrusion_mm": 0.0}, {"row": 252, "protrusion_mm": 0.8}),
    "B": ({"row": 132, "protrusion_mm": 2.0}, {"row": 302, "protrusion_mm": 0.0}),
}

STATUS_LABELS = {"pending": "待核", "accepted": "验收", "rejected": "退回"}


def _round(value):
    return round(float(value), 3) + 0.0


def _foot(value, size):
    width, height = size
    if isinstance(value, (list, tuple)):
        if len(value) != 2:
            raise Invalid("每只脚须给出原行Y和脚尖前突毫米")
        row, protrusion = value
    else:
        value = object_value(value, "脚")
        row = value.get("row", value.get("y"))
        protrusion = value.get("protrusion_mm", value.get("mm", value.get("protrusion")))
    return {
        "row": integer(row, "脚的原行Y", 0, height - 1),
        "protrusion_mm": number(protrusion, "脚尖前突", 0, 1000),
    }


def specs(value, size):
    """Validate the two double-foot carriages, falling back to the machine set."""
    if value is None:
        return {name: [dict(foot) for foot in feet] for name, feet in DEFAULT_SPECS.items()}
    value = object_value(value, "托架档")
    if set(value) != {"A", "B"}:
        raise Invalid("请给出A、B两副双脚滑架")
    result = {}
    for name in ("A", "B"):
        feet = value[name]
        if not isinstance(feet, (list, tuple)) or len(feet) != 2:
            raise Invalid("每副滑架须有两脚")
        result[name] = [_foot(foot, size) for foot in feet]
    return result


def analyse(outline, config, specification):
    """Evaluate both carriages against the saved source outline."""
    rows = {row["y"]: row for row in outline}
    scale = config["mm_per_px"]
    result = {}
    for name, feet in specification.items():
        evaluated = []
        readings = []
        reasons = []
        for position, foot in enumerate(feet, 1):
            entry = rows.get(foot["row"])
            reading = None
            if entry is not None and entry.get("offset_px") is not None:
                reading = entry["offset_px"] * scale
            readings.append(reading)
            travel = None if reading is None else reading - foot["protrusion_mm"]
            evaluated.append({
                "row": foot["row"],
                "protrusion_mm": _round(foot["protrusion_mm"]),
                "reading_mm": None if reading is None else _round(reading),
                "travel_mm": None if travel is None else _round(travel),
            })
            if reading is None:
                reasons.append(f"脚{position}（原行 {foot['row']}）没有实读")
            elif travel <= EPSILON:
                reasons.append(f"脚{position}（原行 {foot['row']}）装样时已碰片")
        span = _round(abs(feet[0]["row"] - feet[1]["row"]) * scale)
        travel = clearance = None
        if all(reading is not None for reading in readings):
            travels = [reading - foot["protrusion_mm"] for reading, foot in zip(readings, feet)]
            travel = min(travels)
            clearance = max(travels) - min(travels)
            if clearance > CLEARANCE_LIMIT_MM + EPSILON:
                reasons.append(
                    f"锁停余隙 {_round(clearance):.2f} mm 超过 {CLEARANCE_LIMIT_MM:g} mm")
        result[name] = {
            "bracket": name,
            "feet": evaluated,
            "span_mm": span,
            "clearance_mm": None if clearance is None else _round(clearance),
            "travel_mm": None if travel is None else _round(travel),
            "usable": not reasons,
            "reasons": reasons,
        }
    return result


def _dominates(candidate, current):
    """Candidate is no worse on span and clearance, and better on one."""
    span_ok = candidate["span_mm"] >= current["span_mm"] - EPSILON
    clearance_ok = candidate["clearance_mm"] <= current["clearance_mm"] + EPSILON
    better = (candidate["span_mm"] > current["span_mm"] + EPSILON
              or candidate["clearance_mm"] < current["clearance_mm"] - EPSILON)
    return span_ok and clearance_ok and better


def choose(analysis):
    order = list(analysis)
    usable = [name for name in order if analysis[name]["usable"]]
    if not usable:
        return {"bracket": None, "message": "两副滑架都不能用，未开托架单"}
    chosen = usable[0]
    for other in usable[1:]:
        if _dominates(analysis[other], analysis[chosen]):
            chosen = other
    if len(usable) == 1:
        message = f"仅 {chosen} 档可用"
    elif chosen == usable[0]:
        message = f"{chosen}、{usable[1]} 两档互有长短，保留 {chosen}"
    else:
        message = f"{chosen} 档两项都不差且一项更好，采用 {chosen}"
    return {"bracket": chosen, "message": message}


def record(focus, travel, status, note, card=None, revision=None, reading=None, difference=None):
    return {
        "status": status,
        "status_label": STATUS_LABELS[status],
        "card": card,
        "card_revision": revision,
        "row": focus,
        "reading_mm": None if reading is None else _round(reading),
        "travel_mm": None if travel is None else _round(travel),
        "difference_mm": None if difference is None else _round(difference),
        "tolerance_mm": TOLERANCE_MM,
        "checked_at": timestamp(),
        "note": note,
    }


def pending_record(ticket, note, card=None):
    return record(ticket["focus"], ticket["travel_mm"], "pending", note, card=card)


def ticket_for(config, analysis, chosen):
    row = analysis[chosen]
    return {
        "bracket": chosen,
        "span_mm": row["span_mm"],
        "clearance_mm": row["clearance_mm"],
        "travel_mm": row["travel_mm"],
        "focus": config["focus"],
        "mm_per_px": config["mm_per_px"],
        "feet": row["feet"],
        "signed_at": timestamp(),
        "return": None,
        "verification": record(config["focus"], row["travel_mm"], "pending", "尚未选择独立回件"),
    }


def select_return(ticket, return_card, pending=True):
    ticket["return"] = {
        "card": return_card["id"],
        "name": return_card["name"],
        "selected_at": timestamp(),
    }
    note = "已改选回件，待确认" if pending else "待确认首件"
    ticket["verification"] = pending_record(ticket, note, card=return_card["id"])


def verify(ticket, return_card, return_outline):
    """Read only the signed row from the independent return card."""
    focus = ticket["focus"]
    entry = next((row for row in return_outline if row["y"] == focus), None)
    if entry is None or entry.get("offset_px") is None:
        return record(focus, ticket["travel_mm"], "pending", "该行没有实读",
                      card=return_card["id"], revision=return_card["revision"])
    reading = entry["offset_px"] * return_card["settings"]["mm_per_px"]
    difference = abs(reading - ticket["travel_mm"])
    if difference <= TOLERANCE_MM + EPSILON:
        status = "accepted"
        note = f"与锁停行程相差 {_round(difference):.2f} mm，在 {TOLERANCE_MM:g} mm 以内"
    else:
        status = "rejected"
        note = f"与锁停行程相差 {_round(difference):.2f} mm，超过 {TOLERANCE_MM:g} mm"
    return record(focus, ticket["travel_mm"], status, note,
                  card=return_card["id"], revision=return_card["revision"],
                  reading=reading, difference=difference)


def view(card, outline):
    stored = card.get("bracket") or {}
    specification = specs(stored.get("specs"), (card["width"], card["height"]))
    analysis = analyse(outline, card["settings"], specification)
    return {
        "specs": specification,
        "analysis": analysis,
        "choice": choose(analysis),
        "ticket": stored.get("ticket"),
    }

#!/usr/bin/env python3
"""Fire visual acceptance: checks the contract's `Appearance` table and computes it over real screen measurements.

Usage: python3 appearance.py contract <contract.md> [--platform <id>]
       python3 appearance.py measurements <contract.md> <measurements.json>... [--commit <SHA>]

`contract`, at the contract gate of a visual ticket: the `Appearance` table in `## Context` has the columns
`| mode | element | property | class | value | source |`, with `| view |` in front when the ticket has more than one
screen (sheet, dialog); every row has class `fixed`, `relative` or `free`; `fixed` of a measured property has a readable
value; `relative` has a relation from the closed list; `free` has value `-`; a `no source` value has an `open gap`;
`minimum target` is `fixed` with a number; `typography` counts as `font`. The `- variants:` line in `## Context` exists,
uses only listed dimensions and covers every mode in the table. With `--platform`, each declared dimension is
reproducible by the platform (`- reproducible variants:` line of `## Visual validation` in `platforms/<id>.md`) or has
the line `- open gap: variant not reproducible: <dimension> ...`. Prints the rows QA judges from the capture (property
outside the measured list) as `from the capture: ...`, without failing.

`measurements`, over the `fire-measurements/1` files QA writes per variant: computes each `fixed` and `relative` row in
each file of the variant it applies to (`mode` equal to the variant's, or `all`; with the `view` column, only in the
files of the row's view, and `all` or `-` apply to all), the integrity checks (truncated text, overlap of more than
4 pt/dp, outside the safe area, touch target below the platform minimum or the `minimum target` the table declares on
the container) and the coverage of the declared variants. Integrity only judges the ticket scope: the elements the
file's rows cite, with their descendants; an overlap counts when one of the two is in scope, and an earlier defect
outside it does not fail. Element, mode, view and variant value are compared ignoring accents and case (`padrão` =
`padrao`). The row's element is the file key or, without it, a `group`: the row applies to each member. With
`--commit`, each file must have that `commit`.

Output: one line per problem, or `ok`, and last `result: approved|failed`. Exits with 0 (approved), 1 (failed) or 2
(wrong usage, unreadable file or contract without the `class` column). Writes nothing.

Format `fire-measurements/1` (JSON; measurements in pt on iOS and dp on Android, window coordinates, origin at the top
left; sRGB colors 0–255):

    {"format": "fire-measurements/1", "commit": "<SHA>", "platform": "ios|android|macos",
     "variant": {"mode": "glass", "system": "iOS 27.2"}, "view": "<screen>", "capture": "evidence/rNN-<name>.png",
     "screen": {"width": 402, "height": 874},
     "safe_area": {"top": 62, "bottom": 34, "left": 0, "right": 0},
     "elements": {"<name>": {"frame": [x, y, width, height], "role": "container|control|text|image|system",
                              "parent": "<name>", "color": [r, g, b], "text_color": [r, g, b], "radius": 25,
                              "font": {"size": 16, "weight": "semibold"}, "truncated": false,
                              "content": [width, height], "group": "<category>"}}}

`view` is the screen measured in the file, with its name in the table's `view` column; when the table has the column,
every file needs one of its views. Without the column, the table covers a single screen and the field is optional.
`parent` is the element's container (without it, the screen). The container may carry its own `safe_area`, the inset
the system reports to the view (`safeAreaInsets`, `WindowInsets`); without it, the part of the container outside the
screen's safe area is used. `role: system` (grabber, status bar) is left out of the checks. A `text` element needs
`truncated`; `content` is the size of the scrollable content. `group`, optional, is the category the table uses as
element (`icon button`, `action capsule`)."""
from __future__ import annotations

import copy
import json
import re
import sys
import unicodedata
from pathlib import Path

PLATFORMS = Path(__file__).resolve().parents[1] / "platforms"
FORMAT = "fire-measurements/1"
CLASSES = ("fixed", "relative", "free")
DIMENSIONS = ("mode", "system", "screen", "font", "language", "theme")
COLUMNS = ["mode", "element", "property", "class", "value", "source"]
ROLES = ("container", "control", "text", "image", "system")
MINIMUM_TARGET = {"ios": 44.0, "android": 48.0, "macos": 0.0}  # macOS: only the `minimum target` of the contract
TOL_GEOMETRY, TOL_COLOR, TOL_FONT, SLACK = 1.0, 2.0, 0.5, 0.5
# Minimum overlap depth: the touch area extended to the platform minimum (Compose, 48 dp) and the text line box
# go up to 4 dp over the neighbor without visible overlap (Android probe, 2026-11-27).
OVERLAP = 4.0
SIDES = ("top", "bottom", "left", "right")
ALL = ("all", "-")

NAME = r'(?:"[^"]+"|“[^”]+”|`[^`]+`|[^"“`]+?)'
TOL = r"(?:\s*±\s*(?P<tol>\d+(?:[.,]\d+)?))?"
NUM = r"\d+(?:[.,]\d+)?"
NUMBER_VALUE = re.compile(rf"≈?\s*(?P<v>{NUM})\s*(?:pt|dp|px)?{TOL}")
RANGE_VALUE = re.compile(rf"≈?\s*(?P<a>{NUM})\s*[–-]\s*(?P<b>{NUM})\s*(?:pt|dp|px)?")
COLOR_VALUE = re.compile(rf"(?:rgb|sRGB)?\s*\(\s*(?P<r>\d+)\s*,\s*(?P<g>\d+)\s*,\s*(?P<b>\d+)\s*(?:,\s*[\d.]+\s*)?\){TOL}"
                       rf"|#(?P<hex>[0-9A-Fa-f]{{6}}){TOL.replace('tol', 'tolh')}")
FONT_VALUE = re.compile(rf"(?P<v>{NUM})\s*(?:pt|sp|dp)?\s+(?P<weight>[a-z]+)")
RELATIONS = (
    ("equal", re.compile(rf"equal to (?P<b>{NAME}){TOL}")),
    ("system", re.compile(rf"system margin(?:\s*\+\s*(?P<n>{NUM}))?{TOL}")),
    ("between", re.compile(rf"between (?P<a>{NAME}) and (?P<b>{NAME})")),
    ("aligned", re.compile(rf"aligned to (?P<b>{NAME}) by (?P<side>left|right|top|bottom){TOL}")),
    ("centered", re.compile(rf"centered in (?P<b>{NAME})(?P<vertical> vertically)?{TOL}")),
    ("order", re.compile(r"(?P<axis>vertical|horizontal) order: (?P<list>.+)")),
    ("width", re.compile(rf"fills available width(?: with margin (?P<n>{NUM}))?{TOL}")),
    ("fits", re.compile(r"fits without scrolling")),
)
# property -> accepted relations
PROPERTIES = {
    "width": ("equal", "width"), "height": ("equal",),
    **{f"{side} margin": ("equal", "system") for side in SIDES},
    "space to": ("equal",), "color": ("equal",), "text color": ("equal",), "radius": ("equal",),
    "font": ("equal",), "position": ("between", "aligned", "centered", "order"), "content": ("fits",),
    "minimum target": (),
}
# `typography` is the same property as `font`: once renamed, the row escaped the measurement.
ALIASES = {"typography": "font"}
VARIANT_GAP = re.compile(r"^- open gap: variant not reproducible: (\w+)", re.M)
GAP = re.compile(r"^- open gap: (.+)$", re.M)


class Usage(Exception):
    pass


def number(text: str) -> float:
    return float(text.replace(",", "."))


def name(text: str) -> str:
    return text.strip().strip('"“”`').strip()


def normalized(text: str | None) -> str:
    """Comparison form of names and values: no accents, no case, single spaces (`padrão` = `padrao`)."""
    decomposed = unicodedata.normalize("NFKD", name(text or ""))
    return " ".join("".join(c for c in decomposed if not unicodedata.combining(c)).casefold().split())


def section(text: str, title: str) -> str:
    parts = re.split(rf"^## {re.escape(title)}\s*$", text, maxsplit=1, flags=re.M)
    return parts[1].split("\n## ", 1)[0] if len(parts) == 2 else ""


def base_property(prop: str) -> tuple[str, str | None]:
    """`space to "B"` -> (`space to`, `B`); others -> (prop, None)."""
    if match := re.fullmatch(rf"space to (?P<b>{NAME})", prop, re.I):
        return "space to", name(match["b"])
    return ALIASES.get(prop.lower(), prop.lower()), None


class Row:
    def __init__(self, row_number: int, cells: list[str]):
        self.n = row_number
        self.view = cells[0] if len(cells) > len(COLUMNS) else None
        self.mode, self.element, self.property_name, self.class_name, self.value, self.font = cells[-len(COLUMNS):]
        self.element = name(self.element)
        self.base, self.target = base_property(self.property_name)

    def __str__(self) -> str:
        return f"line {self.n} ({self.mode} | {self.element} | {self.property_name})"

    def applies(self, mode: str | None, view: str | None = None) -> bool:
        return (normalized(self.mode) in ALL or normalized(self.mode) == normalized(mode)) and (
            self.view is None or normalized(self.view) in ALL or normalized(self.view) == normalized(view))

    def measurement(self) -> bool:
        return self.base in PROPERTIES


def cells(line: str) -> list[str]:
    return [c.strip().strip("`").strip() if c.strip().startswith("`") and c.strip().endswith("`") else c.strip()
            for c in line.strip().strip("|").split("|")]


def table(contract: str) -> list[Row]:
    """Rows of the `Appearance` table with the `class` column; raises `Usage` without it."""
    context = section(contract, "Context")
    lines = context.splitlines()
    for i, line in enumerate(lines):
        header = [c.lower() for c in cells(line)]
        if line.strip().startswith("|") and header in (COLUMNS, ["view", *COLUMNS]):
            matches: list[Row] = []
            for j, other_one in enumerate(lines[i + 1:], start=i + 2):
                if not other_one.strip().startswith("|"):
                    break
                parts = cells(other_one)
                if all(set(p) <= set("-: ") for p in parts):
                    continue
                if len(parts) != len(header):
                    raise Usage(f"Appearance table: row {j} with {len(parts)} columns, expected {len(header)}")
                matches.append(Row(j, parts))
            return matches
    raise Usage("contract without the Appearance table with the class column (| " + " | ".join(COLUMNS) + " |)")


def variants(contract: str) -> dict[str, list[str]] | None:
    """`- variants: mode: a, b; language: pt, es` -> {dimension: values}; `-` -> {}; missing -> None."""
    match = re.search(r"^- variants:\s*(.+?)\s*$", section(contract, "Context"), re.M)
    if match is None:
        return None
    if match[1] == "-":
        return {}
    declared_items: dict[str, list[str]] = {}
    for part in match[1].split(";"):
        dimension, _, values = part.partition(":")
        declared_items[dimension.strip().lower()] = [v.strip() for v in values.split(",") if v.strip()]
    return declared_items


def relation(text: str) -> tuple[str, re.Match[str]] | None:
    for kind, default in RELATIONS:
        if match := default.fullmatch(text.strip()):
            return kind, match
    return None


def fixed_value(line: Row):
    """Expected value of `fixed`: ("num", target, tol) | ("range", a, b) | ("color", rgb, tol) | ("font", size, weight)."""
    text = line.value.strip()
    if line.base in ("color", "text color"):
        if match := COLOR_VALUE.fullmatch(text):
            if match["hex"]:
                rgb = [int(match["hex"][i:i + 2], 16) for i in (0, 2, 4)]
                return "color", rgb, number(match["tolh"]) if match["tolh"] else TOL_COLOR
            return "color", [int(match[c]) for c in "rgb"], number(match["tol"]) if match["tol"] else TOL_COLOR
        return None
    if line.base == "font":
        if match := FONT_VALUE.fullmatch(text):
            return "font", number(match["v"]), match["weight"]
        return None
    if line.base in ("position", "content"):
        return None
    if line.base == "minimum target":
        match = NUMBER_VALUE.fullmatch(text)
        return ("num", number(match["v"]), 0.0) if match and not match["tol"] else None
    if match := RANGE_VALUE.fullmatch(text):
        return "range", number(match["a"]), number(match["b"])
    if match := NUMBER_VALUE.fullmatch(text):
        return "num", number(match["v"]), number(match["tol"]) if match["tol"] else TOL_GEOMETRY
    return None


def check_contract(contract: str, platform: str | None = None,
                      platforms: Path = PLATFORMS) -> tuple[list[str], list[str]]:
    """(problems, rows judged from the capture)."""
    problems: list[str] = []
    capture: list[str] = []
    gaps = "\n".join(GAP.findall(section(contract, "Decisions and gaps")))
    lines = table(contract)
    if not lines:
        problems.append("Appearance table without rows")
    for line in lines:
        if line.class_name not in CLASSES:
            problems.append(f"{line}: class {line.class_name!r}, expected fixed, relative or free")
            continue
        if line.value.strip().lower() == "no source":
            if line.element not in gaps and line.property_name not in gaps:
                problems.append(f"{line}: no source value without an `open gap` that cites the element or the property")
            continue
        if line.class_name == "free":
            if line.value.strip() != "-":
                problems.append(f"{line}: free with value {line.value!r}, expected -")
            continue
        if not line.measurement():
            if line.class_name == "relative":
                problems.append(f"{line}: relative on a property outside the measured list "
                                 f"({', '.join(PROPERTIES)}, space to <B>)")
            else:
                capture.append(f"from the capture: {line}")
            continue
        if line.class_name == "fixed":
            if fixed_value(line) is None:
                problems.append(f"{line}: unreadable fixed value {line.value!r}")
            continue
        found = relation(line.value)
        if found is None:
            problems.append(f"{line}: relative without a relation from the closed list: {line.value!r}")
        elif found[0] not in PROPERTIES[line.base]:
            problems.append(f"{line}: relation {found[0]!r} does not apply to {line.base!r}")
    declared_items = variants(contract)
    if declared_items is None:
        problems.append("## Context without the line `- variants:` (use `- variants: -` without variants)")
        declared_items = {}
    for dimension, values in declared_items.items():
        if dimension not in DIMENSIONS:
            problems.append(f"variants: dimension {dimension!r} not in the list ({', '.join(DIMENSIONS)})")
        elif not values:
            problems.append(f"variants: {dimension} without a value")
    modes = sorted({l.mode for l in lines if l.mode.lower() not in ALL})
    if outside := [m for m in modes if m not in declared_items.get("mode", [])]:
        problems.append(f"variants: table mode missing from `- variants: mode: ...`: {', '.join(outside)}")
    if platform:
        reproduces = reproducible(platform, platforms)
        with_gap = set(VARIANT_GAP.findall(section(contract, "Decisions and gaps")))
        for dimension in declared_items:
            if dimension in DIMENSIONS and dimension not in reproduces and dimension not in with_gap:
                problems.append(f"variants: {dimension} is not reproducible on {platform} and has no "
                                 f"`- open gap: variant not reproducible: {dimension} (decides: human)`")
    return problems, capture


def reproducible(platform: str, platforms: Path = PLATFORMS) -> set[str]:
    if not re.fullmatch(r"[a-z0-9-]+", platform):
        raise Usage(f"unreadable platform: {platform!r}")
    file = platforms / f"{platform}.md"
    if not file.is_file():
        raise Usage(f"platform without a profile: {file}")
    match = re.search(r"^- reproducible variants:\s*(.+?)\s*$", section(file.read_text(encoding="utf-8"),
                                                                         "Visual validation"), re.M)
    return {d.strip() for d in match[1].split(";")} if match else set()


# --- measurements --------------------------------------------------------------------------------------------


class Measurements:
    def __init__(self, path: Path):
        self.path = path
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise Usage(f"{path}: unreadable ({error})") from error
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise Usage(f"{path}: format other than {FORMAT}")
        self.data = data
        self.variant: dict[str, str] = {k: str(v) for k, v in (data.get("variant") or {}).items()}
        self.platform = data.get("platform")
        self.view = None if data.get("view") is None else str(data["view"])
        screen, safe = data.get("screen") or {}, data.get("safe_area") or {}
        try:
            self.width, self.height = float(screen["width"]), float(screen["height"])
            self.safe = {side: float(safe.get(side, 0)) for side in ("top", "bottom", "left", "right")}
        except (KeyError, TypeError, ValueError) as error:
            raise Usage(f"{path}: unreadable screen or safe_area ({error})") from error
        self.elements: dict[str, dict] = {}
        self.index: dict[str, str] = {}
        self.groups: dict[str, list[str]] = {}
        for key, element in (data.get("elements") or {}).items():
            frame = element.get("frame") if isinstance(element, dict) else None
            if not (isinstance(frame, list) and len(frame) == 4 and all(isinstance(v, (int, float)) for v in frame)):
                raise Usage(f"{path}: element {key!r} without frame [x, y, width, height]")
            self.elements[name(key)] = element
            self.index.setdefault(normalized(key), name(key))
            if isinstance(element.get("group"), str) and element["group"].strip():
                self.groups.setdefault(normalized(element["group"]), []).append(name(key))

    def __str__(self) -> str:
        return self.path.name

    def find(self, key: str | None) -> str | None:
        """The key of the element with this name, compared ignoring accents and case, or None."""
        return key if key in self.elements else self.index.get(normalized(key))

    def members(self, key: str) -> list[str]:
        """The element with this name or, without it, the elements of the `group` with this name."""
        found = self.find(key)
        return [found] if found else list(self.groups.get(normalized(key), []))

    def frame(self, key: str) -> tuple[float, float, float, float] | None:
        """(left, top, right, bottom)."""
        key = self.find(key)
        if key is None:
            return None
        x, y, w, h = self.elements[key]["frame"]
        return x, y, x + w, y + h

    def parent(self, key: str) -> tuple[float, float, float, float]:
        parent = self.elements.get(self.find(key) or "", {}).get("parent")
        return self.frame(name(parent)) if parent and name(parent) in self.elements else (0, 0, self.width, self.height)

    def system_inset(self, key: str, side: str) -> float:
        """Safe area inset in the element's parent, on the given side: the `safe_area` the parent declares (what the
        system reports to the view, like `safeAreaInsets`) or, without it, the parent's part outside the screen's safe area."""
        parent = self.find(self.elements.get(self.find(key) or "", {}).get("parent")) or ""
        declared_item = self.elements.get(parent, {}).get("safe_area")
        if isinstance(declared_item, dict) and isinstance(declared_item.get(side), (int, float)):
            return float(declared_item[side])
        e, t, d, b = self.parent(key)
        s = self.safe
        return max(0.0, {"top": s["top"] - t, "bottom": b - (self.height - s["bottom"]),
                         "left": s["left"] - e, "right": d - (self.width - s["right"])}[side])

    def ancestors(self, key: str) -> set[str]:
        seen: set[str] = set()
        while (parent := self.elements.get(key, {}).get("parent")) and name(parent) not in seen:
            key = name(parent)
            seen.add(key)
        return seen


def margin(m: Measurements, key: str, side: str) -> float | None:
    f = m.frame(key)
    if f is None:
        return None
    e, t, d, b = m.parent(key)
    return {"top": f[1] - t, "bottom": b - f[3], "left": f[0] - e, "right": d - f[2]}[side]


def space(m: Measurements, a: str, b: str) -> float | None:
    """Distance from A to B on the axis where one comes after the other: with the projections overlapping on a single
    axis, the distance is on the other one; otherwise, the axis with the larger distance between centers. A 44 pt button
    above a screen-wide field used to get the horizontal axis from the centers and yield -44."""
    fa, fb = m.frame(a), m.frame(b)
    if fa is None or fb is None:
        return None
    dx = (fb[0] + fb[2]) / 2 - (fa[0] + fa[2]) / 2
    dy = (fb[1] + fb[3]) / 2 - (fa[1] + fa[3]) / 2
    over_x = min(fa[2], fb[2]) > max(fa[0], fb[0])
    over_y = min(fa[3], fb[3]) > max(fa[1], fb[1])
    if over_x if over_x != over_y else abs(dy) >= abs(dx):
        return fb[1] - fa[3] if dy >= 0 else fa[1] - fb[3]
    return fb[0] - fa[2] if dx >= 0 else fa[0] - fb[2]


def measure(m: Measurements, key: str, base: str, target: str | None):
    """The property's measurement on the element, or None."""
    f, key = m.frame(key), m.find(key)
    if f is None:
        return None
    element = m.elements[key]
    if base == "width":
        return f[2] - f[0]
    if base == "height":
        return f[3] - f[1]
    if base.endswith(" margin"):
        return margin(m, key, base.split(" ", 1)[0])
    if base == "space to":
        return space(m, key, target) if target else None
    field = {"color": "color", "text color": "text_color", "radius": "radius", "font": "font"}.get(base)
    return element.get(field) if field else None


def fmt(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:.1f}"
    if isinstance(v, dict):
        return f"{v.get('size')} {v.get('weight')}"
    return str(v)


def compare(measured, expected, tol: float, base: str) -> bool:
    if base in ("color", "text color"):
        return (isinstance(measured, list) and len(measured) >= 3
                and all(abs(float(a) - float(b)) <= tol for a, b in zip(measured[:3], expected)))
    if base == "font":
        return (isinstance(measured, dict) and abs(float(measured.get("size", -99)) - expected[0]) <= TOL_FONT
                and str(measured.get("weight", "")).lower() == expected[1])
    return isinstance(measured, (int, float)) and abs(float(measured) - float(expected)) <= tol + 1e-9


def evaluate_row(m: Measurements, line: Row) -> str | None:
    """`None` when the row passes; otherwise the problem."""
    base = line.base
    if line.class_name == "fixed":
        expected = fixed_value(line)
        measured = measure(m, line.element, base, line.target)
        if measured is None:
            return f"{m}: {line}: not measured"
        kind = expected[0]
        if kind == "range":
            ok = isinstance(measured, (int, float)) and expected[1] - SLACK <= measured <= expected[2] + SLACK
            target_text = f"{fmt(expected[1])}–{fmt(expected[2])}"
        elif kind == "font":
            ok = compare(measured, expected[1:], 0, base)
            target_text = f"{fmt(expected[1])} {expected[2]}"
        else:
            ok = compare(measured, expected[1], expected[2], base)
            target_text = f"{fmt(expected[1])} ±{fmt(expected[2])}"
        return None if ok else f"{m}: {line}: measured {fmt(measured)}, expected {target_text}"
    kind, match = relation(line.value)
    tol = number(match["tol"]) if "tol" in match.re.groupindex and match["tol"] else (
        TOL_COLOR if base in ("color", "text color") else TOL_GEOMETRY)
    if kind == "equal":
        other = name(match["b"])
        measured, reference = measure(m, line.element, base, line.target), measure(m, other, base, line.target)
        if measured is None or reference is None:
            return f"{m}: {line}: not measured ({line.element if measured is None else other})"
        return None if compare(measured, reference if base != "font" else
                                (float(reference.get("size", -99)), str(reference.get("weight", "")).lower()),
                                tol, base) else \
            f"{m}: {line}: measured {fmt(measured)}, expected equal to {other} ({fmt(reference)}) ±{fmt(tol)}"
    if kind == "system":
        side = base.split(" ", 1)[0]
        measured = margin(m, line.element, side)
        if measured is None:
            return f"{m}: {line}: not measured"
        expected = m.system_inset(line.element, side) + (number(match["n"]) if match["n"] else 0.0)
        return None if abs(measured - expected) <= tol else \
            f"{m}: {line}: measured {fmt(measured)}, expected system margin " \
            f"({fmt(m.system_inset(line.element, side))}) + {match['n'] or 0} = {fmt(expected)} ±{fmt(tol)}"
    if kind == "width":
        e, d = margin(m, line.element, "left"), margin(m, line.element, "right")
        if e is None:
            return f"{m}: {line}: not measured"
        if abs(e - d) > tol or (match["n"] and abs(e - number(match["n"])) > tol):
            return f"{m}: {line}: left margin {fmt(e)} and right margin {fmt(d)}, expected equal" + \
                (f" a {match['n']}" if match["n"] else "") + f" ±{fmt(tol)}"
        return None
    if kind == "fits":
        f, content = m.frame(line.element), m.elements.get(line.element, {}).get("content")
        if f is None or not (isinstance(content, list) and len(content) == 2):
            return f"{m}: {line}: not measured (content)"
        if content[1] > f[3] - f[1] + SLACK or content[0] > f[2] - f[0] + SLACK:
            return f"{m}: {line}: content {fmt(float(content[0]))}×{fmt(float(content[1]))} does not fit in " \
                   f"{fmt(f[2] - f[0])}×{fmt(f[3] - f[1])}"
        return None
    if kind == "order":
        names = [name(n) for n in re.split(r",\s*", match["list"])]
        frames = [m.frame(n) for n in names]
        if None in frames:
            return f"{m}: {line}: not measured ({', '.join(n for n, f in zip(names, frames) if f is None)})"
        i = 1 if match["axis"] == "vertical" else 0
        centers = [(f[i] + f[i + 2]) / 2 for f in frames]
        return None if all(a < b for a, b in zip(centers, centers[1:])) else \
            f"{m}: {line}: measured {match['axis']} order {', '.join(n for _, n in sorted(zip(centers, names)))}"
    f = m.frame(line.element)
    if f is None:
        return f"{m}: {line}: not measured"
    if kind == "between":
        a, b = name(match["a"]), name(match["b"])
        fa, fb = m.frame(a), m.frame(b)
        if fa is None or fb is None:
            return f"{m}: {line}: not measured ({a if fa is None else b})"
        vertical = abs((fb[1] + fb[3]) - (fa[1] + fa[3])) >= abs((fb[0] + fb[2]) - (fa[0] + fa[2]))
        i = 1 if vertical else 0
        smaller, larger = (fa, fb) if fa[i] <= fb[i] else (fb, fa)
        ok = smaller[i + 2] - SLACK <= f[i] and f[i + 2] <= larger[i] + SLACK
        return None if ok else f"{m}: {line}: outside the span between {a} and {b}"
    other = name(match["b"])
    g = m.frame(other)
    if g is None:
        return f"{m}: {line}: not measured ({other})"
    if kind == "aligned":
        i = {"left": 0, "top": 1, "right": 2, "bottom": 3}[match["side"]]
        return None if abs(f[i] - g[i]) <= tol else \
            f"{m}: {line}: {match['side']} edge {fmt(float(f[i]))}, {other} {fmt(float(g[i]))} ±{fmt(tol)}"
    i = 1 if match["vertical"] else 0
    c1, c2 = (f[i] + f[i + 2]) / 2, (g[i] + g[i + 2]) / 2
    return None if abs(c1 - c2) <= tol else f"{m}: {line}: center {fmt(c1)}, {other} {fmt(c2)} ±{fmt(tol)}"


def minimum_target(m: Measurements, key: str, declared: dict[str, float], default: float | None) -> float | None:
    """The `minimum target` the contract declares on the element's nearest container, or the platform's."""
    seen: set[str] = set()
    while key and key not in seen:
        if key in declared:
            return declared[key]
        seen.add(key)
        key = name(m.elements.get(key, {}).get("parent") or "")
    return default


def integrity(m: Measurements, declared: dict[str, float] | None = None,
                scope: set[str] | None = None) -> list[str]:
    """Integrity checks of the elements in `scope` and their descendants (None: the whole screen); an overlap
    counts when one of the two is in scope."""
    problems: list[str] = []
    s = m.safe
    safe_side = (s["left"], s["top"], m.width - s["right"], m.height - s["bottom"])
    minimum = MINIMUM_TARGET.get(m.platform or "")
    if minimum is None:
        problems.append(f"{m}: platform {m.platform!r}, expected ios, android or macos")
    judged = [k for k, e in m.elements.items() if e.get("role") not in ("container", "system")]
    in_scope = {k for k in judged if scope is None or k in scope or m.ancestors(k) & scope}
    for key, element in m.elements.items():
        if element.get("role") not in ROLES:
            problems.append(f"{m}: {key}: role {element.get('role')!r}, expected {', '.join(ROLES)}")
    for key in (k for k in judged if k in in_scope):
        element, f = m.elements[key], m.frame(key)
        if element.get("role") == "text" and "truncated" not in element:
            problems.append(f"{m}: integrity: {key}: text without the truncated measurement")
        if element.get("truncated"):
            problems.append(f"{m}: integrity: {key}: truncated text")
        if (f[0] < safe_side[0] - SLACK or f[1] < safe_side[1] - SLACK or f[2] > safe_side[2] + SLACK
                or f[3] > safe_side[3] + SLACK):
            problems.append(f"{m}: integrity: {key}: outside the safe area")
        target = minimum_target(m, key, declared or {}, minimum)
        if element.get("role") == "control" and target and min(f[2] - f[0], f[3] - f[1]) < target - SLACK:
            problems.append(f"{m}: integrity: {key}: touch target {fmt(f[2] - f[0])}×{fmt(f[3] - f[1])}, "
                             f"minimum {fmt(target)}")
    for i, a in enumerate(judged):
        for b in judged[i + 1:]:
            if a not in in_scope and b not in in_scope or a in m.ancestors(b) or b in m.ancestors(a):
                continue
            fa, fb = m.frame(a), m.frame(b)
            if min(min(fa[2], fb[2]) - max(fa[0], fb[0]), min(fa[3], fb[3]) - max(fa[1], fb[1])) > OVERLAP:
                problems.append(f"{m}: integrity: {a} overlaps {b}")
    return problems


def evaluate(contract: str, files: list[Path], commit: str | None = None) -> list[str]:
    """Problems of the measurements against the contract; an empty list when approved."""
    lines = table(contract)
    declared_items = variants(contract) or {}
    if not files:
        return ["no measurements file"]
    measurements = [Measurements(a) for a in files]
    views = sorted({l.view for l in lines if l.view and l.view.lower() not in ALL})
    targets = [(l, v[1]) for l in lines if l.base == "minimum target" and l.class_name == "fixed" and (v := fixed_value(l))]
    problems: list[str] = []
    for m in measurements:
        if views and m.view is None:
            problems.append(f"{m}: without `view`, the table declares {', '.join(views)}")
        elif views and m.view not in views:
            problems.append(f"{m}: view {m.view!r} not in the table's view column ({', '.join(views)})")
        if commit and m.data.get("commit") != commit:
            problems.append(f"{m}: commit {m.data.get('commit')!r}, expected {commit}")
        for dimension, value in m.variant.items():
            if dimension not in declared_items:
                problems.append(f"{m}: variant {dimension}={value} not in the contract's `- variants:`")
            elif normalized(value) not in {normalized(v) for v in declared_items[dimension]}:
                problems.append(f"{m}: variant {dimension}={value!r}, the contract declares "
                                 f"{', '.join(declared_items[dimension])}")
        applicable = [l for l in lines if l.applies(m.variant.get("mode"), m.view)]
        scope = {k for l in applicable for k in m.members(l.element)}
        problems.extend(integrity(m, {k: value for l, value in targets if l in applicable
                                         for k in m.members(l.element)}, scope))
    for dimension, values in declared_items.items():
        for value in values:
            if not any(normalized(m.variant.get(dimension)) == normalized(value) for m in measurements):
                problems.append(f"variant not measured: {dimension}={value}")
    for line in lines:
        if line.class_name not in ("fixed", "relative") or not line.measurement() or line.value.lower() == "no source":
            continue
        if line.class_name == "fixed" and fixed_value(line) is None or line.class_name == "relative" and (
                relation(line.value) is None):
            problems.append(f"{line}: unreadable value {line.value!r} (check with `appearance.py contract`)")
            continue
        applicable = [m for m in measurements if line.applies(m.variant.get("mode"), m.view)]
        if not applicable:
            problems.append(f"{line}: not measured in any variant")
        if line.base == "minimum target":
            problems.extend(f"{m}: {line}: not measured" for m in applicable if not m.members(line.element))
            continue
        for m in applicable:
            for member in m.members(line.element) or [line.element]:
                evaluated = line if member == line.element else copy.copy(line)
                evaluated.element = member
                if p := evaluate_row(m, evaluated):
                    problems.append(p)
    return problems


def main(argv: list[str]) -> int:
    try:
        if len(argv) >= 2 and argv[0] == "contract":
            platform = None
            if len(argv) == 4 and argv[2] == "--platform":
                platform = argv[3]
            elif len(argv) != 2:
                raise Usage(__doc__)
            problems, capture = check_contract(Path(argv[1]).read_text(encoding="utf-8"), platform)
            print("\n".join([*(problems or ["ok"]), *capture]))
        elif len(argv) >= 3 and argv[0] == "measurements":
            rest, commit = argv[2:], None
            if "--commit" in rest:
                i = rest.index("--commit")
                if i + 1 >= len(rest):
                    raise Usage(__doc__)
                commit, rest = rest[i + 1], rest[:i] + rest[i + 2:]
            problems = evaluate(Path(argv[1]).read_text(encoding="utf-8"), [Path(a) for a in rest], commit)
            print("\n".join(problems or ["ok"]))
        else:
            raise Usage(__doc__)
    except (Usage, OSError, UnicodeDecodeError) as error:
        print(error, file=sys.stderr)
        return 2
    print(f"result: {'failed' if problems else 'approved'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

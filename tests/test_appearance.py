"""Visual acceptance (`scripts/appearance.py`): contract check, measurements and calibration with PROJ-201 and
PROJ-202."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import appearance  # noqa: E402

CALIBRATION = Path(__file__).resolve().parent / "fixtures/appearance/proj-201"
VIEWS = Path(__file__).resolve().parent / "fixtures/appearance/proj-202"
COMMIT = "a" * 40
# `free` line that puts the panel, and its descendants with it, in the scope of the integrity checks.
SCOPE = "| all | painel | width | free | - | t |"

CONTRACT = """# Contract X r1
## Context
| mode | element | property | class | value | source |
| --- | --- | --- | --- | --- | --- |
{lines}

- variants: {variants}
## Expectations
- E1: x
## Decisions and gaps
- design trigger: none
{gaps}
"""


def contract(lines: list[str], variants: str = "-", gaps: str = "") -> str:
    return CONTRACT.format(lines="\n".join(lines), variants=variants, gaps=gaps)


def with_view(text: str) -> str:
    """Puts the `view` column at the front of the table header; the rows then carry the view in the 1st cell."""
    return text.replace("| mode |", "| view | mode |", 1).replace("| --- |", "| --- | --- |", 1)


def measurements(**extra) -> dict:
    base = {"format": "fire-measurements/1", "commit": COMMIT, "platform": "ios", "variant": {},
            "screen": {"width": 400, "height": 800},
            "safe_area": {"top": 50, "bottom": 30, "left": 0, "right": 0},
            "elements": {
                "painel": {"frame": [0, 400, 400, 400], "role": "container"},
                "título": {"frame": [150, 420, 100, 20], "role": "text", "parent": "painel", "truncated": False},
                "A": {"frame": [16, 460, 368, 50], "role": "control", "parent": "painel", "color": [13, 166, 84],
                      "font": {"size": 16, "weight": "semibold"}},
                "B": {"frame": [16, 526, 368, 50], "role": "control", "parent": "painel"},
            }}
    base.update(extra)
    return base


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())

    def write_decision(self, name: str, data: dict) -> Path:
        path = self.dir / name
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return path

    def evaluate(self, lines: list[str], data: dict | list[dict] | None = None, variants: str = "-",
                commit: str | None = COMMIT) -> list[str]:
        listing = data if isinstance(data, list) else [data or measurements()]
        files = [self.write_decision(f"m{i}.json", d) for i, d in enumerate(listing)]
        return appearance.evaluate(contract(lines, variants), files, commit)


class Calibration(Base):
    """The validator rejects the bottom overhang in rounds 01 and 02, approves what QA approved and rejects nothing
    because of the width difference between the prototype (370 pt) and the simulator (402 pt)."""

    def test_rewritten_contract_passes_the_check(self):
        problems, capture = appearance.check_contract((CALIBRATION / "contract.md").read_text(encoding="utf-8"),
                                                         "ios-simulator")
        self.assertEqual(problems, [])
        self.assertEqual(len(capture), 7)

    def test_rounds_fail_only_the_bottom_margin(self):
        text = (CALIBRATION / "contract.md").read_text(encoding="utf-8")
        for round_nn, measured in (("r01", {"compatibilidade": "110.3", "vidro": "105.9"}),
                               ("r02", {"compatibilidade": "68.3", "vidro": "65.6"})):
            with self.subTest(round_nn=round_nn):
                problems = appearance.evaluate(text, sorted(CALIBRATION.glob(f"{round_nn}-measurements-*.json")))
                self.assertEqual(len(problems), 2, problems)
                for mode, value in measured.items():
                    self.assertTrue(any(f"{round_nn}-measurements-{mode}.json" in p and "Limpar Seleção | bottom margin"
                                        in p and f"measured {value}" in p for p in problems), problems)

    def test_fixed_margin_approves(self):
        text = (CALIBRATION / "contract.md").read_text(encoding="utf-8")
        files = []
        for file in sorted(CALIBRATION.glob("r02-measurements-*.json")):
            data = json.loads(file.read_text(encoding="utf-8"))
            sheet = data["elements"]["container"]["frame"]
            clean = data["elements"]["Limpar Seleção"]["frame"]
            slack = sheet[1] + sheet[3] - (clean[1] + clean[3]) - 45
            for key, element in data["elements"].items():
                if key != "container":
                    element["frame"][1] += slack
            files.append(self.write_decision(file.name, data))
        self.assertEqual(appearance.evaluate(text, files), [])


class ViewCalibration(Base):
    """PROJ-202 (4 sheets, iOS; `~/.fire-out/PROJ-202/20261128T123450Z`): the `Appearance` table of contract-r5 and
    of contract-r14, cut with the `view` column by the block of each sheet, and the measurements of rounds 01 and 05, with
    `view` from the suffix of the file name. Without `view`, each row was judged in the files of the other sheets:
    203 "not measured" of the 216 problems of r01 and 180 of the 182 of r05."""

    NOT_MEASURED = re.compile(r"^(?P<file>\S+)\.json: line \d+ \([^|]+ \| (?P<element>[^|]+) \| [^)]*\): not measured")

    def evaluate_round(self, contract: str, round_nn: str) -> list[str]:
        text = (VIEWS / contract).read_text(encoding="utf-8")
        return appearance.evaluate(text, sorted(VIEWS.glob(f"{round_nn}-measurements-*.json")))

    def crossed(self, contract: str, problems: list[str]) -> list[str]:
        """"Not measured" problems in a file whose view differs from the view of the row."""
        element_view: dict[str, str] = {}
        for line in (VIEWS / contract).read_text(encoding="utf-8").splitlines()[5:]:
            if line.startswith("|"):
                parts = [c.strip() for c in line.strip("|").split("|")]
                element_view.setdefault(parts[2].strip('"'), parts[0])
        return [p for p in problems if (match := self.NOT_MEASURED.match(p))
                and match["file"].rsplit("-", 1)[1] != element_view[match["element"]]]

    def test_r01_fails_margin_and_scale_without_crossed_not_measured(self):
        problems = self.evaluate_round("contract-r5.md", "r01")
        for file in ("r01-measurements-vidro-ios27-iphone17-en-prioridade.json",
                        "r01-measurements-vidro-ios27-iphone17-ptbr-prioridade.json"):
            self.assertTrue(any(p.startswith(f"{file}: line ") and p.endswith(
                "(vidro | Limpar seleção | bottom margin): measured 68.5, expected 46.0 ±6.0") for p in problems),
                problems)
        for element in ("Urgente", "Alta", "Normal", "Baixa"):
            self.assertTrue(any(f"(all | {element} | height): measured 51." in p and "expected 54.0 ±2.0" in p
                                for p in problems), element)
        self.assertTrue(any("(all | anel de progresso | width): measured 30.7, expected 32.0 ±1.0" in p
                            for p in problems), problems)
        self.assertEqual(self.crossed("contract-r5.md", problems), [])

    def test_r05_without_touch_target_and_with_typography_measured(self):
        """With E19 as a `minimum target` of 42 on glass, the 42.2 pt target of "Pesquisar" and "Endereço" passes. The
        `typography`, which contract-r6 put in place of `font`, is measured again: two rows with an unreadable value
        and two not measured in the 4 Prioridade files, because QA did not write the source."""
        problems = self.evaluate_round("contract-r14.md", "r05")
        kinds = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                        "unreadable" if "unreadable value" in p else "not measured" if "not measured" in p else p)
                       for p in problems)
        self.assertEqual(kinds, [("Limpar seleção", "unreadable"), ("Prioridade", "unreadable"),
                                 *[("Selecionar", "not measured")] * 4, *[("Urgente", "not measured")] * 4], problems)
        self.assertEqual(self.crossed("contract-r14.md", problems), [])

    def test_r02_to_r04_fail_only_touch_target_and_typography_without_source(self):
        """Contract in force in the round (r8 in r02, r11 in r03 and r04; QA did not write `view` or `source`: the `view`
        came from the file suffix). Without `minimum target` in those contracts, the 42.2 pt target of "Endereço" and "Pesquisar"
        fails; the `typography`, read as `font`, gives 2 unreadable values and 8 not measured. That is 12 problems per round,
        the same in all three, with no "not measured" crossed between sheets."""
        for contract, round_nn in (("contract-r8.md", "r02"), ("contract-r11.md", "r03"), ("contract-r11.md", "r04")):
            problems = self.evaluate_round(contract, round_nn)
            target = sorted(p.split(": integrity: ")[1].split(":")[0] for p in problems if ": integrity: " in p)
            kinds = sorted((re.search(r"\| ([^|]+) \| typography\)", p)[1],
                            "unreadable" if "unreadable value" in p else "not measured" if "not measured" in p else p)
                           for p in problems if "typography" in p)
            self.assertEqual(target, ["Endereço", "Pesquisar"], (round_nn, problems))
            self.assertEqual(kinds, [("Limpar seleção", "unreadable"), ("Prioridade", "unreadable"),
                                     *[("Selecionar", "not measured")] * 4, *[("Urgente", "not measured")] * 4],
                             (round_nn, problems))
            self.assertEqual(len(problems), 12, (round_nn, problems))
            self.assertEqual(self.crossed(contract, problems), [])


class CheckContract(unittest.TestCase):
    def check(self, lines, variants="-", gaps="", platform=None):
        return appearance.check_contract(contract(lines, variants, gaps), platform)[0]

    def test_missing_class_column_is_usage_error(self):
        with self.assertRaises(appearance.Usage):
            appearance.table("## Context\n| mode | element | property | value | font |\n| - | - | - | - | - |\n")

    def test_invalid_class(self):
        self.assertIn("class 'medio'", self.check(["| all | A | height | medio | 50 | t |"])[0])

    def test_relative_without_relation(self):
        problems = self.check(["| all | A | bottom margin | relative | flexível | t |"])
        self.assertIn("relative without a relation", problems[0])

    def test_relation_that_does_not_apply_to_the_property(self):
        problems = self.check(["| all | A | height | relative | system margin + 16 | t |"])
        self.assertIn("does not apply to 'height'", problems[0])

    def test_free_with_value(self):
        self.assertIn("free with value", self.check(["| all | A | width | free | 300 | t |"])[0])

    def test_unreadable_fixed(self):
        self.assertIn("unreadable fixed value", self.check(["| all | A | height | fixed | alto | t |"])[0])

    def test_no_source_requires_gap(self):
        line = ["| all | A | height | fixed | no source | - |"]
        self.assertIn("no source value without an `open gap`", self.check(line)[0])
        self.assertEqual(self.check(line, gaps="- open gap: altura de A sem fonte (decides: human)"), [])

    def test_missing_variants(self):
        text = contract(["| all | A | height | fixed | 50 | t |"]).replace("- variants: -\n", "")
        self.assertIn("without the line `- variants:`", appearance.check_contract(text)[0][0])

    def test_table_mode_outside_the_variants(self):
        problems = self.check(["| vidro | A | height | fixed | 50 | t |"], variants="language: pt")
        self.assertIn("table mode missing", problems[0])

    def test_dimension_outside_the_list(self):
        self.assertIn("dimension 'color'", self.check(["| all | A | height | fixed | 50 | t |"], "color: azul")[0])

    def test_non_reproducible_variant_requires_gap(self):
        line = ["| all | A | height | fixed | 50 | t |"]
        self.assertIn("mode is not reproducible", self.check(line, "mode: x", platform="jvm-gradle")[0])
        lacuna = "- open gap: variant not reproducible: mode (decides: human)"
        self.assertEqual(self.check(line, "mode: x", lacuna, platform="jvm-gradle"), [])
        self.assertEqual(self.check(line, "language: pt, es; font: 1.0, 1.3", platform="jvm-gradle"), [])

    def test_view_column_is_accepted(self):
        problems, _ = appearance.check_contract(with_view(contract(["| a | all | A | height | fixed | 50 | t |"])))
        self.assertEqual(problems, [])

    def test_minimum_target_only_fixed_with_number(self):
        problems, _ = appearance.check_contract(contract(["| all | painel | minimum target | fixed | 42 ±1 | t |",
                                                             '| all | painel | minimum target | relative | equal to "A" | t |']))
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("unreadable fixed value", problems[0])
        self.assertIn("relation 'equal' does not apply to 'minimum target'", problems[1])

    def test_unmeasured_property_goes_to_the_capture(self):
        problems, capture = appearance.check_contract(contract(["| all | A | forma | fixed | cápsula | t |"]))
        self.assertEqual(problems, [])
        self.assertIn("from the capture", capture[0])


class Evaluate(Base):
    def test_fixed_number_range_color_hex_font(self):
        lines = ["| all | A | height | fixed | 50 | t |", "| all | A | width | fixed | 360–370 | t |",
                  "| all | A | color | fixed | (13, 166, 84, 1) | t |", "| all | A | color | fixed | #0DA654 | t |",
                  "| all | A | font | fixed | 16 semibold | t |"]
        self.assertEqual(self.evaluate(lines), [])
        failed_ones = self.evaluate(["| all | A | height | fixed | 54 ±2 | t |",
                                   "| all | A | color | fixed | (0, 0, 0) | t |",
                                   "| all | A | font | fixed | 17 regular | t |"])
        self.assertEqual(len(failed_ones), 3, failed_ones)
        self.assertIn("measured 50.0, expected 54.0 ±2.0", failed_ones[0])

    def test_relatives(self):
        lines = ["| all | B | height | relative | equal to A | t |",
                  "| all | A | width | relative | fills available width with margin 16 | t |",
                  "| all | B | bottom margin | relative | system margin + 194 ±1 | t |",
                  "| all | A | position | relative | between título and B | t |",
                  "| all | título | position | relative | centered in painel | t |",
                  "| all | B | position | relative | aligned to A by left | t |",
                  "| all | group | position | relative | vertical order: título, A, B | t |",
                  "| all | A | space to B | fixed | 16 | t |"]
        self.assertEqual(self.evaluate(lines), [])

    def test_space_to_uses_the_axis_without_overlap(self):
        """PROJ-307 r08: refresh of 44 pt in the corner, above the search field as wide as the screen, 11 pt from it."""
        data = measurements()
        data["elements"]["atualizar"] = {"frame": [342, 62, 44, 44], "role": "control"}
        data["elements"]["campo"] = {"frame": [16, 117, 370, 44], "role": "control"}
        self.assertEqual(self.evaluate(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], data), [])
        data["elements"]["campo"]["frame"] = [16, 107, 370, 44]  # flush, as in the screenshots of the adjustment
        self.assertIn("measured 1.0, expected 11.0",
                      self.evaluate(["| all | atualizar | space to campo | fixed | 11 ±3 | t |"], data)[0])

    def test_failed_relatives(self):
        lines = ["| all | B | bottom margin | relative | system margin + 16 | t |",
                  "| all | group | position | relative | vertical order: B, A | t |",
                  "| all | título | position | relative | between A and B | t |"]
        self.assertEqual(len(self.evaluate(lines)), 3)

    def test_safe_area_declared_on_the_container(self):
        data = measurements()
        data["elements"]["painel"]["safe_area"] = {"bottom": 34}
        line = ["| all | B | bottom margin | relative | system margin + 190 ±1 | t |"]
        self.assertEqual(self.evaluate(line, data), [])

    def test_fits_without_scrolling(self):
        data = measurements()
        data["elements"]["painel"]["content"] = [400, 420]
        problems = self.evaluate(["| all | painel | content | relative | fits without scrolling | t |"], data)
        self.assertIn("does not fit", problems[0])

    def test_not_measured(self):
        self.assertIn("not measured", self.evaluate(["| all | C | height | fixed | 50 | t |"])[0])

    def test_free_and_capture_are_not_judged(self):
        self.assertEqual(self.evaluate(["| all | A | width | free | - | t |",
                                       "| all | A | forma | fixed | cápsula | t |"]), [])

    def test_integrity(self):
        data = measurements()
        elements = data["elements"]
        elements["título"]["truncated"] = True
        elements["B"]["frame"] = [16, 500, 368, 30]  # over A and target smaller than 44
        elements["C"] = {"frame": [16, 780, 100, 10], "role": "image", "parent": "painel"}  # in the unsafe area
        elements["grabber"] = {"frame": [180, 402, 40, 5], "role": "system"}
        problems = self.evaluate([SCOPE], data)
        self.assertEqual(len(problems), 4, problems)
        text = "\n".join(problems)
        for excerpt in ("título: truncated text", "A overlaps B", "C: outside the safe area", "B: touch target"):
            self.assertIn(excerpt, text)

    def test_extended_touch_area_is_not_overlap(self):
        """Android probe: the label above a clickable Compose row crosses 3.8 dp of the 48 dp touch area."""
        data = measurements()
        data["elements"]["título"]["frame"] = [16, 420, 100, 43.8]  # up to 463.8; A starts at 460
        self.assertEqual(self.evaluate([SCOPE], data), [])
        data["elements"]["título"]["frame"] = [16, 420, 100, 45]  # 5 of depth
        self.assertIn("título overlaps A", self.evaluate([SCOPE], data)[0])

    def test_text_without_truncated(self):
        data = measurements()
        del data["elements"]["título"]["truncated"]
        self.assertIn("without the truncated measurement", self.evaluate([SCOPE], data)[0])

    def test_child_does_not_count_as_overlapping(self):
        data = measurements()
        data["elements"]["ícone"] = {"frame": [20, 470, 20, 20], "role": "image", "parent": "A"}
        self.assertEqual(self.evaluate([], data), [])

    def test_commit_and_variants(self):
        glass = measurements(variant={"mode": "vidro"})
        other = measurements(commit="b" * 40, variant={"mode": "none"})
        problems = self.evaluate(["| vidro | A | height | fixed | 50 | t |"], [glass, other],
                                 variants="mode: vidro, compatibilidade")
        text = "\n".join(problems)
        self.assertIn("commit 'bbbb", text)
        self.assertIn("mode='none'", text)
        self.assertIn("variant not measured: mode=compatibilidade", text)

    def test_mode_row_without_file(self):
        problems = self.evaluate(["| compatibilidade | A | height | fixed | 50 | t |"],
                                 measurements(variant={"mode": "vidro"}), variants="mode: vidro, compatibilidade")
        self.assertIn("not measured in any variant", "\n".join(problems))

    def test_minimum_target_declared_on_the_container(self):
        data = measurements()
        data["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        self.assertIn("B: touch target 368.0×42.2, minimum 44.0", self.evaluate([SCOPE], data)[0])
        declared_one = ["| all | painel | minimum target | fixed | 42 | t |"]
        self.assertEqual(self.evaluate(declared_one, data), [])
        data["elements"]["B"]["frame"] = [16, 526, 368, 40]
        self.assertIn("B: touch target 368.0×40.0, minimum 42.0", self.evaluate(declared_one, data)[0])

    def test_minimum_target_only_applies_to_the_row_mode(self):
        glass, compatibility = measurements(variant={"mode": "vidro"}), measurements(variant={"mode": "compatibilidade"})
        for data in (glass, compatibility):
            data["elements"]["B"]["frame"] = [16, 526, 368, 42.2]
        problems = self.evaluate(["| vidro | painel | minimum target | fixed | 42 | t |", SCOPE],
                                 [glass, compatibility], variants="mode: vidro, compatibilidade")
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("m1.json: ") and "minimum 44.0" in problems[0], problems)

    def test_macos_has_no_minimum_target_of_its_own(self):
        data = measurements(platform="macos")
        data["elements"]["B"]["frame"] = [16, 526, 368, 20]
        self.assertEqual(self.evaluate([SCOPE], data), [])
        self.assertIn("expected ios, android or macos", self.evaluate([SCOPE], measurements(platform="web"))[0])

    def test_integrity_only_in_the_table_scope(self):
        """PROJ-308: truncated label of the bottom navigation, outside what the ticket changes, does not fail."""
        data = measurements()
        data["elements"]["aba"] = {"frame": [0, 740, 100, 20], "role": "text", "truncated": True}
        data["elements"]["botão pequeno"] = {"frame": [300, 60, 24, 24], "role": "control"}
        self.assertEqual(self.evaluate(["| all | A | height | fixed | 50 | t |"], data), [])
        self.assertEqual(self.evaluate([], data), [])
        data["elements"]["aba"]["frame"] = [16, 470, 100, 20]  # now over A, which is in scope
        self.assertIn("A overlaps aba", self.evaluate(["| all | A | height | fixed | 50 | t |"], data)[0])

    def test_name_and_variant_ignore_accents_and_case(self):
        """PROJ-307: the contract declares `padrão` and QA writes `padrao`."""
        data = measurements(variant={"font": "padrao", "mode": "Vidro"})
        self.assertEqual(self.evaluate(["| vidro | titulo | height | fixed | 20 | t |"], data,
                                      variants="mode: vidro; font: padrão"), [])

    def test_group_row_applies_to_each_member(self):
        """PROJ-307: the table writes `botão de ícone` for all the icon buttons of the bar."""
        data = measurements()
        data["elements"]["A"]["group"] = data["elements"]["B"]["group"] = "botão de ícone"
        data["elements"]["B"]["frame"] = [16, 526, 368, 40]
        problems = self.evaluate(["| all | botão de ícone | height | fixed | 50 | t |"], data)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("B: touch target", problems[0])
        self.assertIn("(all | B | height): measured 40.0", problems[1])

    def test_typography_is_measured_as_font(self):
        problems = self.evaluate(["| all | A | typography | fixed | 17 semibold | t |"])
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("measured 16 semibold, expected 17.0 semibold", problems[0])

    def evaluate_views(self, lines: list[str], data: list[dict], view: bool = True) -> list[str]:
        text = contract(lines)
        files = [self.write_decision(f"m{d.get('view', i)}.json", d) for i, d in enumerate(data)]
        return appearance.evaluate(with_view(text) if view else text, files, COMMIT)

    def without_a(self, view: str) -> dict:
        data = measurements(view=view)
        del data["elements"]["A"]
        return data

    def test_row_only_applies_to_the_files_of_its_view(self):
        files = [measurements(view="a"), self.without_a("b")]
        self.assertEqual(self.evaluate_views(["| a | all | A | height | fixed | 50 | t |",
                                              "| b | all | B | height | fixed | 50 | t |"], files), [])
        problems = self.evaluate_views(["| b | all | A | height | fixed | 50 | t |",
                                         "| a | all | B | height | fixed | 50 | t |"], files)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_view_all_applies_to_every_view(self):
        files = [measurements(view="a"), self.without_a("b")]
        for view in ("all", "-"):
            with self.subTest(view=view):
                problems = self.evaluate_views([f"| {view} | all | A | height | fixed | 50 | t |",
                                                 "| a | all | B | height | fixed | 50 | t |",
                                                 "| b | all | B | height | fixed | 50 | t |"], files)
                self.assertEqual(len(problems), 1, problems)
                self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_file_without_view_or_with_view_outside_the_table(self):
        problems = self.evaluate_views(["| a | all | A | height | fixed | 50 | t |"],
                                        [measurements(view="a"), measurements(), measurements(view="c")])
        text = "\n".join(problems)
        self.assertIn("m1.json: without `view`, the table declares a", text)
        self.assertIn("mc.json: view 'c' not in the table's view column (a)", text)
        self.assertEqual(len(problems), 2, problems)

    def test_table_without_view_applies_to_every_file(self):
        """Compatibility: a contract with a single screen, without the `view` column, judges the row in every file of the mode."""
        problems = self.evaluate_views(["| all | A | height | fixed | 50 | t |"],
                                        [measurements(view="a"), self.without_a("b")], view=False)
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("mb.json: ") and "not measured" in problems[0], problems)

    def test_wrong_format_is_usage_error(self):
        with self.assertRaises(appearance.Usage):
            self.evaluate([], measurements(format="other"))


class Cli(Base):
    def run_script(self, *args: str) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
            code = appearance.main(list(args))
        return code, output.getvalue()

    def test_measurements_approved_and_failed(self):
        file = self.dir / "c.md"
        file.write_text(contract(["| all | A | height | fixed | 50 | t |"]), encoding="utf-8")
        ok = self.write_decision("m.json", measurements())
        self.assertEqual(self.run_script("measurements", str(file), str(ok), "--commit", COMMIT),
                         (0, "ok\nresult: approved\n"))
        code, output = self.run_script("measurements", str(file), str(ok), "--commit", "c" * 40)
        self.assertEqual(code, 1)
        self.assertTrue(output.endswith("result: failed\n"))

    def test_wrong_usage(self):
        self.assertEqual(self.run_script("other")[0], 2)
        file = self.dir / "c.md"
        file.write_text("## Context\nnada\n", encoding="utf-8")
        self.assertEqual(self.run_script("contract", str(file))[0], 2)


if __name__ == "__main__":
    unittest.main()

"""Reproducible PDF fixtures. No downloaded papers, network or model weights."""

import unittest

import fitz
import pytest

from src.services import pdf_regions
from src.services.pdf_regions import detect, pick
from src.services.pdf_structure import PDFStructureService


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_native_coordinates_content_and_stable_ids(tmp_path, monkeypatch, rotation):
    path = tmp_path / "native.pdf"
    with fitz.open() as doc:
        doc.new_page()
        page = doc.new_page(width=400, height=550)
        page.draw_rect((60, 105, 345, 230), width=1)
        page.insert_text((125, 155), "Projection")
        page.insert_text((60, 249), "Figure 1: A simple drawing")
        page.insert_text((60, 276), "Figure 1 shows a flow of data in this component.")
        page.set_rotation(rotation)
        x, y = fitz.Point(100, 160) * page.rotation_matrix
        x, y = x / page.rect.width, y / page.rect.height
        doc.save(path)

    service = PDFStructureService()
    monkeypatch.setattr(service, "_ensure_gpu_for", lambda *_: pytest.fail("model requested"))
    result = service.extract_pages(path, "s", [2, 2, 100, 0])
    full = service.extract_structure(path, "s", method="native")
    assert result.parse_method == full.parse_method == "native"
    assert result.page_count == full.page_count == 2
    assert full.elements == result.elements
    assert "Projection" in full.markdown_text
    assert not result.markdown_text
    assert {item.type for item in result.elements} == {"text", "caption", "figure"}
    assert len({item.id for item in result.elements}) == len(result.elements)
    for item in result.elements:
        assert item.page == 2
        b = item.bbox
        assert 0 <= b["x"] < b["x"] + b["w"] <= 1.00001
        assert 0 <= b["y"] < b["y"] + b["h"] <= 1.00001
        if item.type == "figure":
            assert "A simple drawing" in item.content
            assert b["x"] < x < b["x"] + b["w"]
            assert b["y"] < y < b["y"] + b["h"]


def test_content_for_selected_table_and_formula(tmp_path):
    path = tmp_path / "selection.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=500, height=660)
        page.insert_text((80, 98), "Table 1: Comparison of experimental results")
        for y in (105, 123, 171):
            page.draw_line((80, y), (420, y))
        for row in range(4):
            for col, text in enumerate((f"Method {row}", "2.1", "3.5")):
                page.insert_text((85 + 110 * col, 119 + row * 16), text, fontsize=9)
        page = doc.new_page(width=500, height=660)
        page.insert_text((230, 134), "x = a + b")
        page.insert_text((100, 167), "For example, we set x = a + b here.")
        doc.save(path)
    result = PDFStructureService().extract_pages(path, "s", [2, 1])
    table = next(item for item in result.elements if item.type == "table")
    assert "Comparison" in table.metadata["caption"]
    assert any(
        all(s in row for s in ("Method 1", "2.1", "3.5")) for row in table.content.splitlines()
    )
    formula = next(item for item in result.elements if item.type == "formula")
    assert formula.content == "x = a + b"
    assert formula.latex is None


class RegionTests(unittest.TestCase):
    def test_image_label_has_a_parent_and_a_text_fallback(self):
        with fitz.open() as doc:
            page = doc.new_page(width=400, height=550)
            page.draw_rect((60, 105, 345, 230), width=1)
            page.insert_text((125, 155), "Projection")
            page.insert_text((60, 249), "Figure 1: A simple drawing")
            page.insert_text((60, 276), "Figure 1 shows a flow of data in this component.")
            regions = detect(page)
            self.assertEqual(pick(regions, 131, 151)["type"], "figure")
            self.assertEqual(pick(regions, 131, 151, detail=True)["type"], "line")
            self.assertEqual(pick(regions, 125, 272)["type"], "text")
            self.assertIsNone(pick(regions, 10, 94))

    def test_no_ghost_objects(self):
        with fitz.open() as doc:
            page = doc.new_page()
            self.assertEqual(detect(page), [])
            for y in range(100, 220, 14):
                page.insert_text(
                    (56, y), "We refer to the classification of outcomes in equation (1)"
                )
                page.insert_text((350, y), "See Figure 1 and Table 3 for the two results.")
            self.assertFalse([r for r in detect(page) if r["type"] not in ("text", "line")])

    def test_numbered_equations_do_not_bridge_columns(self):
        with fitz.open() as doc:
            page = doc.new_page(width=610, height=792)
            for x in (52, 320):
                for y in (100, 113, 126, 168, 181, 194):
                    page.insert_text(
                        (x, y), "Many previous methods use similar assumptions.", fontsize=10
                    )
                page.insert_text((x + 57, 148), "z = x + y", fontsize=10)
                page.insert_text((x + 210, 148), "(3)", fontsize=10)
            regions = detect(page)
            obj = [r for r in regions if r["type"] == "formula"]
            self.assertEqual(len(obj), 2)
            self.assertTrue(all(r["box"][2] - r["box"][0] < 210 for r in obj))

    def test_distinct_tables_with_captions_must_not_be_joined(self):
        with fitz.open() as doc:
            p = doc.new_page(width=500, height=660)
            for k, y in enumerate((105, 201), 1):
                p.insert_text((80, y - 7), f"Table {k}: Comparison of experimental results")
                for offset in (0, 18, 66):
                    p.draw_line((80, y + offset), (420, y + offset))
                for j in range(4):
                    for i, s in enumerate(("Method", "2.1", "3.5")):
                        p.insert_text((85 + 110 * i, y + 14 + j * 16), s, fontsize=9)
            tables = [r for r in detect(p) if r["type"] == "table"]
            self.assertEqual(len(tables), 2)
            self.assertNotEqual(tables[0]["caption"], tables[1]["caption"])

    def test_long_inline_references_should_stay_text(self):
        with fitz.open() as doc:
            p = doc.new_page(width=500, height=660)
            p.insert_text(
                (135, 118), "The optimal rate = 0.001 is computed using Equation (3)", fontsize=11
            )
            self.assertEqual(pick(detect(p), 190, 114)["type"], "text")

    def test_image_only_scan_does_not_become_one_large_figure(self):
        with fitz.open() as src, fitz.open() as doc:
            raw = src.new_page()
            raw.insert_text((60, 100), "A scanned paper")
            out = doc.new_page()
            out.insert_image(out.rect, stream=raw.get_pixmap().tobytes("png"))
            self.assertEqual(detect(out), [])

    def test_unnumbered_math_must_be_isolated(self):
        with fitz.open() as doc:
            p = doc.new_page(width=500, height=660)
            p.insert_text((230, 134), "x = a + b")
            p.insert_text((100, 167), "For example, we set x = a + b here.")
            p.insert_text((100, 193), "where x = 1")
            regions = detect(p)
            self.assertEqual(pick(regions, 241, 129)["type"], "formula")
            self.assertEqual(pick(regions, 171, 161)["type"], "text")
            self.assertEqual(pick(regions, 140, 191)["type"], "text")


def test_long_caption_blocks_anchor_adjacent_tables_before_figure():
    """Even on a single-column page, the two full captions must not trade tables."""
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=760)
        for index, x in enumerate((96, 304), 1):
            lines = [f"Table {index}: Results for the second task."]
            lines += ["We average the values for each group"] * 7
            page.insert_text((x, 72), "\n".join(lines), fontsize=9)
            for y in (176, 190, 236):
                page.draw_line((x, y), (x + 200, y))
            for row in range(4):
                for dx, value in ((5, "Baseline"), (110, "10"), (164, f"{index}4.8")):
                    page.insert_text((x + dx, 187 + 14 * row), value, fontsize=8)
        page.draw_rect((104, 248, 496, 341))
        page.insert_text((109, 359), "Figure 3: Distribution of scores across the tasks.")
        page.insert_text((94, 393), "This paragraph describes the results of the experiment.")
        regs = detect(page, visual=False)
        for idx, x in enumerate((188, 398), 1):
            obj = pick(regs, x, 205)
            assert obj["type"] == "table"
            assert obj["caption"].startswith(f"Table {idx}:")
            assert obj["box"][1] >= 170 and obj["box"][3] < 242
        assert pick(regs, 300, 205) is None
        chart = pick(regs, 280, 270)
        assert chart["type"] == "figure" and chart["box"][1] >= 245


def test_prose_with_math_blocks_all_fragments_on_the_next_row():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((199, 120), "s(x) = a + x", fontsize=10)
        page.insert_text((524, 120), "(3)", fontsize=10)
        page.insert_text((62, 139), "where we use k = 2", fontsize=10)
        page.insert_text((467, 139), "s(x) + k", fontsize=10)
        regs = detect(page)
        eq = pick(regs, 300, 116)
        assert eq["type"] == "formula" and eq["box"][3] < 128
        assert pick(regs, 480, 135)["type"] == "text"


def test_split_equation_with_extracted_tex_commands_is_not_prose():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((105, 120), r"\output", fontsize=10)
        page.insert_text(
            (155, 120), r"= \encoder{\token},\quad \target = \decoder{\hidden}", fontsize=10
        )
        page.insert_text((524, 120), "(2)", fontsize=10)
        page.insert_text(
            (65, 153), r"We use \encoder and \decoder in our first test, x = y (3)", fontsize=10
        )
        regs = detect(page)
        assert pick(regs, 155, 117)["type"] == "formula"
        assert pick(regs, 130, 149)["type"] == "text"


def test_offset_equation_tag_preserves_function_on_second_line():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((150, 120), "J(t) = min(x + y,", fontsize=10)
        page.insert_text((525, 132), "(8)", fontsize=10)
        page.insert_text((188, 148), "bound(ratio(t), 1 - a, 1 + b))", fontsize=10)
        page.insert_text(
            (50, 174), "where the lower threshold is set to a small value.", fontsize=10
        )
        regs = detect(page)
        eq = pick(regs, 290, 130)
        assert eq and eq["type"] == "formula"
        assert pick(regs, 210, 144) is eq
        assert eq["box"][3] < 161


def test_stacked_math_leaves_room_for_tall_delimiters():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((190, 141), "f(x) =", fontsize=10)
        page.insert_text((225, 134), "min(x, y) + a", fontsize=10)
        page.insert_text((225, 148), "max(x, y) + b", fontsize=10)
        page.insert_text((526, 141), "(2)", fontsize=10)
        page.insert_text((86, 171), "We now give the rest of the proof.", fontsize=10)
        regs = detect(page)
        eq = pick(regs, 251, 138)
        assert eq and eq["type"] == "formula"
        rows = [
            r["box"] for r in regs if r["type"] == "line" and r["text"].startswith(("min", "max"))
        ]
        assert eq["box"][1] <= min(r[1] for r in rows) - 2.4
        assert max(r[3] for r in rows) + 2.4 <= eq["box"][3] < 160


def test_misplaced_extension_glyph_uses_visible_formula_height(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((240, 102), "y = x + a + b + c + d + e", fontsize=10)
        page.draw_line((251, 93), (257, 91))
        page.draw_line((257, 91), (263, 93))
        # A TeX accent can report a box below the baseline it is drawn above.
        line = pdf_regions.Line((240, 94, 349, 112), "y = �x + a", 0, 10, True, False, "", False)
        monkeypatch.setattr(pdf_regions, "page_lines", lambda _: [line])
        original = pick(detect(page, visual=False), 300, 100)
        assert original["box"][3] > 112
        eq = pick(detect(page), 300, 100)
        assert eq["type"] == "formula"
        assert eq["box"][1] <= 90 and 104 <= eq["box"][3] < 110


def test_plain_equation_needs_neither_image_inventory_nor_rendering(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((260, 150), "y = x + a + b", fontsize=11)
        monkeypatch.setattr(fitz.Page, "get_bboxlog", lambda *_: pytest.fail("image scan"))
        monkeypatch.setattr(fitz.Page, "get_pixmap", lambda *a, **kw: pytest.fail("rasterization"))
        assert pick(detect(page), 278, 147)["type"] == "formula"


def test_numerator_in_explanation_does_not_leak_into_numbered_formula(monkeypatch):
    def line(x, y, width, text, block, prose=False):
        return pdf_regions.Line(
            (x, y - 5, x + width, y + 5), text, block, 10, True, False, "", prose
        )

    lines = [
        line(130, 90, 340, "r(x) = f(x) + b", 0),
        line(520, 100, 16, "(2)", 1),
        line(410, 110, 80, "gain(x) + 1", 2),
        line(65, 116, 339, "where the coefficient is determined by h(x) =", 2, True),
        line(410, 122, 80, "gain(x) - 1", 2),
    ]
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        monkeypatch.setattr(pdf_regions, "page_lines", lambda _: lines)
        eq = next(item for item in pdf_regions.viewer_regions(page) if item[0] == "formula")
        assert "r(x)" in eq[2] and "(2)" in eq[2]
        assert "gain" not in eq[2] and "where" not in eq[2]
        assert pick(detect(page), 430, 110)["type"] == "text"


def test_unnumbered_piecewise_functions_keep_aligned_conditions():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((181, 137), "Mix(x) =", fontsize=10)
        page.insert_text((245, 132), "Normalize(x),", fontsize=10)
        page.insert_text((335, 132), "x = training", fontsize=10)
        page.insert_text((245, 146), "Project(x),", fontsize=10)
        page.insert_text((335, 146), "x = inference", fontsize=10)
        page.insert_text((74, 172), "The proposed training and inference steps are described here.")
        regs = detect(page)
        eq = pick(regs, 198, 134)
        assert eq and eq["type"] == "formula"
        assert pick(regs, 360, 142) is eq
        assert pick(regs, 146, 168)["type"] == "text"


def test_inline_where_connecting_two_expressions_stays_inside_formula():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((46, 130), "V(x) = expectation(x) + b,", fontsize=10)
        page.insert_text((200, 130), "where", fontsize=10)
        page.insert_text((255, 130), "b = p + q", fontsize=10)
        page.insert_text((527, 130), "(3)", fontsize=10)
        assert pick(detect(page), 211, 126)["type"] == "formula"


def test_grid_of_aligned_images_does_not_need_rasterization(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        tile = fitz.Pixmap(fitz.csGRAY, (0, 0, 16, 16), 0)
        tile.clear_with(48)
        for x in (104, 204, 304, 404):
            for y in (131, 210):
                page.insert_image((x, y, x + 95, y + 75), pixmap=tile, keep_proportion=False)
        page.insert_text((112, 300), "Figure 4: Comparison of image tiles across methods.")
        monkeypatch.setattr(pdf_regions.Page, "visual_rows", lambda *_: pytest.fail("image grid"))
        chart = pick(detect(page), 277, 234)
        assert chart["type"] == "figure"
        assert chart["box"] == pytest.approx((103, 130, 500, 286), abs=1)


def test_native_clips_reuse_one_display_list_per_page(monkeypatch):
    get_displaylist = fitz.Page.get_displaylist
    calls = []

    def counted(page, *args, **kwargs):
        calls.append(page.number)
        return get_displaylist(page, *args, **kwargs)

    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((110, 128), "x = f(a)")
        page.insert_text((110, 218), "y = f(b)")
        monkeypatch.setattr(fitz.Page, "get_displaylist", counted)
        detector = pdf_regions.Page(page)
        assert detector.visible_bounds((90, 90, 190, 145))[1] < 128
        assert detector.visible_bounds((90, 190, 190, 250))[1] < 218
        assert calls == [0]


@pytest.mark.parametrize("offset", [0, 10])
def test_named_function_with_long_identifiers_and_a_separate_tag(offset):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text(
            (93, 172), "MLP(x) = Wdown (Relu(z) + Act(Wgate x) + Wup x) + x.", fontsize=10
        )
        page.insert_text((520, 172 + offset), "(7)", fontsize=10)
        page.insert_text((71, 198), "Here, the second function normalizes the output.", fontsize=10)
        regs = detect(page)
        eq = pick(regs, 220, 170)
        assert eq["type"] == "formula" and pick(regs, 526, 169 + offset) is eq
        assert pick(regs, 176, 195)["type"] == "text"


@pytest.mark.parametrize("math_font", [False, True])
def test_parenthesized_decimal_followed_by_prose_is_not_a_left_equation_tag(monkeypatch, math_font):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((49, 89), "K=10 yields no additional gain in answer accuracy", fontsize=10)
        page.insert_text((49, 101), "(73.67) while accuracy reaches 72.0, indicat-", fontsize=10)
        if math_font:
            lines = pdf_regions.page_lines(page)
            lines[-1].math = True
            monkeypatch.setattr(pdf_regions, "page_lines", lambda _: lines)
        assert not any(r["type"] == "formula" for r in detect(page))


def test_parameter_setting_in_a_sentence_with_a_reference_remains_text():
    with fitz.open() as doc:
        page = doc.new_page(width=470, height=600)
        page.insert_text(
            (61, 181),
            "K=10 yields no additional gain in accuracy as shown in Equation (3)",
            fontsize=11,
        )
        assert pick(detect(page), 120, 178)["type"] == "text"


@pytest.mark.parametrize("inset,expected", [(7, "table"), (0, "text")])
def test_dense_text_may_be_a_cell_only_inside_table_margins(inset, expected):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text(
            (102, 83), "Table 6: An extended example with more than one row.", fontsize=11
        )
        sentence = "The value of each component is determined by the selected input."
        width = fitz.get_text_length(sentence, fontsize=9) + 2 * inset
        for y in (100, 119, 158, 226):
            page.draw_line((102, y), (102 + width, y))
        page.insert_text((113, 113), "Category", fontsize=9)
        for j, s in enumerate(("A", "B", "C")):
            page.insert_text((110, 130 + j * 11), s, fontsize=9)
        for j in range(6):
            page.insert_text((102 + inset, 168 + j * 10), sentence, fontsize=9)
        page.insert_text(
            (102, 246), "The next paragraph describes the remaining details.", fontsize=11
        )
        regs = detect(page)
        assert pick(regs, 170, 185)["type"] == expected
        assert pick(regs, 173, 243)["type"] == "text"


def test_wrapped_panel_titles_and_small_tables_keep_parent_and_parts():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text(
            (165, 63), "Table 2: Ablation results for four types of controls.", fontsize=10
        )
        for j, letter in enumerate("abc"):
            y = 105 + j * 84
            page.insert_text(
                (165, y - 27),
                f"({letter}) Comparison with the other settings\n"
                "and an explanation of how the controls were chosen.",
                fontsize=9,
            )
            for dy in (0, 14, 45):
                page.draw_line((165, y + dy), (430, y + dy))
            for row, text in enumerate(("Model", "Left", "Right")):
                page.insert_text((177, y + 11 + 14 * row), text, fontsize=9)
                for x in (315, 380):
                    page.insert_text(
                        (x, y + 11 + 14 * row), str(x + row) if row else "Score", fontsize=9
                    )
        page.insert_text((165, 346), "The ordinary body text resumes at this point.", fontsize=10)
        regs = detect(page)
        parent = pick(regs, 244, 130)
        assert parent["type"] == "table" and len(parent.get("children", [])) == 3
        assert pick(regs, 200, 301) is parent
        assert pick(regs, 244, 217, granularity="part")["type"] == "part"
        assert pick(regs, 190, 343)["type"] == "text"


def test_full_width_table_stops_before_two_column_body_and_footer():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=760)
        page.insert_text(
            (55, 80), "Table 1: Model performance across both benchmarks.", fontsize=10
        )
        for y in (92, 108, 159, 705):
            page.draw_line((55, y), (545, y))
        for j in range(4):
            for x in (70, 214, 319, 462):
                page.insert_text((x, 104 + 15 * j), "Test" if not j else "95.10", fontsize=9)
        for x in (56, 314):
            for j in range(8):
                page.insert_text(
                    (x, 191 + j * 13),
                    "A full paragraph of the article resumes in this column.",
                    fontsize=9,
                )
        regs = detect(page)
        table = pick(regs, 160, 115)
        assert table["type"] == "table" and table["box"][3] < 165
        assert pick(regs, 99, 203)["type"] == pick(regs, 370, 219)["type"] == "text"


@pytest.mark.parametrize("table_x,formula_x", [(56, 322), (322, 56)])
def test_table_opposite_a_numbered_equation_cannot_enter_the_formula(table_x, formula_x):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=760)
        page.insert_text((table_x, 95), "Table 1: Parameters", fontsize=10)
        for y in (110, 128, 223):
            page.draw_line((table_x, y), (table_x + 225, y))
        for j in range(7):
            page.insert_text((table_x + 5, 123 + 15 * j), "Layer", fontsize=9)
            page.insert_text((table_x + 176, 123 + 15 * j), "0.02", fontsize=9)
        page.insert_text((formula_x + 17, 168), "h(x) = ln(x) + y", fontsize=10)
        page.insert_text((formula_x + 214, 168), "(6)", fontsize=10)
        regs = detect(page)
        table = pick(regs, table_x + 80, 164)
        eq = pick(regs, formula_x + 60, 164)
        assert table["type"] == "table" and eq["type"] == "formula"
        assert formula_x <= eq["box"][0] and eq["box"][2] < formula_x + 240
        assert "Layer" not in pdf_regions.region_content(
            eq, [r for r in regs if r["type"] == "line"]
        )


def test_tag_below_a_wide_formula_is_attached_above_not_to_the_explanation():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.insert_text((58, 130), "E(x) = D(x) + lambda f(x)", fontsize=10)
        page.insert_text((422, 130), "F(x) + x", fontsize=10)
        page.insert_text((528, 146), "(11)", fontsize=10)
        page.insert_text((58, 158), "where:", fontsize=10)
        page.insert_text((78, 175), "D(x) = 2x", fontsize=10)
        regs = detect(page)
        eq = pick(regs, 532, 143)
        assert eq["type"] == "formula" and pick(regs, 100, 129) is eq
        assert pick(regs, 76, 154)["type"] == "text"


def test_continuations_with_named_functions_around_a_centered_tag():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.insert_text((148, 124), "Ltotal = norm(x) + b", fontsize=10)
        page.insert_text((195, 139), "+ lambda Similarity(x, y)", fontsize=10)
        page.insert_text((525, 139), "(1)", fontsize=10)
        page.insert_text((195, 154), "+ beta Difference(x, y)", fontsize=10)
        page.insert_text((82, 178), "where the next paragraph explains these terms.", fontsize=10)
        regs = detect(page)
        eq = pick(regs, 210, 136)
        assert eq["type"] == "formula"
        assert pick(regs, 176, 120) is pick(regs, 222, 151) is eq
        assert pick(regs, 195, 173)["type"] == "text"


def test_numbered_wide_accent_does_not_overlap_the_next_equation(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        for y, text in [(120, "x = a + b + c"), (135, "z = a + d")]:
            page.insert_text((210, y), text, fontsize=10)
            page.insert_text((504, y), "(1)" if y == 120 else "(2)", fontsize=10)
        page.draw_line((231, 111), (238, 108))
        page.draw_line((238, 108), (244, 111))
        lines = pdf_regions.page_lines(page)
        lines[0] = pdf_regions.Line(
            (210, 111, 270, 130), "x = �a + b + c", 0, 10, True, False, "", False
        )
        monkeypatch.setattr(pdf_regions, "page_lines", lambda _: lines)
        eqs = [r for r in detect(page) if r["type"] == "formula"]
        assert len(eqs) == 2
        first, second = sorted(eqs, key=lambda r: r["box"][1])
        assert first["box"][1] < 108 and first["box"][3] <= second["box"][1] + 1


def test_compact_formula_gets_a_clickable_height_without_covering_body():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text(
            (60, 85), "The following relation defines our objective function.", fontsize=11
        )
        page.insert_text((198, 113), "z = x + w", fontsize=8)
        page.insert_text((510, 113), "(1)", fontsize=8)
        page.insert_text(
            (60, 134), "Here the remaining lines describe these variables.", fontsize=11
        )
        regs = detect(page)
        box = pick(regs, 220, 110)["box"]
        assert 1.4 * 11 < box[3] - box[1] <= 1.6 * 11 + 0.01
        assert pick(regs, 230, 130)["type"] == "text"


def test_centered_short_figure_caption_respects_table_edges_in_the_same_column():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        for x in (47, 316):
            for j in range(5):
                page.insert_text(
                    (x, 300 + 13 * j),
                    "There are several paragraphs of regular body text.",
                    fontsize=9,
                )
        page.insert_text((395, 67), "TABLE V", fontsize=9)
        for y in (76, 88, 122):
            page.draw_line((315, y), (548, y))
        for j in range(4):
            for x in (325, 400, 470):
                page.insert_text((x, 85 + j * 11), "Score" if j == 0 else "95.2", fontsize=7)
        for x in (315, 393, 471):
            page.draw_rect((x, 125, x + 75, 182), width=1)
        page.insert_text((366, 197), "Fig. 3. Comparison of results.", fontsize=9)
        regs = detect(page)
        assert pick(regs, 462, 97)["type"] == "table"
        assert pick(regs, 330, 149)["type"] == "figure"
        assert pick(regs, 456, 146)["box"][1] > 122


def test_captioned_text_box_with_closed_border_is_one_table():
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=700)
        page.draw_rect((60, 105, 540, 385), width=1)
        for j in range(15):
            page.insert_text(
                (77, 135 + j * 16),
                "This example includes a long exchange of messages between two agents.",
                fontsize=11,
            )
        page.insert_text(
            (71, 405), "Table 3: Examples of model responses to the same question.", fontsize=10
        )
        page.insert_text(
            (60, 441), "The text outside the example resumes with ordinary paragraphs.", fontsize=11
        )
        regs = detect(page, visual=False)
        assert pick(regs, 176, 221)["type"] == "table"
        assert pick(regs, 176, 438)["type"] == "text"


def test_larger_summation_signs_are_not_shared_across_neighboring_numbers(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        lines = [
            pdf_regions.Line((207, 95, 291, 112), "L = a + b", 1, 10, True, False, "", False),
            pdf_regions.Line((505, 95, 518, 105), "(1)", 1, 10, False, False, "", False),
            pdf_regions.Line((232, 112, 243, 123), "∑", 2, 10, True, False, "", False),
            pdf_regions.Line((200, 125, 303, 135), "z = f(k)", 3, 10, True, False, "", False),
            pdf_regions.Line((505, 125, 518, 135), "(2)", 3, 10, False, False, "", False),
        ]
        monkeypatch.setattr(pdf_regions, "page_lines", lambda _: lines)
        contents = [s for kind, _, s, _ in pdf_regions.viewer_regions(page) if kind == "formula"]
        assert len(contents) == 2 and "∑" not in contents[0] and "∑" in contents[1]


@pytest.mark.parametrize("scaled", [False, True])
def test_word_fraction_with_equation_number_keeps_both_rows(scaled):
    with fitz.open() as doc:
        page = doc.new_page(width=420, height=700)
        page.insert_text(
            (98, 119), "Score (%) = Number of words in each correct answer", fontsize=10
        )
        page.draw_line((158, 122), (330, 122))
        page.insert_text((164, 132), "Total number of words in each answer", fontsize=9)
        if scaled:
            page.insert_text((333, 125), "+ 1", fontsize=8)
        page.insert_text((342, 138), "(9)", fontsize=10)
        page.insert_text((70, 156), "The model output is assessed with this metric.", fontsize=10)
        formulas = [s for kind, _, s, _ in pdf_regions.viewer_regions(page) if kind == "formula"]
        assert len(formulas) == 1
        assert (
            "Score" in formulas[0] and "Total number" in formulas[0] and "model" not in formulas[0]
        )


def test_displaced_radical_does_not_cover_blank_space_above_a_row(monkeypatch):
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=600)
        page.insert_text((166, 150), "q(x) = f(x)", fontsize=10)
        page.insert_text((504, 150), "(3)", fontsize=10)
        lines = pdf_regions.page_lines(page)
        lines.append(pdf_regions.Line((198, 132, 206, 142), "√", 0, 10, True, False, "", False))
        monkeypatch.setattr(pdf_regions, "page_lines", lambda _: lines)
        eq = pick(detect(page), 224, 145)
        assert eq["type"] == "formula" and 136 < eq["box"][1] <= 140

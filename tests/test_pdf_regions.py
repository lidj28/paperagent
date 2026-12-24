"""Reproducible PDF fixtures. No downloaded papers, network or model weights."""

import unittest

import fitz
import pytest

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

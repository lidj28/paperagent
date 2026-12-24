"""PDF 结构化页级解析测试"""
import pytest
from src.services.pdf_structure import PDFStructureService


class TestSchedulePages:
    """测试页面调度算法"""

    def test_basic_scheduling(self):
        """基本调度：当前页优先"""
        batches = PDFStructureService.schedule_pages(
            current_page=5, window=2, total_pages=20
        )
        # 第一批应该是 [3,4,5,6,7]
        assert batches[0] == [3, 4, 5, 6, 7]
        # 最后应该覆盖 [1, 2]
        assert [1, 2] in batches

    def test_first_page(self):
        """当前页是第一页"""
        batches = PDFStructureService.schedule_pages(
            current_page=1, window=2, total_pages=10
        )
        assert batches[0] == [1, 2, 3]
        # 不应该有负数页
        for batch in batches:
            assert all(p > 0 for p in batch)

    def test_last_page(self):
        """当前页是最后一页"""
        batches = PDFStructureService.schedule_pages(
            current_page=10, window=2, total_pages=10
        )
        assert 10 in batches[0]
        # 应该覆盖前面的页
        all_pages = set()
        for batch in batches:
            all_pages.update(batch)
        assert all_pages == set(range(1, 11))

    def test_small_document(self):
        """小文档（页数少于 window）"""
        batches = PDFStructureService.schedule_pages(
            current_page=2, window=5, total_pages=3
        )
        # 应该一次性返回所有页
        all_pages = set()
        for batch in batches:
            all_pages.update(batch)
        assert all_pages == {1, 2, 3}

    def test_all_pages_covered(self):
        """验证所有页都被覆盖"""
        for total in [5, 10, 20, 50, 100]:
            for current in [1, total // 2, total]:
                batches = PDFStructureService.schedule_pages(
                    current_page=current, window=2, total_pages=total
                )
                all_pages = set()
                for batch in batches:
                    all_pages.update(batch)
                assert all_pages == set(range(1, total + 1)), \
                    f"Failed for total={total}, current={current}"


class TestMethodNormalization:
    """测试方法名归一化"""

    def test_canonical_methods(self):
        """canonical 方法名保持不变"""
        service = PDFStructureService()
        assert service.resolve_method("pymupdf") == "pymupdf"
        assert service.resolve_method("hybrid") == "hybrid"
        assert service.resolve_method("pix2text") == "pix2text"
        assert service.resolve_method("mineru") == "mineru"

    def test_alias_normalization(self):
        """别名归一化"""
        from src.services.pdf_structure import normalize_method
        assert normalize_method("pymupdf4llm") == "pymupdf"

    @pytest.mark.parametrize("installed", [True, False])
    def test_auto_resolution(self, monkeypatch, installed):
        """模型即使已经安装，也必须由用户主动选择。"""
        service = PDFStructureService()
        monkeypatch.setattr(service, "is_pix2text_available", lambda: installed)
        monkeypatch.setattr(service, "is_mineru_available", lambda: installed)
        assert service.resolve_method("auto") == service.resolve_auto_method() == "native"
        assert service.resolve_method("native") == "native"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

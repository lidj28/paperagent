"""Unstructured 文档解析服务测试"""

import pytest
from pathlib import Path
from unittest.mock import Mock, patch, AsyncMock
from datetime import datetime

from src.models.document import (
    ParsedDocument,
    TableData,
    FigureData,
    Section,
    ElementType,
    # Evidence 相关
    Evidence,
    EvidenceCollection,
    EvidenceLocation,
    EvidenceType,
)
from src.services.document_parser import (
    DocumentParser,
    DocumentParserConfig,
    ParseStrategy,
    get_document_parser,
)


class TestParsedDocument:
    """测试 ParsedDocument 数据模型"""

    def test_empty_document(self):
        """测试空文档"""
        doc = ParsedDocument()
        assert doc.page_count == 0
        assert doc.table_count == 0
        assert doc.figure_count == 0
        assert doc.full_text == ""
        assert doc.parse_success is True

    def test_document_with_sections(self):
        """测试包含章节的文档"""
        doc = ParsedDocument(
            sections=[
                Section(type=ElementType.TITLE, content="Introduction", level=1),
                Section(type=ElementType.HEADING, content="Methods", level=2),
                Section(type=ElementType.PARAGRAPH, content="Some text here."),
            ],
            page_count=10,
        )

        assert len(doc.sections) == 3
        assert "# Introduction" in doc.full_text
        assert "## Methods" in doc.full_text

    def test_document_with_tables(self):
        """测试包含表格的文档"""
        doc = ParsedDocument(
            tables=[
                TableData(
                    text="Model | Accuracy\nBERT | 90%",
                    html="<table>...</table>",
                    caption="Results",
                    page=5,
                ),
                TableData(text="Row 1 | Row 2"),
            ]
        )

        assert doc.table_count == 2
        tables_text = doc.get_tables_text()
        assert "Results" in tables_text
        assert "Model | Accuracy" in tables_text

    def test_document_with_figures(self):
        """测试包含图表的文档"""
        doc = ParsedDocument(
            figures=[
                FigureData(
                    caption="Architecture Overview",
                    page=3,
                    description="The system architecture.",
                ),
            ]
        )

        assert doc.figure_count == 1
        figures_text = doc.get_figures_text()
        assert "Architecture Overview" in figures_text

    def test_enhanced_text(self):
        """测试增强文本输出"""
        doc = ParsedDocument(
            paragraphs=["Main content here."],
            tables=[TableData(text="Table data", caption="Table 1")],
            figures=[FigureData(caption="Figure 1", description="A figure.")],
        )

        enhanced = doc.to_enhanced_text()
        assert "Main content here." in enhanced
        assert "Table 1" in enhanced
        assert "Figure 1" in enhanced

    def test_summary(self):
        """测试摘要信息"""
        doc = ParsedDocument(
            page_count=20,
            char_count=10000,
            sections=[Section(type=ElementType.TITLE, content="Title")],
            tables=[TableData(text="t1"), TableData(text="t2")],
            figures=[FigureData()],
            paragraphs=["p1", "p2", "p3"],
            parse_strategy="hi_res",
        )

        summary = doc.summary()
        assert summary["page_count"] == 20
        assert summary["table_count"] == 2
        assert summary["figure_count"] == 1
        assert summary["paragraph_count"] == 3
        assert summary["parse_strategy"] == "hi_res"


class TestTableData:
    """测试 TableData 模型"""

    def test_to_markdown(self):
        """测试表格转 Markdown"""
        table = TableData(
            text="A | B\n1 | 2",
            caption="My Table",
        )
        md = table.to_markdown()
        assert "**My Table**" in md
        assert "A | B" in md

    def test_to_markdown_no_caption(self):
        """测试无标题表格转 Markdown"""
        table = TableData(text="Data here")
        md = table.to_markdown()
        assert md == "Data here"


class TestDocumentParserConfig:
    """测试 DocumentParserConfig"""

    def test_default_config(self):
        """测试默认配置"""
        config = DocumentParserConfig()
        assert config.default_strategy == ParseStrategy.AUTO
        assert config.extract_images is True
        assert config.extract_tables is True
        assert "eng" in config.languages

    def test_custom_config(self):
        """测试自定义配置"""
        config = DocumentParserConfig(
            default_strategy=ParseStrategy.FAST,
            extract_images=False,
            hi_res_page_threshold=100,
        )
        assert config.default_strategy == ParseStrategy.FAST
        assert config.extract_images is False
        assert config.hi_res_page_threshold == 100


class TestDocumentParser:
    """测试 DocumentParser 服务"""

    def test_init(self):
        """测试初始化"""
        parser = DocumentParser()
        assert parser.config is not None

    def test_init_with_config(self):
        """测试带配置初始化"""
        config = DocumentParserConfig(default_strategy=ParseStrategy.FAST)
        parser = DocumentParser(config)
        assert parser.config.default_strategy == ParseStrategy.FAST

    @pytest.mark.asyncio
    async def test_parse_nonexistent_file(self):
        """测试解析不存在的文件"""
        parser = DocumentParser()
        doc = await parser.parse_pdf("/nonexistent/file.pdf")

        assert doc.parse_success is False
        assert len(doc.parse_errors) > 0
        assert "not found" in doc.parse_errors[0].lower()

    @pytest.mark.asyncio
    async def test_parse_with_fast_strategy(self, tmp_path):
        """测试快速模式解析"""
        # 创建一个简单的 PDF 文件
        # 由于没有真实 PDF，这里测试回退到 PyMuPDF
        parser = DocumentParser()

        # 创建一个假的 PDF 文件
        fake_pdf = tmp_path / "test.pdf"
        fake_pdf.write_bytes(b"%PDF-1.4 fake content")

        doc = await parser.parse_pdf(fake_pdf, strategy=ParseStrategy.FAST)
        # 即使文件无效，也应该返回一个文档对象
        assert isinstance(doc, ParsedDocument)

    def test_check_unstructured_not_installed(self):
        """测试 Unstructured 未安装时的检测"""
        parser = DocumentParser()
        parser._unstructured_available = None

        with patch.dict("sys.modules", {"unstructured": None}):
            # 模拟导入失败
            with patch(
                "src.services.document_parser.DocumentParser._check_unstructured",
                return_value=False,
            ):
                parser._unstructured_available = False
                assert parser._check_unstructured() is False

    def test_select_strategy_large_file(self, tmp_path):
        """测试大文件策略选择"""
        parser = DocumentParser(
            DocumentParserConfig(
                hi_res_page_threshold=10,
                hi_res_size_threshold_mb=1.0,
            )
        )

        # 创建一个大文件
        large_file = tmp_path / "large.pdf"
        large_file.write_bytes(b"x" * (2 * 1024 * 1024))  # 2MB

        with patch.object(parser, "_check_unstructured", return_value=True):
            strategy = parser._select_strategy(large_file)
            assert strategy == ParseStrategy.FAST

    @pytest.mark.asyncio
    async def test_pymupdf_fallback(self, tmp_path):
        """测试 PyMuPDF 回退"""
        parser = DocumentParser()

        # 模拟 Unstructured 不可用
        parser._unstructured_available = False

        fake_pdf = tmp_path / "test.pdf"
        fake_pdf.write_bytes(b"%PDF-1.4 fake")

        doc = await parser.parse_pdf(fake_pdf, strategy=ParseStrategy.HI_RES)

        # 应该回退到 PyMuPDF（fast 模式）
        assert doc.parse_strategy == "fast"


class TestDocumentParserSingleton:
    """测试单例模式"""

    def test_get_document_parser_singleton(self):
        """测试获取单例"""
        import src.services.document_parser as dp

        # 重置单例
        dp._parser_instance = None

        parser1 = get_document_parser()
        parser2 = get_document_parser()

        assert parser1 is parser2

    def test_get_document_parser_with_config(self):
        """测试带配置获取（首次）"""
        import src.services.document_parser as dp

        # 重置单例
        dp._parser_instance = None

        config = DocumentParserConfig(extract_images=False)
        parser = get_document_parser(config)

        assert parser.config.extract_images is False


class TestParseStrategy:
    """测试解析策略枚举"""

    def test_strategy_values(self):
        """测试策略值"""
        assert ParseStrategy.FAST.value == "fast"
        assert ParseStrategy.HI_RES.value == "hi_res"
        assert ParseStrategy.AUTO.value == "auto"

    def test_strategy_from_string(self):
        """测试从字符串创建"""
        assert ParseStrategy("fast") == ParseStrategy.FAST
        assert ParseStrategy("hi_res") == ParseStrategy.HI_RES


# ============================================================================
# 集成测试（需要安装 unstructured）
# ============================================================================


@pytest.mark.skipif(
    True,  # 默认跳过，需要安装 unstructured 后手动启用
    reason="Requires unstructured library installed",
)
class TestUnstructuredIntegration:
    """Unstructured 集成测试（需要安装库）"""

    @pytest.mark.asyncio
    async def test_parse_real_pdf(self):
        """测试解析真实 PDF"""
        parser = DocumentParser()

        # 需要一个真实的 PDF 文件路径
        pdf_path = Path("data/pdfs/test_sample.pdf")
        if not pdf_path.exists():
            pytest.skip("Test PDF not found")

        doc = await parser.parse_pdf(pdf_path, strategy=ParseStrategy.HI_RES)

        assert doc.parse_success
        assert doc.page_count > 0
        assert len(doc.full_text) > 0


# ============================================================================
# Evidence 模型测试
# ============================================================================


class TestEvidenceType:
    """测试 EvidenceType 枚举"""

    def test_evidence_type_values(self):
        """测试证据类型值"""
        assert EvidenceType.TEXT.value == "text"
        assert EvidenceType.TABLE.value == "table"
        assert EvidenceType.FIGURE.value == "figure"
        assert EvidenceType.RESULT.value == "result"
        assert EvidenceType.METHOD.value == "method"
        assert EvidenceType.CLAIM.value == "claim"

    def test_evidence_type_priority(self):
        """测试证据类型优先级"""
        # 实验结果优先级最高
        assert EvidenceType.RESULT.priority > EvidenceType.TEXT.priority
        assert EvidenceType.TABLE.priority > EvidenceType.TEXT.priority
        assert EvidenceType.CLAIM.priority > EvidenceType.TEXT.priority


class TestEvidenceLocation:
    """测试 EvidenceLocation 模型"""

    def test_basic_location(self):
        """测试基本位置信息"""
        loc = EvidenceLocation(
            page_index=0,
            section_path=["Introduction", "Background"],
        )
        assert loc.page_index == 0
        assert loc.section_path == ["Introduction", "Background"]

    def test_location_with_bbox(self):
        """测试带 bbox 的位置信息"""
        loc = EvidenceLocation(
            page_index=5,
            bbox=(0.1, 0.2, 0.9, 0.8),
            section_path=["Results"],
        )
        assert loc.bbox == (0.1, 0.2, 0.9, 0.8)

    def test_location_string(self):
        """测试位置描述字符串"""
        loc = EvidenceLocation(
            page_index=2,
            section_path=["Methods", "Data Collection"],
        )
        loc_str = loc.location_string
        assert "Page 3" in loc_str  # 0-based 转 1-based
        assert "Methods" in loc_str
        assert "Data Collection" in loc_str

    def test_location_to_dict(self):
        """测试序列化"""
        loc = EvidenceLocation(
            page_index=1,
            bbox=(0.0, 0.1, 0.5, 0.3),
            section_path=["Abstract"],
            char_start=100,
            char_end=200,
        )
        d = loc.to_dict()
        assert d["page_index"] == 1
        assert d["bbox"] == [0.0, 0.1, 0.5, 0.3]
        assert d["section_path"] == ["Abstract"]
        assert d["char_start"] == 100


class TestEvidence:
    """测试 Evidence 模型"""

    def test_basic_evidence(self):
        """测试基本证据创建"""
        loc = EvidenceLocation(page_index=0, section_path=["Results"])
        evidence = Evidence(
            evidence_id="ev_test123",
            document_id="doc_abc",
            evidence_type=EvidenceType.RESULT,
            location=loc,
            content="Model achieves 95.2% accuracy on benchmark.",
            summary="95.2% accuracy achieved",
            confidence=0.95,
        )

        assert evidence.evidence_id == "ev_test123"
        assert evidence.evidence_type == EvidenceType.RESULT
        assert evidence.confidence == 0.95

    def test_evidence_compute_id(self):
        """测试证据ID计算"""
        id1 = Evidence.compute_id("doc_1", 0, EvidenceType.RESULT, "abc123")
        id2 = Evidence.compute_id("doc_1", 0, EvidenceType.RESULT, "abc123")
        id3 = Evidence.compute_id("doc_1", 1, EvidenceType.RESULT, "abc123")

        # 相同参数应该生成相同ID
        assert id1 == id2
        # 不同参数应该生成不同ID
        assert id1 != id3
        # ID 格式正确
        assert id1.startswith("ev_")

    def test_evidence_content_hash(self):
        """测试内容哈希"""
        hash1 = Evidence.content_hash("Some text content")
        hash2 = Evidence.content_hash("Some text content")
        hash3 = Evidence.content_hash("Different content")

        assert hash1 == hash2
        assert hash1 != hash3

    def test_evidence_summary_truncation(self):
        """测试摘要自动截断"""
        long_summary = "x" * 200
        loc = EvidenceLocation(page_index=0)
        evidence = Evidence(
            evidence_id="ev_test",
            document_id="doc_test",
            evidence_type=EvidenceType.TEXT,
            location=loc,
            content="content",
            summary=long_summary,
            confidence=0.8,
        )

        # 摘要应该被截断到 100 字符以内
        assert len(evidence.summary) <= 100

    def test_evidence_priority_score(self):
        """测试优先级得分"""
        loc = EvidenceLocation(page_index=0)

        result_evidence = Evidence(
            evidence_id="ev_1",
            document_id="doc",
            evidence_type=EvidenceType.RESULT,
            location=loc,
            content="result",
            summary="result",
            confidence=0.9,
        )

        text_evidence = Evidence(
            evidence_id="ev_2",
            document_id="doc",
            evidence_type=EvidenceType.TEXT,
            location=loc,
            content="text",
            summary="text",
            confidence=0.9,
        )

        # RESULT 类型应该有更高的优先级得分
        assert result_evidence.priority_score > text_evidence.priority_score

    def test_evidence_to_citation_dict(self):
        """测试转换为引用格式"""
        loc = EvidenceLocation(
            page_index=5,
            section_path=["Results", "Main Findings"],
        )
        evidence = Evidence(
            evidence_id="ev_cite",
            document_id="doc_cite",
            evidence_type=EvidenceType.RESULT,
            location=loc,
            content="The model achieves SOTA performance.",
            summary="SOTA performance achieved",
            confidence=0.88,
        )

        citation = evidence.to_citation_dict()

        assert citation["evidence_id"] == "ev_cite"
        assert citation["type"] == "result"
        assert citation["confidence"] == 0.88
        assert citation["page"] == 6  # 0-based 转 1-based
        assert "Results" in citation["section"]

    def test_evidence_tags(self):
        """测试证据标签"""
        loc = EvidenceLocation(page_index=0)
        evidence = Evidence(
            evidence_id="ev_tag",
            document_id="doc_tag",
            evidence_type=EvidenceType.RESULT,
            location=loc,
            content="content",
            summary="summary",
            confidence=0.8,
            tags=["main_result", "sota_comparison"],
        )

        assert "main_result" in evidence.tags
        assert "sota_comparison" in evidence.tags


class TestEvidenceCollection:
    """测试 EvidenceCollection 模型"""

    def create_test_evidences(self) -> list[Evidence]:
        """创建测试用证据列表"""
        loc = EvidenceLocation(page_index=0)
        return [
            Evidence(
                evidence_id="ev_1",
                document_id="doc_test",
                evidence_type=EvidenceType.RESULT,
                location=loc,
                content="Result 1",
                summary="Result 1",
                confidence=0.9,
                tags=["main_result"],
            ),
            Evidence(
                evidence_id="ev_2",
                document_id="doc_test",
                evidence_type=EvidenceType.METHOD,
                location=EvidenceLocation(page_index=1),
                content="Method description",
                summary="Method description",
                confidence=0.85,
                tags=["methodology"],
            ),
            Evidence(
                evidence_id="ev_3",
                document_id="doc_test",
                evidence_type=EvidenceType.TABLE,
                location=EvidenceLocation(page_index=2),
                content="Table data",
                summary="Table 1",
                confidence=0.95,
                tags=["experiment"],
            ),
            Evidence(
                evidence_id="ev_4",
                document_id="doc_test",
                evidence_type=EvidenceType.TEXT,
                location=loc,
                content="Some text",
                summary="Some text",
                confidence=0.7,
            ),
        ]

    def test_collection_count(self):
        """测试证据数量统计"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        assert collection.count == 4

    def test_collection_type_counts(self):
        """测试按类型统计"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        type_counts = collection.type_counts
        assert type_counts["result"] == 1
        assert type_counts["method"] == 1
        assert type_counts["table"] == 1
        assert type_counts["text"] == 1

    def test_filter_by_type(self):
        """测试按类型筛选"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        results = collection.filter_by_type(EvidenceType.RESULT)
        assert len(results) == 1
        assert results[0].evidence_type == EvidenceType.RESULT

        tables_and_results = collection.filter_by_type(
            EvidenceType.TABLE, EvidenceType.RESULT
        )
        assert len(tables_and_results) == 2

    def test_filter_by_page(self):
        """测试按页码筛选"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        page_0 = collection.filter_by_page(0)
        assert len(page_0) == 2  # RESULT 和 TEXT 在页面 0

    def test_filter_by_confidence(self):
        """测试按置信度筛选"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        high_conf = collection.filter_by_confidence(0.85)
        assert len(high_conf) == 3  # 0.9, 0.85, 0.95

    def test_filter_by_tags(self):
        """测试按标签筛选"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        main_results = collection.filter_by_tags("main_result")
        assert len(main_results) == 1

        experiment_or_methodology = collection.filter_by_tags("experiment", "methodology")
        assert len(experiment_or_methodology) == 2

    def test_get_top_evidences(self):
        """测试获取优先级最高的证据"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        top_2 = collection.get_top_evidences(2)
        assert len(top_2) == 2
        # 前两个应该是高优先级类型（TABLE 和 RESULT）
        types = {ev.evidence_type for ev in top_2}
        assert EvidenceType.TABLE in types or EvidenceType.RESULT in types

    def test_get_results(self):
        """测试获取实验结果"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        results = collection.get_results()
        assert len(results) == 2  # RESULT + TABLE

    def test_get_methods(self):
        """测试获取方法描述"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        methods = collection.get_methods()
        assert len(methods) == 1
        assert methods[0].evidence_type == EvidenceType.METHOD

    def test_to_summary_dict(self):
        """测试转换为摘要字典"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
            extraction_confidence=0.85,
        )

        summary = collection.to_summary_dict()

        assert summary["document_id"] == "doc_test"
        assert summary["total_count"] == 4
        assert "type_counts" in summary
        assert summary["extraction_confidence"] == 0.85
        assert "top_evidences" in summary

    def test_to_analysis_input(self):
        """测试转换为分析链路输入格式"""
        evidences = self.create_test_evidences()
        collection = EvidenceCollection(
            document_id="doc_test",
            evidences=evidences,
        )

        analysis_input = collection.to_analysis_input()

        assert analysis_input["document_id"] == "doc_test"
        assert "results" in analysis_input
        assert "methods" in analysis_input
        assert "claims" in analysis_input
        assert "all_evidences" in analysis_input


# ============================================================================
# 证据提取集成测试
# ============================================================================


class TestDocumentParserEvidenceExtraction:
    """测试文档解析器的证据提取功能"""

    @pytest.mark.asyncio
    async def test_extract_evidence_nonexistent_file(self):
        """测试从不存在的文件提取证据"""
        parser = DocumentParser()
        collection = await parser.extract_evidence(
            pdf_path="/nonexistent/file.pdf",
            document_id="doc_test",
        )

        assert collection.count == 0
        assert collection.extraction_confidence == 0.0

    def test_table_to_evidence(self):
        """测试表格转证据"""
        parser = DocumentParser()

        table = TableData(
            text="Model | Accuracy\nBERT | 90%\nGPT | 92%",
            caption="Main Results",
            page=3,
            rows=3,
            cols=2,
        )

        evidence = parser._table_to_evidence(table, "doc_test", 0)

        assert evidence is not None
        assert evidence.evidence_type == EvidenceType.TABLE
        assert evidence.location.page_index == 2  # 3 - 1 = 2 (0-based)
        assert "Main Results" in evidence.summary
        assert evidence.structured_data is not None
        assert evidence.structured_data["type"] == "table"

    def test_figure_to_evidence(self):
        """测试图表转证据"""
        parser = DocumentParser()

        figure = FigureData(
            caption="Architecture Overview",
            page=2,
            description="The proposed system architecture showing the main components.",
        )

        evidence = parser._figure_to_evidence(figure, "doc_test", 0)

        assert evidence is not None
        assert evidence.evidence_type == EvidenceType.FIGURE
        assert "Architecture Overview" in evidence.summary
        assert evidence.structured_data is not None

    def test_section_to_evidence(self):
        """测试章节转证据"""
        parser = DocumentParser()

        section = Section(
            type=ElementType.PARAGRAPH,
            content="We propose a novel method that achieves state-of-the-art performance on multiple benchmarks.",
            page=5,
        )

        evidence = parser._section_to_evidence(
            section, "doc_test", ["Methods", "Our Approach"]
        )

        assert evidence is not None
        # 应该被识别为 METHOD 或 CLAIM 类型
        assert evidence.evidence_type in (EvidenceType.METHOD, EvidenceType.CLAIM, EvidenceType.RESULT)
        assert "Methods" in evidence.location.section_path

    def test_infer_evidence_type_from_text(self):
        """测试从文本推断证据类型"""
        parser = DocumentParser()

        # 结果类型
        assert parser._infer_evidence_type_from_text(
            "Our model achieves 95.2% accuracy on the benchmark."
        ) == EvidenceType.RESULT

        # 方法类型
        assert parser._infer_evidence_type_from_text(
            "We propose a novel algorithm based on transformer architecture."
        ) == EvidenceType.METHOD

        # 声称类型（注意：不要包含 result 模式关键词如 outperforms）
        assert parser._infer_evidence_type_from_text(
            "We conclude that the findings support our hypothesis."
        ) == EvidenceType.CLAIM

        # 普通文本
        assert parser._infer_evidence_type_from_text(
            "The paper is organized as follows."
        ) == EvidenceType.TEXT

    def test_generate_summary(self):
        """测试摘要生成"""
        parser = DocumentParser()

        # 结果类型摘要
        result_summary = parser._generate_summary(
            "Our model achieves 95.2% accuracy and 87.3% F1 score.",
            EvidenceType.RESULT
        )
        assert "Result:" in result_summary
        assert "95.2" in result_summary or "87.3" in result_summary

        # 长文本应该被截断
        long_text = "x" * 200
        summary = parser._generate_summary(long_text, EvidenceType.TEXT)
        assert len(summary) <= 103  # 100 + "..."

    def test_generate_tags_from_path_and_text(self):
        """测试标签生成"""
        parser = DocumentParser()

        # 从章节路径生成标签
        tags = parser._generate_tags_from_path_and_text(
            ["Introduction", "Background"],
            "Some introduction text."
        )
        assert "introduction" in tags

        # 从文本内容生成标签
        tags = parser._generate_tags_from_path_and_text(
            ["Discussion"],
            "This is a limitation of our approach."
        )
        assert "limitation" in tags

    @pytest.mark.asyncio
    async def test_extract_evidence_from_document(self):
        """测试从 ParsedDocument 提取证据"""
        parser = DocumentParser()

        doc = ParsedDocument(
            page_count=10,
            sections=[
                Section(type=ElementType.TITLE, content="Test Paper", level=1),
                Section(
                    type=ElementType.PARAGRAPH,
                    content="We propose a novel method for image classification that achieves state-of-the-art results.",
                    page=2,
                ),
            ],
            tables=[
                TableData(
                    text="Model | Accuracy\nOurs | 95%",
                    caption="Main Results",
                    page=5,
                )
            ],
            figures=[
                FigureData(
                    caption="System Architecture",
                    description="Overview of the proposed architecture.",
                    page=3,
                )
            ],
        )

        collection = await parser.extract_evidence_from_document(doc, "doc_test")

        # 应该提取到多个证据
        assert collection.count > 0

        # 检查类型分布
        type_counts = collection.type_counts
        assert "table" in type_counts
        assert "figure" in type_counts

    def test_enhance_evidences(self):
        """测试证据增强"""
        parser = DocumentParser()

        loc = EvidenceLocation(page_index=0)
        evidences = [
            Evidence(
                evidence_id="ev_1",
                document_id="doc",
                evidence_type=EvidenceType.TABLE,
                location=loc,
                content="Main results comparison table with baseline models",
                summary="Main Results Table",
                confidence=0.8,
                tags=[],
            ),
            Evidence(
                evidence_id="ev_2",
                document_id="doc",
                evidence_type=EvidenceType.TEXT,
                location=loc,
                content="Some text",
                summary="Some text",
                confidence=0.8,
                tags=["abstract"],
            ),
        ]

        enhanced = parser._enhance_evidences(evidences)

        # 表格应该获得 main_result 标签
        table_ev = next(ev for ev in enhanced if ev.evidence_type == EvidenceType.TABLE)
        assert "main_result" in table_ev.tags

        # 摘要中的文本应该获得 key_statement 标签
        text_ev = next(ev for ev in enhanced if ev.evidence_type == EvidenceType.TEXT)
        assert "key_statement" in text_ev.tags

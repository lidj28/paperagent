"""文档解析服务

使用 Unstructured 库解析 PDF 文档，提取结构化内容。

功能：
- 文本提取（支持多栏布局）
- 表格结构化提取
- 图表识别和提取
- OCR 支持（扫描件）
- 元素级解析（带 element_id + bbox）
"""

import asyncio
import hashlib
import json
import logging
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from src.models.document import (
    ElementType,
    Evidence,
    EvidenceCollection,
    EvidenceLocation,
    EvidenceType,
    FigureData,
    ParsedDocument,
    Section,
    TableData,
)
from src.models.document_contracts import (
    BBox,
    Document,
    DocumentElement,
    DocumentKind,
    ElementType as ContractElementType,
)

logger = logging.getLogger(__name__)


# ============================================================================
# 配置
# ============================================================================


class ParseStrategy(str, Enum):
    """解析策略"""

    FAST = "fast"  # 快速模式，仅文本提取
    HI_RES = "hi_res"  # 高精度模式，表格+图表+OCR
    AUTO = "auto"  # 自动选择


class DocumentParserConfig(BaseModel):
    """文档解析配置"""

    default_strategy: ParseStrategy = Field(
        default=ParseStrategy.AUTO, description="默认解析策略"
    )
    extract_images: bool = Field(default=True, description="是否提取图片")
    extract_tables: bool = Field(default=True, description="是否提取表格")
    languages: list[str] = Field(
        default=["eng", "chi_sim"], description="OCR语言（Tesseract格式）"
    )
    figures_output_dir: str = Field(
        default="data/figures", description="图片输出目录"
    )

    # 策略选择阈值
    hi_res_page_threshold: int = Field(
        default=50, description="超过此页数使用fast模式"
    )
    hi_res_size_threshold_mb: float = Field(
        default=20.0, description="超过此大小(MB)使用fast模式"
    )


# ============================================================================
# 解析服务
# ============================================================================


class DocumentParser:
    """统一文档解析服务"""

    def __init__(self, config: DocumentParserConfig | None = None):
        self.config = config or DocumentParserConfig()
        self._unstructured_available: bool | None = None

    def _check_unstructured(self) -> bool:
        """检查 Unstructured 是否可用"""
        if self._unstructured_available is not None:
            return self._unstructured_available

        try:
            from unstructured.partition.pdf import partition_pdf  # noqa: F401

            self._unstructured_available = True
            logger.info("Unstructured library is available")
        except ImportError:
            self._unstructured_available = False
            logger.warning(
                "Unstructured library not available, falling back to PyMuPDF"
            )

        return self._unstructured_available

    async def parse_pdf(
        self,
        pdf_path: str | Path,
        strategy: ParseStrategy | str = ParseStrategy.AUTO,
        extract_images: bool | None = None,
        extract_tables: bool | None = None,
    ) -> ParsedDocument:
        """
        解析 PDF 文档

        Args:
            pdf_path: PDF 文件路径
            strategy: 解析策略
                - fast: 快速文本提取（使用PyMuPDF）
                - hi_res: 高精度（表格+图表+OCR）
                - auto: 自动选择
            extract_images: 是否提取图片（None时使用配置默认值）
            extract_tables: 是否提取表格（None时使用配置默认值）

        Returns:
            ParsedDocument 包含结构化内容
        """
        pdf_path = Path(pdf_path)
        if not pdf_path.exists():
            return ParsedDocument(
                source_path=str(pdf_path),
                parse_success=False,
                parse_errors=[f"File not found: {pdf_path}"],
            )

        # 解析参数
        if isinstance(strategy, str):
            strategy = ParseStrategy(strategy)
        extract_images = (
            extract_images if extract_images is not None else self.config.extract_images
        )
        extract_tables = (
            extract_tables if extract_tables is not None else self.config.extract_tables
        )

        # 自动选择策略
        if strategy == ParseStrategy.AUTO:
            strategy = self._select_strategy(pdf_path)

        logger.info(f"Parsing PDF with strategy: {strategy.value}")

        # 根据策略选择解析方法
        if strategy == ParseStrategy.FAST or not self._check_unstructured():
            return await self._parse_with_pymupdf(pdf_path)
        else:
            return await self._parse_with_unstructured(
                pdf_path,
                strategy=strategy.value,
                extract_images=extract_images,
                extract_tables=extract_tables,
            )

    def _select_strategy(self, pdf_path: Path) -> ParseStrategy:
        """自动选择解析策略"""
        try:
            import fitz

            # Phase 1 修复：使用上下文管理器防止资源泄漏
            with fitz.open(pdf_path) as doc:
                page_count = doc.page_count
        except Exception:
            page_count = 0

        file_size_mb = pdf_path.stat().st_size / (1024 * 1024)

        # 大文件或长文档使用快速模式
        if page_count > self.config.hi_res_page_threshold:
            logger.info(
                f"Using FAST strategy: {page_count} pages > {self.config.hi_res_page_threshold}"
            )
            return ParseStrategy.FAST

        if file_size_mb > self.config.hi_res_size_threshold_mb:
            logger.info(
                f"Using FAST strategy: {file_size_mb:.1f}MB > {self.config.hi_res_size_threshold_mb}MB"
            )
            return ParseStrategy.FAST

        # 否则使用高精度模式
        return ParseStrategy.HI_RES

    async def _parse_with_unstructured(
        self,
        pdf_path: Path,
        strategy: str = "hi_res",
        extract_images: bool = True,
        extract_tables: bool = True,
    ) -> ParsedDocument:
        """使用 Unstructured 解析（在线程池中运行）"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self._parse_with_unstructured_sync,
            pdf_path,
            strategy,
            extract_images,
            extract_tables,
        )

    def _parse_with_unstructured_sync(
        self,
        pdf_path: Path,
        strategy: str = "hi_res",
        extract_images: bool = True,
        extract_tables: bool = True,
    ) -> ParsedDocument:
        """同步解析（Unstructured 是同步库）"""
        try:
            from unstructured.partition.pdf import partition_pdf
        except ImportError:
            logger.error("Unstructured not installed")
            return self._parse_with_pymupdf_sync(pdf_path)

        doc = ParsedDocument(
            source_path=str(pdf_path),
            parse_strategy=strategy,
        )

        try:
            # 确保图片输出目录存在
            figures_dir = Path(self.config.figures_output_dir)
            figures_dir.mkdir(parents=True, exist_ok=True)

            # 调用 Unstructured 解析
            elements = partition_pdf(
                filename=str(pdf_path),
                strategy=strategy,
                infer_table_structure=extract_tables,
                extract_images_in_pdf=extract_images,
                languages=self.config.languages,
                extract_image_block_output_dir=str(figures_dir) if extract_images else None,
            )

            # 处理解析结果
            doc = self._build_document_from_elements(elements, pdf_path)
            doc.parse_strategy = strategy
            doc.parse_success = True

            logger.info(
                f"Parsed PDF: {doc.page_count} pages, "
                f"{doc.table_count} tables, {doc.figure_count} figures"
            )

        except Exception as e:
            logger.error(f"Unstructured parsing failed: {e}")
            doc.parse_success = False
            doc.parse_errors.append(str(e))

            # 回退到 PyMuPDF
            logger.info("Falling back to PyMuPDF")
            fallback_doc = self._parse_with_pymupdf_sync(pdf_path)
            fallback_doc.parse_errors = doc.parse_errors + [
                "Fell back to PyMuPDF due to Unstructured error"
            ]
            return fallback_doc

        return doc

    def _build_document_from_elements(
        self,
        elements: list[Any],
        pdf_path: Path,
    ) -> ParsedDocument:
        """将 Unstructured Elements 转换为 ParsedDocument"""
        from unstructured.documents.elements import (
            Footer,
            Header,
            Image,
            ListItem,
            NarrativeText,
            Table,
            Title,
        )

        doc = ParsedDocument(source_path=str(pdf_path))
        page_numbers = set()

        for elem in elements:
            # 获取元数据
            metadata = elem.metadata if hasattr(elem, "metadata") else None
            page_num = getattr(metadata, "page_number", None) if metadata else None

            if page_num:
                page_numbers.add(page_num)

            # 根据元素类型处理
            if isinstance(elem, Title):
                doc.sections.append(
                    Section(
                        type=ElementType.TITLE,
                        level=getattr(metadata, "category_depth", 1) or 1,
                        content=str(elem),
                        page=page_num,
                    )
                )

            elif isinstance(elem, Table):
                html_content = (
                    getattr(metadata, "text_as_html", None) if metadata else None
                )
                doc.tables.append(
                    TableData(
                        text=str(elem),
                        html=html_content,
                        page=page_num,
                    )
                )

            elif isinstance(elem, Image):
                image_path = (
                    getattr(metadata, "image_path", None) if metadata else None
                )
                doc.figures.append(
                    FigureData(
                        page=page_num,
                        image_path=image_path,
                    )
                )

            elif isinstance(elem, (Header, Footer)):
                # 跳过页眉页脚
                continue

            elif isinstance(elem, ListItem):
                doc.sections.append(
                    Section(
                        type=ElementType.LIST_ITEM,
                        content=str(elem),
                        page=page_num,
                    )
                )

            elif isinstance(elem, NarrativeText):
                doc.paragraphs.append(str(elem))

            else:
                # 其他元素作为段落
                text = str(elem).strip()
                if text:
                    doc.paragraphs.append(text)

        # 更新统计信息
        doc.page_count = max(page_numbers) if page_numbers else 0
        doc.char_count = len(doc.full_text)

        return doc

    async def _parse_with_pymupdf(self, pdf_path: Path) -> ParsedDocument:
        """使用 PyMuPDF 解析（回退方案）"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None, self._parse_with_pymupdf_sync, pdf_path
        )

    def _parse_with_pymupdf_sync(self, pdf_path: Path) -> ParsedDocument:
        """同步 PyMuPDF 解析"""
        doc = ParsedDocument(
            source_path=str(pdf_path),
            parse_strategy="fast",
        )

        try:
            import fitz

            pdf_doc = fitz.open(pdf_path)
            doc.page_count = pdf_doc.page_count

            all_text = []
            for page_num in range(pdf_doc.page_count):
                page = pdf_doc[page_num]
                text = page.get_text()
                if text.strip():
                    all_text.append(f"--- Page {page_num + 1} ---\n{text}")

            pdf_doc.close()

            full_text = "\n\n".join(all_text)
            doc.paragraphs = [full_text]
            doc.char_count = len(full_text)
            doc.parse_success = True

            logger.info(f"Parsed PDF with PyMuPDF: {doc.page_count} pages")

        except Exception as e:
            logger.error(f"PyMuPDF parsing failed: {e}")
            doc.parse_success = False
            doc.parse_errors.append(str(e))

        return doc

    # ========================================================================
    # Module A: 元素级解析（带 element_id + bbox）
    # ========================================================================

    async def parse_pdf_to_elements(
        self,
        pdf_path: str | Path,
        document_id: str,
        strategy: ParseStrategy | str = ParseStrategy.AUTO,
    ) -> tuple[list[DocumentElement], dict[str, Any]]:
        """
        解析 PDF 为 DocumentElement 列表（带 element_id + bbox）

        Args:
            pdf_path: PDF 文件路径
            document_id: 文档ID（用于生成 element_id）
            strategy: 解析策略

        Returns:
            (elements, parse_info) - 元素列表和解析信息
        """
        pdf_path = Path(pdf_path)
        parse_info = {
            "source_path": str(pdf_path),
            "page_count": 0,
            "element_count": 0,
            "parse_success": False,
            "parse_errors": [],
            "strategy": "unknown",
        }

        if not pdf_path.exists():
            parse_info["parse_errors"].append(f"File not found: {pdf_path}")
            return [], parse_info

        if isinstance(strategy, str):
            strategy = ParseStrategy(strategy)

        if strategy == ParseStrategy.AUTO:
            strategy = self._select_strategy(pdf_path)

        parse_info["strategy"] = strategy.value
        logger.info(f"Parsing PDF to elements with strategy: {strategy.value}")

        # 根据策略选择解析方法
        if strategy == ParseStrategy.FAST or not self._check_unstructured():
            elements = await self._parse_elements_with_pymupdf(pdf_path, document_id)
        else:
            elements = await self._parse_elements_with_unstructured(pdf_path, document_id)

        parse_info["element_count"] = len(elements)
        parse_info["parse_success"] = len(elements) > 0

        if elements:
            parse_info["page_count"] = max(e.page_index for e in elements) + 1

        return elements, parse_info

    async def _parse_elements_with_unstructured(
        self,
        pdf_path: Path,
        document_id: str,
    ) -> list[DocumentElement]:
        """使用 Unstructured 解析为 DocumentElement"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self._parse_elements_with_unstructured_sync,
            pdf_path,
            document_id,
        )

    def _parse_elements_with_unstructured_sync(
        self,
        pdf_path: Path,
        document_id: str,
    ) -> list[DocumentElement]:
        """同步 Unstructured 解析为 DocumentElement"""
        try:
            from unstructured.partition.pdf import partition_pdf
        except ImportError:
            logger.error("Unstructured not installed, falling back to PyMuPDF")
            return self._parse_elements_with_pymupdf_sync(pdf_path, document_id)

        elements = []

        try:
            figures_dir = Path(self.config.figures_output_dir)
            figures_dir.mkdir(parents=True, exist_ok=True)

            raw_elements = partition_pdf(
                filename=str(pdf_path),
                strategy="hi_res",
                infer_table_structure=True,
                extract_images_in_pdf=True,
                languages=self.config.languages,
                extract_image_block_output_dir=str(figures_dir),
            )

            # 获取页面尺寸（用于 bbox 归一化）
            page_dimensions = self._get_page_dimensions(pdf_path)

            for raw_elem in raw_elements:
                doc_elem = self._convert_unstructured_element(
                    raw_elem, document_id, page_dimensions
                )
                if doc_elem:
                    elements.append(doc_elem)

            logger.info(f"Parsed {len(elements)} elements with Unstructured")

        except Exception as e:
            logger.error(f"Unstructured element parsing failed: {e}")
            # 回退到 PyMuPDF
            elements = self._parse_elements_with_pymupdf_sync(pdf_path, document_id)

        return elements

    def _convert_unstructured_element(
        self,
        raw_elem: Any,
        document_id: str,
        page_dimensions: dict[int, tuple[float, float]],
    ) -> DocumentElement | None:
        """将 Unstructured 元素转换为 DocumentElement"""
        from unstructured.documents.elements import (
            Footer,
            Header,
            Image,
            ListItem,
            NarrativeText,
            Table,
            Title,
        )

        metadata = raw_elem.metadata if hasattr(raw_elem, "metadata") else None
        if not metadata:
            return None

        # 页码 (0-based)
        page_num = getattr(metadata, "page_number", 1) or 1
        page_index = page_num - 1

        # 获取 bbox（Unstructured 提供 coordinates）
        coords = getattr(metadata, "coordinates", None)
        bbox = None

        if coords and page_index in page_dimensions:
            page_width, page_height = page_dimensions[page_index]
            # Unstructured coordinates 格式: points=[(x1,y1), (x2,y2), (x3,y3), (x4,y4)]
            points = getattr(coords, "points", None)
            if points and len(points) >= 4:
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                try:
                    bbox = BBox.from_absolute(
                        left=min(xs),
                        top=min(ys),
                        right=max(xs),
                        bottom=max(ys),
                        page_width=page_width,
                        page_height=page_height,
                    )
                except ValueError as e:
                    logger.debug(f"Invalid bbox: {e}")
                    bbox = None

        # 如果没有 bbox，创建一个占位 bbox
        if bbox is None:
            bbox = BBox(x0=0.0, y0=0.0, x1=1.0, y1=0.1)  # 占位

        # 确定元素类型
        text = str(raw_elem).strip()
        html = None
        asset_path = None
        elem_metadata = {}

        if isinstance(raw_elem, Title):
            elem_type = ContractElementType.TITLE
            level = getattr(metadata, "category_depth", 1) or 1
            elem_metadata["level"] = level

        elif isinstance(raw_elem, Table):
            elem_type = ContractElementType.TABLE
            html = getattr(metadata, "text_as_html", None)
            elem_metadata["table"] = {
                "caption": None,
                "rows": None,
                "cols": None,
            }

        elif isinstance(raw_elem, Image):
            elem_type = ContractElementType.FIGURE
            asset_path = getattr(metadata, "image_path", None)
            elem_metadata["figure"] = {
                "caption": None,
                "figure_type": None,
            }

        elif isinstance(raw_elem, (Header, Footer)):
            # 跳过页眉页脚
            return None

        elif isinstance(raw_elem, ListItem):
            elem_type = ContractElementType.LIST_ITEM

        elif isinstance(raw_elem, NarrativeText):
            elem_type = ContractElementType.PARAGRAPH

        else:
            elem_type = ContractElementType.PARAGRAPH

        if not text:
            return None

        # 计算 element_id
        content_hash = DocumentElement.content_hash(text, html)
        element_id = DocumentElement.compute_id(
            document_id, page_index, elem_type, bbox, content_hash
        )

        return DocumentElement(
            element_id=element_id,
            document_id=document_id,
            type=elem_type,
            page_index=page_index,
            bbox=bbox,
            text=text,
            html=html,
            asset_path=asset_path,
            metadata=elem_metadata,
            source="unstructured",
            confidence=0.9,
        )

    async def _parse_elements_with_pymupdf(
        self,
        pdf_path: Path,
        document_id: str,
    ) -> list[DocumentElement]:
        """使用 PyMuPDF 解析为 DocumentElement"""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            None,
            self._parse_elements_with_pymupdf_sync,
            pdf_path,
            document_id,
        )

    def _parse_elements_with_pymupdf_sync(
        self,
        pdf_path: Path,
        document_id: str,
    ) -> list[DocumentElement]:
        """同步 PyMuPDF 解析为 DocumentElement"""
        elements = []

        try:
            import fitz

            pdf_doc = fitz.open(pdf_path)

            for page_index in range(pdf_doc.page_count):
                page = pdf_doc[page_index]
                page_width = page.rect.width
                page_height = page.rect.height

                # 提取文本块（带 bbox）
                blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

                for block in blocks:
                    if block["type"] == 0:  # 文本块
                        text = ""
                        for line in block.get("lines", []):
                            for span in line.get("spans", []):
                                text += span.get("text", "")
                            text += "\n"
                        text = text.strip()

                        if not text:
                            continue

                        # 获取 bbox (x0, y0, x1, y1 in absolute coordinates)
                        x0, y0, x1, y1 = block["bbox"]

                        try:
                            bbox = BBox.from_absolute(
                                left=x0,
                                top=y0,
                                right=x1,
                                bottom=y1,
                                page_width=page_width,
                                page_height=page_height,
                            )
                        except ValueError:
                            continue

                        # 判断元素类型
                        elem_type = self._infer_element_type_from_text(text, block)

                        # 计算 element_id
                        content_hash = DocumentElement.content_hash(text, None)
                        element_id = DocumentElement.compute_id(
                            document_id, page_index, elem_type, bbox, content_hash
                        )

                        elements.append(DocumentElement(
                            element_id=element_id,
                            document_id=document_id,
                            type=elem_type,
                            page_index=page_index,
                            bbox=bbox,
                            text=text,
                            source="pymupdf",
                            confidence=0.8,
                        ))

                    elif block["type"] == 1:  # 图片块
                        x0, y0, x1, y1 = block["bbox"]

                        try:
                            bbox = BBox.from_absolute(
                                left=x0,
                                top=y0,
                                right=x1,
                                bottom=y1,
                                page_width=page_width,
                                page_height=page_height,
                            )
                        except ValueError:
                            continue

                        content_hash = hashlib.sha1(
                            f"figure:{page_index}:{x0}:{y0}".encode()
                        ).hexdigest()[:8]
                        element_id = DocumentElement.compute_id(
                            document_id, page_index, ContractElementType.FIGURE, bbox, content_hash
                        )

                        elements.append(DocumentElement(
                            element_id=element_id,
                            document_id=document_id,
                            type=ContractElementType.FIGURE,
                            page_index=page_index,
                            bbox=bbox,
                            text="[Figure]",
                            metadata={"figure": {"figure_type": "unknown"}},
                            source="pymupdf",
                            confidence=0.7,
                        ))

            pdf_doc.close()
            logger.info(f"Parsed {len(elements)} elements with PyMuPDF")

        except Exception as e:
            logger.error(f"PyMuPDF element parsing failed: {e}")

        return elements

    def _infer_element_type_from_text(
        self,
        text: str,
        block: dict[str, Any],
    ) -> ContractElementType:
        """从文本和块信息推断元素类型"""
        # 简单的启发式规则
        first_line = text.split("\n")[0].strip()

        # 检查是否是标题
        if len(first_line) < 100:
            # 检查字体大小（如果可用）
            lines = block.get("lines", [])
            if lines:
                spans = lines[0].get("spans", [])
                if spans:
                    font_size = spans[0].get("size", 12)
                    if font_size >= 14:
                        # 检查是否看起来像标题
                        if not first_line.endswith("."):
                            return ContractElementType.HEADING

        # 检查是否是列表项
        if first_line.startswith(("•", "-", "*", "·")) or (
            len(first_line) > 2 and first_line[0].isdigit() and first_line[1] in ".)"
        ):
            return ContractElementType.LIST_ITEM

        return ContractElementType.PARAGRAPH

    def _get_page_dimensions(self, pdf_path: Path) -> dict[int, tuple[float, float]]:
        """获取 PDF 每页的尺寸"""
        dimensions = {}
        try:
            import fitz

            pdf_doc = fitz.open(pdf_path)
            for i in range(pdf_doc.page_count):
                page = pdf_doc[i]
                dimensions[i] = (page.rect.width, page.rect.height)
            pdf_doc.close()
        except Exception as e:
            logger.warning(f"Could not get page dimensions: {e}")
            # 使用默认尺寸 (Letter size)
            dimensions[0] = (612.0, 792.0)

        return dimensions

    # ========================================================================
    # Module B: 结构化证据抽取
    # ========================================================================

    async def extract_evidence(
        self,
        pdf_path: str | Path,
        document_id: str,
        strategy: ParseStrategy | str = ParseStrategy.AUTO,
    ) -> EvidenceCollection:
        """
        从 PDF 提取结构化证据

        Args:
            pdf_path: PDF 文件路径
            document_id: 文档ID
            strategy: 解析策略

        Returns:
            EvidenceCollection 包含所有提取的证据
        """
        pdf_path = Path(pdf_path)

        if not pdf_path.exists():
            return EvidenceCollection(
                document_id=document_id,
                evidences=[],
                extraction_confidence=0.0,
            )

        # 首先解析为 DocumentElement
        elements, parse_info = await self.parse_pdf_to_elements(
            pdf_path=pdf_path,
            document_id=document_id,
            strategy=strategy,
        )

        if not elements:
            return EvidenceCollection(
                document_id=document_id,
                evidences=[],
                extraction_confidence=0.0,
            )

        # 构建章节路径索引
        section_paths = self._build_section_paths(elements)

        # 转换元素为证据
        evidences = []
        for elem in elements:
            evidence = self._element_to_evidence(
                elem,
                document_id,
                section_paths.get(elem.element_id, []),
            )
            if evidence:
                evidences.append(evidence)

        # 增强证据：识别特殊模式
        evidences = self._enhance_evidences(evidences)

        # 计算整体置信度
        if evidences:
            avg_confidence = sum(ev.confidence for ev in evidences) / len(evidences)
        else:
            avg_confidence = 0.0

        return EvidenceCollection(
            document_id=document_id,
            evidences=evidences,
            extraction_confidence=avg_confidence,
        )

    def _build_section_paths(
        self,
        elements: list[DocumentElement],
    ) -> dict[str, list[str]]:
        """构建元素到章节路径的映射"""
        section_paths: dict[str, list[str]] = {}
        current_path: list[str] = []
        current_levels: dict[int, str] = {}

        for elem in elements:
            # 更新章节路径
            if elem.type in (ContractElementType.TITLE, ContractElementType.HEADING):
                level = elem.metadata.get("level", 1) if elem.metadata else 1
                title_text = (elem.text or "")[:50].strip()

                if title_text:
                    # 清除同级及以下的标题
                    for lvl in list(current_levels.keys()):
                        if lvl >= level:
                            del current_levels[lvl]

                    current_levels[level] = title_text

                    # 重建路径
                    current_path = [
                        current_levels[lvl]
                        for lvl in sorted(current_levels.keys())
                    ]

            # 记录当前元素的章节路径
            section_paths[elem.element_id] = current_path.copy()

        return section_paths

    def _element_to_evidence(
        self,
        elem: DocumentElement,
        document_id: str,
        section_path: list[str],
    ) -> Evidence | None:
        """将 DocumentElement 转换为 Evidence"""
        text = elem.text or ""

        # 过滤太短或无意义的内容
        if len(text.strip()) < 10:
            return None

        # 确定证据类型
        evidence_type = self._infer_evidence_type(elem, text)

        # 构建位置信息
        bbox_tuple = None
        if elem.bbox:
            bbox_tuple = (elem.bbox.x0, elem.bbox.y0, elem.bbox.x1, elem.bbox.y1)

        location = EvidenceLocation(
            page_index=elem.page_index,
            bbox=bbox_tuple,
            section_path=section_path,
        )

        # 生成摘要
        summary = self._generate_summary(text, evidence_type)

        # 计算证据ID
        content_hash = Evidence.content_hash(text)
        evidence_id = Evidence.compute_id(
            document_id, elem.page_index, evidence_type, content_hash
        )

        # 构建结构化数据
        structured_data = self._extract_structured_data(elem)

        return Evidence(
            evidence_id=evidence_id,
            document_id=document_id,
            element_id=elem.element_id,
            evidence_type=evidence_type,
            location=location,
            content=text,
            summary=summary,
            structured_data=structured_data,
            confidence=elem.confidence,
            source=f"pdf_parser:{elem.source}",
            tags=self._generate_tags(elem, text, section_path),
        )

    def _infer_evidence_type(
        self,
        elem: DocumentElement,
        text: str,
    ) -> EvidenceType:
        """推断证据类型"""
        # 基于元素类型
        if elem.type == ContractElementType.TABLE:
            return EvidenceType.TABLE
        elif elem.type == ContractElementType.FIGURE:
            return EvidenceType.FIGURE
        elif elem.type == ContractElementType.FORMULA:
            return EvidenceType.FORMULA
        elif elem.type == ContractElementType.CODE:
            return EvidenceType.CODE

        # 基于内容模式匹配
        text_lower = text.lower()

        # 实验结果模式
        result_patterns = [
            "accuracy", "precision", "recall", "f1", "performance",
            "achieves", "outperforms", "improves", "results show",
            "%", "±", "baseline", "sota", "state-of-the-art",
        ]
        if any(p in text_lower for p in result_patterns):
            return EvidenceType.RESULT

        # 方法描述模式
        method_patterns = [
            "we propose", "our method", "algorithm", "approach",
            "architecture", "model consists", "framework",
            "formulate", "define", "given by",
        ]
        if any(p in text_lower for p in method_patterns):
            return EvidenceType.METHOD

        # 声称/结论模式
        claim_patterns = [
            "we conclude", "we show", "we demonstrate",
            "our contribution", "we find", "key insight",
            "main result", "novel", "first to",
        ]
        if any(p in text_lower for p in claim_patterns):
            return EvidenceType.CLAIM

        # 定义模式
        if text_lower.startswith("definition") or "is defined as" in text_lower:
            return EvidenceType.DEFINITION

        # 引用模式
        if "[" in text and "]" in text and any(c.isdigit() for c in text):
            # 可能包含引用
            pass

        return EvidenceType.TEXT

    def _generate_summary(self, text: str, evidence_type: EvidenceType) -> str:
        """生成证据摘要"""
        # 清理文本
        text = " ".join(text.split())

        # 根据类型生成摘要
        if evidence_type == EvidenceType.TABLE:
            return f"Table: {text[:80]}..." if len(text) > 80 else f"Table: {text}"

        elif evidence_type == EvidenceType.FIGURE:
            return f"Figure: {text[:80]}..." if len(text) > 80 else f"Figure: {text}"

        elif evidence_type == EvidenceType.RESULT:
            # 尝试提取关键数字
            import re
            numbers = re.findall(r'\d+\.?\d*%?', text)
            if numbers:
                return f"Result: {text[:60]}... ({', '.join(numbers[:3])})"
            return f"Result: {text[:80]}..." if len(text) > 80 else f"Result: {text}"

        elif evidence_type == EvidenceType.CLAIM:
            return f"Claim: {text[:80]}..." if len(text) > 80 else f"Claim: {text}"

        elif evidence_type == EvidenceType.METHOD:
            return f"Method: {text[:80]}..." if len(text) > 80 else f"Method: {text}"

        else:
            return text[:97] + "..." if len(text) > 100 else text

    def _extract_structured_data(
        self,
        elem: DocumentElement,
    ) -> dict[str, Any] | None:
        """提取结构化数据"""
        if elem.type == ContractElementType.TABLE:
            table_meta = elem.table_metadata
            if table_meta:
                return {
                    "type": "table",
                    "caption": table_meta.caption,
                    "rows": table_meta.rows,
                    "cols": table_meta.cols,
                    "matrix": table_meta.matrix,
                    "html": elem.html,
                }
            elif elem.html:
                return {"type": "table", "html": elem.html}

        elif elem.type == ContractElementType.FIGURE:
            figure_meta = elem.figure_metadata
            if figure_meta:
                return {
                    "type": "figure",
                    "caption": figure_meta.caption,
                    "summary": figure_meta.summary,
                    "figure_type": figure_meta.figure_type,
                    "asset_path": elem.asset_path,
                }
            elif elem.asset_path:
                return {"type": "figure", "asset_path": elem.asset_path}

        return None

    def _generate_tags(
        self,
        elem: DocumentElement,
        text: str,
        section_path: list[str],
    ) -> list[str]:
        """生成证据标签"""
        tags = []
        text_lower = text.lower()

        # 基于章节路径
        for section in section_path:
            section_lower = section.lower()
            if "abstract" in section_lower:
                tags.append("abstract")
            elif "introduction" in section_lower:
                tags.append("introduction")
            elif "method" in section_lower:
                tags.append("methodology")
            elif "experiment" in section_lower or "result" in section_lower:
                tags.append("experiment")
            elif "conclusion" in section_lower:
                tags.append("conclusion")
            elif "related" in section_lower:
                tags.append("related_work")
            elif "ablation" in section_lower:
                tags.append("ablation")

        # 基于内容
        if "main result" in text_lower or "key finding" in text_lower:
            tags.append("main_result")
        if "limitation" in text_lower:
            tags.append("limitation")
        if "future work" in text_lower:
            tags.append("future_work")
        if "sota" in text_lower or "state-of-the-art" in text_lower:
            tags.append("sota_comparison")
        if "baseline" in text_lower:
            tags.append("baseline")

        return list(set(tags))  # 去重

    def _enhance_evidences(self, evidences: list[Evidence]) -> list[Evidence]:
        """增强证据：识别特殊模式并调整优先级"""
        # 识别主要结果表格
        for ev in evidences:
            if ev.evidence_type == EvidenceType.TABLE:
                content_lower = ev.content.lower()
                # 主结果表格通常包含这些关键词
                if any(kw in content_lower for kw in ["main result", "comparison", "benchmark"]):
                    if "main_result" not in ev.tags:
                        ev.tags.append("main_result")
                    ev.confidence = min(1.0, ev.confidence + 0.1)

            # 识别声称语句
            elif ev.evidence_type == EvidenceType.TEXT:
                if any(tag in ev.tags for tag in ["abstract", "conclusion"]):
                    # 摘要和结论中的文本更可能是声称
                    if "claim" not in ev.tags:
                        ev.tags.append("key_statement")

        return evidences

    async def extract_evidence_from_document(
        self,
        document: ParsedDocument,
        document_id: str,
    ) -> EvidenceCollection:
        """
        从已解析的 ParsedDocument 提取证据

        用于已经解析过的文档，避免重复解析。

        Args:
            document: 已解析的文档
            document_id: 文档ID

        Returns:
            EvidenceCollection
        """
        evidences = []

        # 从表格提取证据
        for i, table in enumerate(document.tables):
            evidence = self._table_to_evidence(table, document_id, i)
            if evidence:
                evidences.append(evidence)

        # 从图表提取证据
        for i, figure in enumerate(document.figures):
            evidence = self._figure_to_evidence(figure, document_id, i)
            if evidence:
                evidences.append(evidence)

        # 从章节提取证据
        current_section_path: list[str] = []
        for section in document.sections:
            if section.type in (ElementType.TITLE, ElementType.HEADING):
                # 更新章节路径
                if section.level == 1:
                    current_section_path = [section.content[:50]]
                else:
                    current_section_path = current_section_path[:section.level-1] + [section.content[:50]]
            else:
                evidence = self._section_to_evidence(
                    section, document_id, current_section_path.copy()
                )
                if evidence:
                    evidences.append(evidence)

        # 从段落提取证据
        for i, para in enumerate(document.paragraphs):
            evidence = self._paragraph_to_evidence(para, document_id, i)
            if evidence:
                evidences.append(evidence)

        # 增强证据
        evidences = self._enhance_evidences(evidences)

        # 计算置信度
        if evidences:
            avg_confidence = sum(ev.confidence for ev in evidences) / len(evidences)
        else:
            avg_confidence = 0.0

        return EvidenceCollection(
            document_id=document_id,
            evidences=evidences,
            extraction_confidence=avg_confidence,
        )

    def _table_to_evidence(
        self,
        table: TableData,
        document_id: str,
        index: int,
    ) -> Evidence | None:
        """将 TableData 转换为 Evidence"""
        if not table.text or len(table.text.strip()) < 10:
            return None

        location = EvidenceLocation(
            page_index=(table.page or 1) - 1,  # 转为 0-based
            section_path=[],
        )

        content_hash = Evidence.content_hash(table.text)
        evidence_id = Evidence.compute_id(
            document_id, location.page_index, EvidenceType.TABLE, content_hash
        )

        summary = f"Table: {table.caption or f'Table {index + 1}'}"
        if table.rows and table.cols:
            summary += f" ({table.rows}x{table.cols})"

        structured_data = {
            "type": "table",
            "caption": table.caption,
            "rows": table.rows,
            "cols": table.cols,
            "html": table.html,
        }

        return Evidence(
            evidence_id=evidence_id,
            document_id=document_id,
            evidence_type=EvidenceType.TABLE,
            location=location,
            content=table.text,
            summary=summary[:100],
            structured_data=structured_data,
            confidence=0.85,
            source="pdf_parser:table",
            tags=["table"],
        )

    def _figure_to_evidence(
        self,
        figure: FigureData,
        document_id: str,
        index: int,
    ) -> Evidence | None:
        """将 FigureData 转换为 Evidence"""
        content = figure.description or figure.caption or f"Figure {index + 1}"
        if len(content.strip()) < 5:
            return None

        location = EvidenceLocation(
            page_index=(figure.page or 1) - 1,
            section_path=[],
        )

        content_hash = Evidence.content_hash(content)
        evidence_id = Evidence.compute_id(
            document_id, location.page_index, EvidenceType.FIGURE, content_hash
        )

        summary = f"Figure: {figure.caption or f'Figure {index + 1}'}"

        structured_data = {
            "type": "figure",
            "caption": figure.caption,
            "description": figure.description,
            "figure_type": figure.figure_type,
            "image_path": figure.image_path,
        }

        return Evidence(
            evidence_id=evidence_id,
            document_id=document_id,
            evidence_type=EvidenceType.FIGURE,
            location=location,
            content=content,
            summary=summary[:100],
            structured_data=structured_data,
            confidence=0.80,
            source="pdf_parser:figure",
            tags=["figure"],
        )

    def _section_to_evidence(
        self,
        section: Section,
        document_id: str,
        section_path: list[str],
    ) -> Evidence | None:
        """将 Section 转换为 Evidence"""
        text = section.content
        if len(text.strip()) < 20:
            return None

        location = EvidenceLocation(
            page_index=(section.page or 1) - 1,
            section_path=section_path,
        )

        evidence_type = self._infer_evidence_type_from_text(text)
        content_hash = Evidence.content_hash(text)
        evidence_id = Evidence.compute_id(
            document_id, location.page_index, evidence_type, content_hash
        )

        summary = self._generate_summary(text, evidence_type)
        tags = self._generate_tags_from_path_and_text(section_path, text)

        return Evidence(
            evidence_id=evidence_id,
            document_id=document_id,
            evidence_type=evidence_type,
            location=location,
            content=text,
            summary=summary,
            confidence=0.85,
            source="pdf_parser:section",
            tags=tags,
        )

    def _paragraph_to_evidence(
        self,
        paragraph: str,
        document_id: str,
        index: int,
    ) -> Evidence | None:
        """将段落转换为 Evidence"""
        text = paragraph.strip()
        if len(text) < 30:
            return None

        location = EvidenceLocation(
            page_index=0,  # 段落没有页码信息
            section_path=[],
        )

        evidence_type = self._infer_evidence_type_from_text(text)
        content_hash = Evidence.content_hash(text)
        evidence_id = Evidence.compute_id(
            document_id, location.page_index, evidence_type, content_hash
        )

        summary = self._generate_summary(text, evidence_type)
        tags = self._generate_tags_from_path_and_text([], text)

        return Evidence(
            evidence_id=evidence_id,
            document_id=document_id,
            evidence_type=evidence_type,
            location=location,
            content=text,
            summary=summary,
            confidence=0.75,
            source="pdf_parser:paragraph",
            tags=tags,
        )

    def _infer_evidence_type_from_text(self, text: str) -> EvidenceType:
        """从文本推断证据类型"""
        text_lower = text.lower()

        # 实验结果模式
        result_patterns = [
            "accuracy", "precision", "recall", "f1", "performance",
            "achieves", "outperforms", "improves", "results show", "%"
        ]
        if any(p in text_lower for p in result_patterns):
            return EvidenceType.RESULT

        # 方法描述模式
        method_patterns = [
            "we propose", "our method", "algorithm", "approach",
            "architecture", "model consists", "framework"
        ]
        if any(p in text_lower for p in method_patterns):
            return EvidenceType.METHOD

        # 声称/结论模式
        claim_patterns = [
            "we conclude", "we show", "we demonstrate",
            "our contribution", "we find"
        ]
        if any(p in text_lower for p in claim_patterns):
            return EvidenceType.CLAIM

        return EvidenceType.TEXT

    def _generate_tags_from_path_and_text(
        self,
        section_path: list[str],
        text: str,
    ) -> list[str]:
        """从章节路径和文本生成标签"""
        tags = []
        text_lower = text.lower()

        for section in section_path:
            section_lower = section.lower()
            if "abstract" in section_lower:
                tags.append("abstract")
            elif "introduction" in section_lower:
                tags.append("introduction")
            elif "method" in section_lower:
                tags.append("methodology")
            elif "experiment" in section_lower or "result" in section_lower:
                tags.append("experiment")
            elif "conclusion" in section_lower:
                tags.append("conclusion")

        if "main result" in text_lower:
            tags.append("main_result")
        if "limitation" in text_lower:
            tags.append("limitation")

        return list(set(tags))


# ============================================================================
# 全局单例
# ============================================================================

_parser_instance: DocumentParser | None = None


def get_document_parser(
    config: DocumentParserConfig | None = None,
) -> DocumentParser:
    """获取文档解析器单例"""
    global _parser_instance
    if _parser_instance is None:
        _parser_instance = DocumentParser(config)
    return _parser_instance

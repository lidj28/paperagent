"""PDF 结构化解析服务

默认使用原生 PDF 文字、线条和图注定位选区，无需模型或显卡。
保留 pymupdf 旧版解析器。Pix2Text 和 MinerU 仅在显式指定时加载。

输出结构化元素列表 + Markdown 文本，供前端结构化视图和 RAG 使用。
"""

import gc
import hashlib
import logging
import re
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# ─── Method 归一化 ─────────────────────────────────────────────────
CANONICAL_METHODS = {"native", "pymupdf", "pix2text", "mineru"}
METHOD_ALIASES = {
    "pymupdf4llm": "pymupdf",
    "auto": "auto",  # auto 需要运行时解析，不是 canonical
}


def normalize_method(method: str) -> str:
    """将方法名归一化为 canonical 值。

    - "pymupdf4llm" -> "pymupdf"
    - "auto" 保持 "auto"（由调用方解析为具体方法）
    - 已经是 canonical 的直接返回
    """
    if method in CANONICAL_METHODS:
        return method
    return METHOD_ALIASES.get(method, method)

# ─── 数学符号集 (用于公式检测启发式) ───────────────────────────────
MATH_UNICODE = set(
    "∫∬∮∑∏∂∇√∞±∓≤≥≠≈≡∝∈∉⊂⊃⊆⊇∪∩∧∨⊕⊗"
    "αβγδεζηθικλμνξπρσςτυφχψω"
    "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΠΡΣΣΤΥΦΧΨΩ"
    "ℂℕℚℝℤℏℓ⟨⟩⟪⟫"
)
MATH_PATTERN = re.compile(
    r"[\u2200-\u22FF\u2A00-\u2AFF\u27C0-\u27EF\u2190-\u21FF]"
)
LATEX_INLINE = re.compile(r"\$[^$]+\$")
SUPERSCRIPT_FONT = re.compile(r"(CMSY|CMEX|CMMI|Math|Symbol|MT Extra)", re.IGNORECASE)


# ─── 数据模型 ─────────────────────────────────────────────────────
class StructuredElement(BaseModel):
    """单个结构化元素"""
    id: str = Field(..., description="稳定 hash ID")
    type: str = Field(..., description="text|heading|table|figure|formula|algorithm|code|caption")
    page: int = Field(..., description="页码 (1-indexed)")
    bbox: dict = Field(..., description="{x, y, w, h} 归一化 0-1")
    content: str = Field("", description="文本/markdown 内容")
    html: Optional[str] = Field(None, description="表格 HTML")
    latex: Optional[str] = Field(None, description="公式 LaTeX")
    confidence: float = Field(1.0, description="置信度 0-1")
    metadata: dict = Field(default_factory=dict, description="附加元数据")


class StructureResult(BaseModel):
    """完整结构化解析结果"""
    elements: list[StructuredElement] = Field(default_factory=list)
    markdown_text: str = Field("", description="完整 Markdown 文本")
    page_count: int = Field(0)
    parse_method: str = Field("pymupdf", description="native | pymupdf | pix2text | mineru")


# ─── 服务 ─────────────────────────────────────────────────────────
class PDFStructureService:
    """PDF 结构化解析服务（四层）"""

    def __init__(self):
        self._mineru_available: Optional[bool] = None
        self._pix2text_available: Optional[bool] = None
        self._p2t_instance = None  # Pix2Text 模型实例（按需加载）
        self._current_gpu_method: Optional[str] = None  # 当前占用 GPU 的方法
        # FIX: MinerU 全量推理缓存，避免 SSE 批次循环中重复推理
        # key: (pdf_path, session_id), value: StructureResult
        self._mineru_cache: dict[tuple[str, str], 'StructureResult'] = {}

    # ── GPU 资源管理 ────────────────────────────────────────────
    def _unload_models(self):
        """释放 GPU 模型，回收显存"""
        unloaded = []
        if self._p2t_instance is not None:
            del self._p2t_instance
            self._p2t_instance = None
            unloaded.append("pix2text")

        # FIX: 同时清除 MinerU 推理缓存，释放内存中的全量结果
        if self._mineru_cache:
            self._mineru_cache.clear()
            unloaded.append("mineru_cache")

        if unloaded:
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
                    logger.info(f"[PDFStructure] GPU 模型已卸载: {unloaded}, CUDA cache 已清理")
            except ImportError:
                logger.info(f"[PDFStructure] GPU 模型已卸载: {unloaded}")

        self._current_gpu_method = None

    def _ensure_gpu_for(self, method: str):
        """确保 GPU 可用于指定方法，必要时卸载其他模型"""
        if self._current_gpu_method and self._current_gpu_method != method:
            logger.info(f"[PDFStructure] 切换 GPU 模型: {self._current_gpu_method} -> {method}")
            self._unload_models()
        self._current_gpu_method = method

    # ── Method 解析 ─────────────────────────────────────────────
    def resolve_auto_method(self) -> str:
        """Auto never selects a model, even if the optional packages are installed."""
        return "native"

    def resolve_method(self, method: str) -> str:
        """将用户请求的 method 解析为实际 canonical 方法名"""
        method = normalize_method(method)
        if method == "auto":
            return self.resolve_auto_method()
        return method

    # ── public API ──────────────────────────────────────────────
    def extract_structure(
        self,
        pdf_path: Path,
        session_id: str,
        method: str = "auto",
    ) -> StructureResult:
        """解析 PDF 结构。

        Args:
            pdf_path: PDF 文件路径
            session_id: 会话 ID（用于生成元素 ID）
            method: "auto" | "native" | "pymupdf" | "pix2text" | "mineru"
        """
        resolved = self.resolve_method(method)

        try:
            if resolved == "native":
                return self._extract_native(pdf_path, session_id)
            if resolved == "mineru":
                self._ensure_gpu_for("mineru")
                return self._extract_with_mineru(pdf_path, session_id)
            elif resolved == "pix2text":
                self._ensure_gpu_for("pix2text")
                return self._extract_with_pix2text(pdf_path, session_id)
            else:
                return self._extract_with_pymupdf(pdf_path, session_id)
        except Exception as e:
            # OOM/CUDA 异常降级
            if resolved in ("pix2text", "mineru") and self._is_oom_error(e):
                logger.warning(f"[PDFStructure] {resolved} OOM，降级到 pymupdf: {e}")
                self._unload_models()
                try:
                    return self._extract_with_pymupdf(pdf_path, session_id)
                except Exception as fallback_err:
                    logger.warning(f"[PDFStructure] pymupdf 也失败，降级到 pdfplumber: {fallback_err}")
                    return self._extract_with_pdfplumber(pdf_path, session_id)
            raise
        finally:
            # GPU 方法解析完成后释放显存
            if resolved in ("pix2text", "mineru"):
                self._unload_models()

    def extract_pages(
        self,
        pdf_path: Path,
        session_id: str,
        pages: list[int],
        method: str = "auto",
    ) -> StructureResult:
        """解析指定页面（用于渐进式解析）

        Args:
            pdf_path: PDF 文件路径
            session_id: 会话 ID
            pages: 要解析的页码列表 (1-indexed)
            method: 解析方法

        Returns:
            仅包含指定页面元素的 StructureResult
        """
        resolved = self.resolve_method(method)

        try:
            if resolved == "native":
                return self._extract_native(pdf_path, session_id, pages)
            if resolved == "mineru":
                # MinerU 特殊处理：单次全量推理，按页过滤返回
                self._ensure_gpu_for("mineru")
                return self._extract_mineru_pages(pdf_path, session_id, pages)
            elif resolved == "pix2text":
                self._ensure_gpu_for("pix2text")
                return self._extract_pix2text_pages(pdf_path, session_id, pages)
            else:
                return self._extract_pymupdf_pages(pdf_path, session_id, pages)
        except Exception as e:
            if resolved in ("pix2text", "mineru") and self._is_oom_error(e):
                logger.warning(f"[PDFStructure] {resolved} OOM (pages={pages})，降级到 pymupdf")
                self._unload_models()
                return self._extract_pymupdf_pages(pdf_path, session_id, pages)
            raise
        finally:
            if resolved in ("pix2text", "mineru"):
                self._unload_models()

    def ensure_p2t_model(self):
        """预加载 Pix2Text 模型（供流式逐页解析使用，调用方负责卸载）"""
        import os
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

        self._ensure_gpu_for("pix2text")

        if self._p2t_instance is None:
            device = self._detect_p2t_device()
            logger.info(f"[PDFStructure] 流式模式: 预加载 Pix2Text 模型，设备: {device}")
            self._p2t_instance = self._create_p2t_instance(device)

    def extract_p2t_single_page(
        self,
        pdf_path: Path,
        session_id: str,
        page_num: int,
    ) -> StructureResult:
        """解析单页（Pix2Text），不卸载模型。调用方需先调用 ensure_p2t_model()。

        用于流式逐页解析场景，避免每页都重新加载模型。
        """
        return self._extract_pix2text_pages(pdf_path, session_id, [page_num])

    @staticmethod
    def schedule_pages_radiating(
        current_page: int,
        total_pages: int,
    ) -> list[int]:
        """生成从当前页向外辐射的单页调度序列

        例如 current_page=5, total_pages=10:
        → [5, 6, 4, 7, 3, 8, 2, 9, 1, 10]

        用于 Pix2Text 等逐页流式解析场景。
        """
        if total_pages == 0:
            return []

        current_page = max(1, min(current_page, total_pages))
        result = [current_page]
        left = current_page - 1
        right = current_page + 1

        while left >= 1 or right <= total_pages:
            if right <= total_pages:
                result.append(right)
                right += 1
            if left >= 1:
                result.append(left)
                left -= 1

        return result

    @staticmethod
    def schedule_pages(
        current_page: int,
        window: int,
        total_pages: int,
        batch_size: int = 5,
    ) -> list[list[int]]:
        """生成页面调度顺序（当前页优先 + 向后优先）

        Args:
            current_page: 当前浏览页码 (1-indexed)
            window: 当前页前后各取多少页
            total_pages: 总页数
            batch_size: 后续批次大小

        Returns:
            批次列表，每批次包含要解析的页码
            例如 current=5, window=2, total=20:
            [[3,4,5,6,7], [8,9,10,11,12], [13,14,15,16,17], [18,19,20], [1,2]]
        """
        if total_pages == 0:
            return []

        batches = []

        # 第一批：当前页 ± window
        first_start = max(1, current_page - window)
        first_end = min(total_pages, current_page + window)
        first_batch = list(range(first_start, first_end + 1))
        batches.append(first_batch)

        # 后续批次：向后优先
        next_start = first_end + 1
        while next_start <= total_pages:
            batch_end = min(next_start + batch_size - 1, total_pages)
            batches.append(list(range(next_start, batch_end + 1)))
            next_start = batch_end + 1

        # 最后：补齐前面的页
        if first_start > 1:
            batches.append(list(range(1, first_start)))

        return batches

    @staticmethod
    def _is_oom_error(exc: Exception) -> bool:
        """判断是否为 OOM/CUDA 相关异常"""
        msg = str(exc).lower()
        oom_keywords = [
            "out of memory", "cuda", "oom", "onnxruntime",
            "memory allocation", "cudnn", "cublas",
        ]
        return any(kw in msg for kw in oom_keywords)

    def is_mineru_available(self) -> bool:
        """检查 MinerU 是否已安装（v2.x: mineru 包）

        用 find_spec 而非真实 import：真实 import 会拉起 torch 等重依赖
        （首次可达数十秒），在 async 路由里同步执行会阻塞整个事件循环。
        真实 import 推迟到解析时（已在线程池中执行）。
        """
        if self._mineru_available is None:
            import importlib.util
            self._mineru_available = importlib.util.find_spec("mineru") is not None
        return self._mineru_available

    def is_pix2text_available(self) -> bool:
        """检查 Pix2Text 是否已安装（find_spec，理由同 is_mineru_available）"""
        if self._pix2text_available is None:
            import importlib.util
            self._pix2text_available = importlib.util.find_spec("pix2text") is not None
        return self._pix2text_available

    # ── Pix2Text 实例管理 ───────────────────────────────────────
    @staticmethod
    def _detect_p2t_device() -> str:
        """An installed ONNX provider alone does not imply a usable CUDA device."""
        try:
            import onnxruntime as ort

            if "CUDAExecutionProvider" in ort.get_available_providers():
                import torch

                if torch.cuda.is_available():
                    return "cuda"
        except (ImportError, OSError, RuntimeError) as exc:
            logger.info("[PDFStructure] 无法启用 CUDA，使用 CPU: %s", exc)
        return "cpu"

    def _create_p2t_instance(self, device: str):
        """创建 Pix2Text 实例。

        先清理不完整的模型缓存目录（只有元数据没有权重，多为下载中断残留），
        让 pix2text 自动重新下载；表格识别模型仍初始化失败时降级为无表格模式，
        保证标准模式可用（表格区域会按图片处理）。
        """
        self._cleanup_incomplete_p2t_cache()
        from pix2text import Pix2Text
        try:
            return Pix2Text.from_config(
                enable_formula=True, enable_table=True, device=device
            )
        except Exception as e:
            logger.warning(
                f"[PDFStructure] Pix2Text 完整初始化失败（{e}），"
                f"降级为无表格识别模式重试"
            )
            return Pix2Text.from_config(
                enable_formula=True, enable_table=False, device=device
            )

    @staticmethod
    def _cleanup_incomplete_p2t_cache():
        """清理只有元数据没有实际权重文件的 pix2text 模型目录（下载中断残留会导致初始化失败）"""
        import os
        try:
            import glob as glob_mod
            import shutil
            p2t_cache = os.path.join(os.environ.get("APPDATA", ""), "pix2text", "1.1")
            if not os.path.isdir(p2t_cache):
                return
            model_exts = ("*.onnx", "*.bin", "*.safetensors", "*.pt", "*.pth", "*.ckpt")
            for model_dir_name in os.listdir(p2t_cache):
                model_dir = os.path.join(p2t_cache, model_dir_name)
                if not os.path.isdir(model_dir):
                    continue
                has_model = any(
                    glob_mod.glob(os.path.join(model_dir, "**/" + ext), recursive=True)
                    for ext in model_exts
                )
                if not has_model:
                    logger.warning(f"[PDFStructure] 删除不完整的模型目录: {model_dir}")
                    shutil.rmtree(model_dir, ignore_errors=True)
        except Exception as e:
            logger.debug(f"[PDFStructure] 模型目录清理检查失败: {e}")

    # ── 页级解析方法（用于渐进式解析）────────────────────────────
    def _extract_native(
        self, pdf_path: Path, session_id: str, pages: list[int] | None = None,
    ) -> StructureResult:
        """Detect requested pages only. Never load OCR or a Markdown conversion model."""
        import fitz

        from src.services.pdf_regions import viewer_regions

        elements = []
        text = []
        with fitz.open(pdf_path) as doc:
            count = doc.page_count
            requested = range(1, count + 1) if pages is None else sorted(set(pages))
            for number in requested:
                if not 1 <= number <= count:
                    continue
                page = doc[number - 1]
                for kind, bbox, content, metadata in viewer_regions(page):
                    elements.append(StructuredElement(
                        id=self._make_id(session_id, number, kind, bbox, content),
                        page=number, type=kind, bbox=bbox, content=content, metadata=metadata,
                    ))
                if pages is None:
                    text.append(page.get_text().strip())

        return StructureResult(
            elements=elements, page_count=count, parse_method="native",
            markdown_text="\n\n".join(text),
        )

    def _extract_pymupdf_pages(
        self,
        pdf_path: Path,
        session_id: str,
        pages: list[int],
        skip_formula: bool = False,
    ) -> StructureResult:
        """PyMuPDF 页级解析

        Args:
            skip_formula: 跳过启发式公式检测（hybrid 模式下由 MFD/MFR 负责）
        """
        import fitz

        elements: list[StructuredElement] = []
        doc = fitz.open(str(pdf_path))
        page_count = len(doc)
        target_pages = set(pages)

        for page_idx in range(page_count):
            page_num = page_idx + 1
            if page_num not in target_pages:
                continue

            page = doc[page_idx]
            pw = page.rect.width
            ph = page.rect.height

            # 提取文本块
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

            for block in blocks:
                if block["type"] == 0:  # 文本块
                    text, font_info = self._extract_block_text(block)
                    if not text.strip():
                        continue

                    x0, y0, x1, y1 = block["bbox"]
                    bbox = self._normalize_bbox(x0, y0, x1, y1, pw, ph)
                    if not bbox:
                        continue

                    elem_type = self._classify_text_block(text, font_info, block, skip_formula=skip_formula)
                    elem_id = self._make_id(session_id, page_num, elem_type, bbox, text)

                    elements.append(StructuredElement(
                        id=elem_id,
                        type=elem_type,
                        page=page_num,
                        bbox=bbox,
                        content=text,
                        latex=text if elem_type == "formula" else None,
                        confidence=0.85 if elem_type == "formula" else 0.9,
                        metadata={"font_size": font_info.get("max_size", 12)},
                    ))

                elif block["type"] == 1:  # 图片块
                    x0, y0, x1, y1 = block["bbox"]
                    bbox = self._normalize_bbox(x0, y0, x1, y1, pw, ph)
                    if not bbox or bbox["w"] < 0.03 or bbox["h"] < 0.03:
                        continue

                    elem_id = self._make_id(session_id, page_num, "figure", bbox, "")
                    elements.append(StructuredElement(
                        id=elem_id,
                        type="figure",
                        page=page_num,
                        bbox=bbox,
                        content="[Figure]",
                        confidence=0.85,
                    ))

            # 检测表格
            try:
                tables = page.find_tables()
                for tbl_idx, table in enumerate(tables.tables if hasattr(tables, 'tables') else tables):
                    tbl_bbox = table.bbox
                    bbox = self._normalize_bbox(
                        tbl_bbox[0], tbl_bbox[1], tbl_bbox[2], tbl_bbox[3], pw, ph
                    )
                    if not bbox:
                        continue

                    try:
                        df = table.to_pandas()
                        table_md = df.to_markdown(index=False)
                        table_html = df.to_html(index=False)
                    except Exception:
                        table_md = f"[Table {tbl_idx + 1}]"
                        table_html = None

                    elem_id = self._make_id(session_id, page_num, "table", bbox, table_md)
                    elements.append(StructuredElement(
                        id=elem_id,
                        type="table",
                        page=page_num,
                        bbox=bbox,
                        content=table_md,
                        html=table_html,
                        confidence=0.9,
                        metadata={"table_index": tbl_idx},
                    ))
            except Exception as e:
                logger.debug(f"表格检测失败 (page {page_num}): {e}")

        doc.close()
        elements = self._remove_overlapping_text(elements)
        elements = self._associate_captions(elements)

        logger.info(f"[PDFStructure] PyMuPDF 页级解析: pages={pages}, elements={len(elements)}")

        return StructureResult(
            elements=elements,
            markdown_text="",  # 页级解析不生成 markdown
            page_count=page_count,
            parse_method="pymupdf",
        )

    def _extract_pix2text_pages(
        self,
        pdf_path: Path,
        session_id: str,
        pages: list[int],
    ) -> StructureResult:
        """Pix2Text 页级解析"""
        import os

        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

        try:
            from pix2text import Pix2Text  # noqa: F401
        except ImportError:
            raise ImportError("Pix2Text 未安装")

        if self._p2t_instance is None:
            device = self._detect_p2t_device()
            logger.info(f"[PDFStructure] 加载 Pix2Text 模型，设备: {device}")
            self._p2t_instance = self._create_p2t_instance(device)

        import fitz
        doc = fitz.open(str(pdf_path))
        page_count = len(doc)
        elements: list[StructuredElement] = []
        target_pages = set(pages)

        DPI = 300
        for page_idx in range(page_count):
            page_num = page_idx + 1
            if page_num not in target_pages:
                continue

            page = doc[page_idx]
            pw_pt, ph_pt = page.rect.width, page.rect.height
            rpw = pw_pt * DPI / 72.0
            rph = ph_pt * DPI / 72.0

            mat = fitz.Matrix(DPI / 72.0, DPI / 72.0)
            pix = page.get_pixmap(matrix=mat)
            img_bytes = pix.tobytes("png")

            from PIL import Image
            import io
            img = Image.open(io.BytesIO(img_bytes))

            try:
                result = self._p2t_instance.recognize_page(img)
            except Exception as e:
                logger.warning(f"[PDFStructure] pix2text 页 {page_num} 失败: {e}")
                continue

            for elem in (result.elements if hasattr(result, 'elements') else []):
                elem_type = self._map_p2t_type(elem.type)
                box = elem.box
                if not box or len(box) < 4:
                    continue

                bbox = self._normalize_bbox(
                    float(box[0]), float(box[1]),
                    float(box[2]), float(box[3]),
                    rpw, rph,
                )
                if not bbox:
                    continue

                content = elem.text or ""

                # FIX: 对于 text/heading 类型，优先使用 PDF 原生文字层，避免 OCR 误识别
                if elem_type in ("text", "heading"):
                    try:
                        # 将归一化 bbox 转回 PDF 点坐标
                        clip_rect = fitz.Rect(
                            bbox["x"] * pw_pt,
                            bbox["y"] * ph_pt,
                            (bbox["x"] + bbox["w"]) * pw_pt,
                            (bbox["y"] + bbox["h"]) * ph_pt,
                        )
                        native_text = page.get_text("text", clip=clip_rect).strip()
                        # 只有当原生文本长度合理时才使用（避免空白或残缺）
                        # 使用更宽松的判断：原生文本非空且长度至少为 OCR 结果的 30%
                        ocr_len = len(content.strip()) if content else 0
                        if native_text and len(native_text) >= max(3, ocr_len * 0.3):
                            content = native_text
                    except Exception as _e:
                        logger.debug(f"[PDFStructure] 原生文字层提取失败: {_e}")

                elem_id = self._make_id(session_id, page_num, elem_type, bbox, content)
                elements.append(StructuredElement(
                    id=elem_id,
                    type=elem_type,
                    page=page_num,
                    bbox=bbox,
                    content=content,
                    latex=content if elem_type == "formula" else None,
                    confidence=getattr(elem, "score", 0.9),
                    metadata={"source": "pix2text"},
                ))

        doc.close()

        # 关联 caption 到 figure/table
        elements = self._associate_captions(elements)

        logger.info(f"[PDFStructure] pix2text 页级解析: pages={pages}, elements={len(elements)}")

        return StructureResult(
            elements=elements,
            markdown_text="",
            page_count=page_count,
            parse_method="pix2text",
        )

    def _extract_mineru_pages(
        self,
        pdf_path: Path,
        session_id: str,
        pages: list[int],
    ) -> StructureResult:
        """MinerU 页级解析（单次全量推理 + 按页过滤）

        FIX: 使用会话级缓存，避免 SSE 批次循环中每批都触发全量推理。
        第一次调用做全量推理并缓存，后续批次从缓存取。
        """
        cache_key = (str(pdf_path), session_id)

        # 从缓存取全量结果，不存在则执行全量推理
        if cache_key not in self._mineru_cache:
            full_result = self._extract_with_mineru(pdf_path, session_id)
            self._mineru_cache[cache_key] = full_result
        else:
            full_result = self._mineru_cache[cache_key]
            logger.info(f"[PDFStructure] mineru 使用缓存结果: {len(full_result.elements)} elements")

        # 按页过滤
        target_pages = set(pages)
        filtered_elements = [e for e in full_result.elements if e.page in target_pages]

        logger.info(f"[PDFStructure] mineru 页级过滤: pages={pages}, elements={len(filtered_elements)}/{len(full_result.elements)}")

        return StructureResult(
            elements=filtered_elements,
            markdown_text="",  # 页级不返回 markdown
            page_count=full_result.page_count,
            parse_method="mineru",
        )

    def clear_mineru_cache(self, pdf_path: str = None, session_id: str = None):
        """清除 MinerU 推理缓存（解析完成后调用释放内存）"""
        if pdf_path and session_id:
            self._mineru_cache.pop((pdf_path, session_id), None)
        else:
            self._mineru_cache.clear()

    # ── 轻量模式: PyMuPDF4LLM ──────────────────────────────────
    def _extract_with_pymupdf(
        self,
        pdf_path: Path,
        session_id: str,
        skip_formula: bool = False,
    ) -> StructureResult:
        """使用 PyMuPDF + pymupdf4llm 提取结构

        Args:
            skip_formula: 跳过启发式公式检测（hybrid 模式下由 MFD/MFR 负责）
        """
        import fitz

        # Step 1: 生成 Markdown 文本
        markdown_text = self._get_markdown_text(pdf_path)

        # Step 2: 提取元素级 bbox
        elements: list[StructuredElement] = []
        doc = fitz.open(str(pdf_path))
        page_count = len(doc)

        for page_idx in range(page_count):
            page = doc[page_idx]
            pw = page.rect.width
            ph = page.rect.height
            page_num = page_idx + 1

            # 提取文本块
            blocks = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)["blocks"]

            for block in blocks:
                if block["type"] == 0:  # 文本块
                    text, font_info = self._extract_block_text(block)
                    if not text.strip():
                        continue

                    x0, y0, x1, y1 = block["bbox"]
                    bbox = self._normalize_bbox(x0, y0, x1, y1, pw, ph)
                    if not bbox:
                        continue

                    elem_type = self._classify_text_block(text, font_info, block, skip_formula=skip_formula)
                    elem_id = self._make_id(session_id, page_num, elem_type, bbox, text)

                    elements.append(StructuredElement(
                        id=elem_id,
                        type=elem_type,
                        page=page_num,
                        bbox=bbox,
                        content=text,
                        latex=text if elem_type == "formula" else None,
                        confidence=0.85 if elem_type == "formula" else 0.9,
                        metadata={"font_size": font_info.get("max_size", 12)},
                    ))

                elif block["type"] == 1:  # 图片块
                    x0, y0, x1, y1 = block["bbox"]
                    bbox = self._normalize_bbox(x0, y0, x1, y1, pw, ph)
                    if not bbox or bbox["w"] < 0.03 or bbox["h"] < 0.03:
                        continue

                    elem_id = self._make_id(session_id, page_num, "figure", bbox, "")
                    elements.append(StructuredElement(
                        id=elem_id,
                        type="figure",
                        page=page_num,
                        bbox=bbox,
                        content="[Figure]",
                        confidence=0.85,
                    ))

            # 检测表格
            try:
                tables = page.find_tables()
                for tbl_idx, table in enumerate(tables.tables if hasattr(tables, 'tables') else tables):
                    tbl_bbox = table.bbox  # (x0, y0, x1, y1)
                    bbox = self._normalize_bbox(
                        tbl_bbox[0], tbl_bbox[1], tbl_bbox[2], tbl_bbox[3], pw, ph
                    )
                    if not bbox:
                        continue

                    # 提取表格内容为 markdown
                    try:
                        df = table.to_pandas()
                        table_md = df.to_markdown(index=False)
                        table_html = df.to_html(index=False)
                    except Exception:
                        table_md = f"[Table {tbl_idx + 1}]"
                        table_html = None

                    elem_id = self._make_id(session_id, page_num, "table", bbox, table_md)
                    elements.append(StructuredElement(
                        id=elem_id,
                        type="table",
                        page=page_num,
                        bbox=bbox,
                        content=table_md,
                        html=table_html,
                        confidence=0.9,
                        metadata={"table_index": tbl_idx},
                    ))
            except Exception as e:
                logger.debug(f"表格检测失败 (page {page_num}): {e}")

        doc.close()

        # 去重: 移除与表格区域重叠的文本块
        elements = self._remove_overlapping_text(elements)
        # 关联 caption 到 figure/table
        elements = self._associate_captions(elements)

        logger.info(
            f"[PDFStructure] PyMuPDF 解析完成: {page_count} 页, "
            f"{len(elements)} 元素 "
            f"(text={sum(1 for e in elements if e.type in ('text','heading'))}, "
            f"table={sum(1 for e in elements if e.type == 'table')}, "
            f"figure={sum(1 for e in elements if e.type == 'figure')}, "
            f"formula={sum(1 for e in elements if e.type == 'formula')})"
        )

        return StructureResult(
            elements=elements,
            markdown_text=markdown_text,
            page_count=page_count,
            parse_method="pymupdf",
        )
    # ── 标准模式: Pix2Text ────────────────────────────────────────
    def _extract_with_pix2text(
        self,
        pdf_path: Path,
        session_id: str,
    ) -> StructureResult:
        """使用 Pix2Text 进行精确结构化检测（小模型，~200-400MB）"""
        import os
        import tempfile

        # 设置 HuggingFace 镜像（解决国内下载 ONNX 模型失败）
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"
            logger.info("[PDFStructure] 已设置 HF_ENDPOINT=https://hf-mirror.com")

        try:
            from pix2text import Pix2Text
            from pix2text.layout_parser import ElementType
        except ImportError:
            raise ImportError(
                "Pix2Text 未安装。请运行: pip install pix2text"
            )

        logger.info(f"[PDFStructure] Pix2Text 开始分析: {pdf_path.name}")

        # 使用模型实例（按需加载，解析后由 extract_structure 的 finally 卸载）
        if self._p2t_instance is None:
            device = self._detect_p2t_device()
            logger.info(f"[PDFStructure] Pix2Text 初始化模型，设备: {device}")
            self._p2t_instance = self._create_p2t_instance(device)

        p2t = self._p2t_instance

        # 解析 PDF
        doc = p2t.recognize_pdf(
            str(pdf_path),
            table_as_image=False,
            text_contain_formula=True,
        )

        # 获取每页实际尺寸（用于 bbox 归一化）
        import fitz
        fitz_doc = fitz.open(str(pdf_path))
        page_sizes = {}
        for i in range(len(fitz_doc)):
            page = fitz_doc[i]
            page_sizes[i] = (page.rect.width, page.rect.height)
        fitz_doc.close()

        # 计算 Pix2Text 渲染的页面像素尺寸（300 DPI）
        DPI = 300
        render_sizes = {}
        for i, (pw_pt, ph_pt) in page_sizes.items():
            render_sizes[i] = (pw_pt * DPI / 72.0, ph_pt * DPI / 72.0)

        elements: list[StructuredElement] = []

        for page in doc.pages:
            page_idx = page.number
            page_num = page_idx + 1

            # 渲染后的像素尺寸
            rpw, rph = render_sizes.get(page_idx, (2550, 3300))

            for elem in page.elements:
                # 映射类型
                elem_type = self._map_p2t_type(elem.type)
                if elem_type == "discarded":
                    continue

                # Pix2Text bbox 是像素坐标 [xmin, ymin, xmax, ymax]
                box = elem.box
                if not box or len(box) < 4:
                    continue

                bbox = self._normalize_bbox(
                    float(box[0]), float(box[1]),
                    float(box[2]), float(box[3]),
                    rpw, rph,
                )
                if not bbox:
                    continue

                content = elem.text or ""
                latex = None
                html = None

                # 文本区域：优先使用 PDF 原生文字层，避免 OCR 误识别
                if elem_type in ("text", "heading"):
                    try:
                        import fitz as _fitz
                        _fdoc = _fitz.open(str(pdf_path))
                        _fpage = _fdoc[page_idx]
                        # 将归一化 bbox 转回 PDF 点坐标
                        pw_pt, ph_pt = page_sizes.get(page_idx, (612, 792))
                        clip_rect = _fitz.Rect(
                            bbox["x"] * pw_pt,
                            bbox["y"] * ph_pt,
                            (bbox["x"] + bbox["w"]) * pw_pt,
                            (bbox["y"] + bbox["h"]) * ph_pt,
                        )
                        native_text = _fpage.get_text("text", clip=clip_rect).strip()
                        _fdoc.close()
                        # 优先使用原生文本，只要长度合理（>5字符）
                        if native_text and len(native_text) > 5:
                            content = native_text
                    except Exception as _e:
                        logger.debug(f"[PDFStructure] 原生文字层提取失败: {_e}")

                # 公式：P2T 直接输出 LaTeX
                if elem_type == "formula":
                    latex = content

                # 表格：提取 HTML
                if elem_type == "table" and elem.meta:
                    if isinstance(elem.meta, dict):
                        raw_html = elem.meta.get("html", None)
                        if isinstance(raw_html, list):
                            html = "\n".join(raw_html)
                        elif isinstance(raw_html, str):
                            html = raw_html

                confidence = getattr(elem, "score", 0.9)

                elem_id = self._make_id(session_id, page_num, elem_type, bbox, content)

                elements.append(StructuredElement(
                    id=elem_id,
                    type=elem_type,
                    page=page_num,
                    bbox=bbox,
                    content=content,
                    html=html,
                    latex=latex,
                    confidence=confidence,
                    metadata={"p2t_type": elem.type.name if hasattr(elem.type, 'name') else str(elem.type)},
                ))

        # 关联 caption 到 figure/table
        elements = self._associate_captions(elements)

        # 生成 Markdown
        with tempfile.TemporaryDirectory() as tmp_dir:
            markdown_text = doc.to_markdown(tmp_dir) or ""

        page_count = len(doc.pages)

        logger.info(
            f"[PDFStructure] Pix2Text 解析完成: {page_count} 页, {len(elements)} 元素 "
            f"(text={sum(1 for e in elements if e.type in ('text', 'heading'))}, "
            f"table={sum(1 for e in elements if e.type == 'table')}, "
            f"figure={sum(1 for e in elements if e.type == 'figure')}, "
            f"formula={sum(1 for e in elements if e.type == 'formula')})"
        )

        return StructureResult(
            elements=elements,
            markdown_text=markdown_text,
            page_count=page_count,
            parse_method="pix2text",
        )

    @staticmethod
    def _map_p2t_type(p2t_type) -> str:
        """映射 Pix2Text ElementType 到本系统类型"""
        try:
            from pix2text.layout_parser import ElementType
            mapping = {
                ElementType.TEXT: "text",
                ElementType.TITLE: "heading",
                ElementType.FIGURE: "figure",
                ElementType.TABLE: "table",
                ElementType.FORMULA: "formula",
                ElementType.IGNORED: "discarded",
                ElementType.ABANDONED: "discarded",
                ElementType.UNKNOWN: "text",
            }
            return mapping.get(p2t_type, "text")
        except (ImportError, AttributeError):
            return "text"

    # ── 降级模式: pdfplumber ────────────────────────────────────
    def _extract_with_pdfplumber(
        self,
        pdf_path: Path,
        session_id: str,
    ) -> StructureResult:
        """pdfplumber 降级：当 PyMuPDF 不可用时使用"""
        try:
            import pdfplumber
        except ImportError:
            logger.error("pdfplumber 也不可用，返回空结果")
            return StructureResult(elements=[], markdown_text="", page_count=0, parse_method="none")

        elements: list[StructuredElement] = []
        full_text = ""
        page_count = 0

        with pdfplumber.open(str(pdf_path)) as pdf:
            page_count = len(pdf.pages)
            for page_idx, page in enumerate(pdf.pages):
                pw, ph = float(page.width), float(page.height)
                page_num = page_idx + 1

                # 提取文本
                page_text = page.extract_text() or ""
                if page_text.strip():
                    full_text += page_text + "\n\n"

                # 提取图片
                for img_idx, img in enumerate(page.images):
                    x0 = float(img["x0"]) / pw
                    y0 = float(img["top"]) / ph
                    x1 = float(img["x1"]) / pw
                    y1 = float(img["bottom"]) / ph
                    bbox = {"x": round(x0, 5), "y": round(y0, 5),
                            "w": round(x1 - x0, 5), "h": round(y1 - y0, 5)}
                    if bbox["w"] < 0.03 or bbox["h"] < 0.03:
                        continue
                    elem_id = self._make_id(session_id, page_num, "figure", bbox, "")
                    elements.append(StructuredElement(
                        id=elem_id, type="figure", page=page_num,
                        bbox=bbox, content="[Figure]", confidence=0.8,
                    ))

                # 提取表格
                try:
                    tables = page.find_tables()
                    for tbl_idx, table in enumerate(tables):
                        tbl_bbox = table.bbox  # (x0, top, x1, bottom)
                        x0 = float(tbl_bbox[0]) / pw
                        y0 = float(tbl_bbox[1]) / ph
                        x1 = float(tbl_bbox[2]) / pw
                        y1 = float(tbl_bbox[3]) / ph
                        bbox = {"x": round(x0, 5), "y": round(y0, 5),
                                "w": round(x1 - x0, 5), "h": round(y1 - y0, 5)}
                        if bbox["w"] <= 0 or bbox["h"] <= 0:
                            continue
                        try:
                            extracted = table.extract()
                            table_md = "\n".join(
                                " | ".join(str(c or "") for c in row) for row in extracted
                            )
                        except Exception:
                            table_md = f"[Table {tbl_idx + 1}]"
                        elem_id = self._make_id(session_id, page_num, "table", bbox, table_md)
                        elements.append(StructuredElement(
                            id=elem_id, type="table", page=page_num,
                            bbox=bbox, content=table_md, confidence=0.8,
                            metadata={"table_index": tbl_idx},
                        ))
                except Exception as e:
                    logger.debug(f"pdfplumber 表格检测失败 (page {page_num}): {e}")

        logger.info(
            f"[PDFStructure] pdfplumber 降级解析完成: {page_count} 页, {len(elements)} 元素"
        )

        # 关联 caption 到 figure/table
        elements = self._associate_captions(elements)

        return StructureResult(
            elements=elements,
            markdown_text=full_text,
            page_count=page_count,
            parse_method="pdfplumber",
        )

    def _get_markdown_text(self, pdf_path: Path) -> str:
        """使用 pymupdf4llm 转换 PDF 为 Markdown"""
        try:
            import pymupdf4llm
            md = pymupdf4llm.to_markdown(str(pdf_path))
            if md and md.strip():
                return md
        except Exception as e:
            logger.warning(f"pymupdf4llm 转换失败: {e}")

        # 降级: 用 fitz 直接提取纯文本
        try:
            import fitz
            doc = fitz.open(str(pdf_path))
            text = ""
            for page in doc:
                text += page.get_text() + "\n\n"
            doc.close()
            return text
        except Exception as e:
            logger.error(f"文本提取完全失败: {e}")
            return ""

    # ── 高级模式: MinerU ────────────────────────────────────────
    def _extract_with_mineru(
        self,
        pdf_path: Path,
        session_id: str,
    ) -> StructureResult:
        """使用 MinerU v2.x pipeline 提取结构"""
        import os
        import tempfile

        # MinerU 拉取/校验模型走 HuggingFace Hub，国内直连会 SSL 失败，需走镜像
        if not os.environ.get("HF_ENDPOINT"):
            os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

        try:
            from mineru.backend.pipeline.pipeline_analyze import doc_analyze as pipeline_doc_analyze
            from mineru.backend.pipeline.model_json_to_middle_json import result_to_middle_json
            from mineru.backend.pipeline.para_split import para_split
            from mineru.backend.pipeline.pipeline_middle_json_mkcontent import union_make as pipeline_union_make
            from mineru.data.data_reader_writer import FileBasedDataWriter
            from mineru.utils.enum_class import MakeMode
        except ImportError:
            raise ImportError(
                "MinerU 未安装。请运行: pip install 'mineru[all]'"
            )

        # 读取 PDF 字节
        pdf_bytes = pdf_path.read_bytes()

        # 运行 pipeline 分析（模型推理）
        logger.info(f"[PDFStructure] MinerU pipeline 开始分析: {pdf_path.name}")
        infer_results, all_image_lists, all_pdf_docs, lang_list, ocr_enabled_list = pipeline_doc_analyze(
            [pdf_bytes],
            ["en"],
            parse_method="auto",
            formula_enable=True,
            table_enable=True,
        )

        if not infer_results or not infer_results[0]:
            logger.warning("[PDFStructure] MinerU 未返回结果")
            raise RuntimeError("MinerU pipeline 返回空结果")

        # 中间处理：model_json → middle_json → para_split → union_make
        with tempfile.TemporaryDirectory() as tmp_dir:
            img_dir = os.path.join(tmp_dir, "images")
            os.makedirs(img_dir, exist_ok=True)
            img_writer = FileBasedDataWriter(img_dir)

            # Step 1: 转换推理结果为中间 JSON
            middle_json = result_to_middle_json(
                infer_results[0],
                all_image_lists[0],
                all_pdf_docs[0],
                img_writer,
                lang=lang_list[0],
                ocr_enable=ocr_enabled_list[0],
                formula_enabled=True,
            )
            page_info_list = middle_json.get("pdf_info", [])

            # Step 2: 段落分割（生成 para_blocks）
            para_split(page_info_list)

            # Step 3: 生成 Markdown 和 content_list
            md_content = pipeline_union_make(
                page_info_list,
                MakeMode.MM_MD,
                img_dir,
            ) or ""

            content_list = pipeline_union_make(
                page_info_list,
                MakeMode.CONTENT_LIST,
                img_dir,
            ) or []

        # 从 infer_results 获取页数
        page_count = len(infer_results[0])
        markdown_text = md_content or ""

        # 解析 content_list 生成结构化元素
        elements: list[StructuredElement] = []
        for idx, item in enumerate(content_list):
            page_idx = item.get("page_idx", 0)
            page_num = page_idx + 1
            item_type = item.get("type", "text")
            bbox_raw = item.get("bbox", None)

            if not bbox_raw or len(bbox_raw) != 4:
                continue

            # MinerU content_list 的 bbox 已经归一化到 0-1000 范围
            # 直接除以 1000 转换为 0-1 归一化坐标
            x0_norm = bbox_raw[0] / 1000.0
            y0_norm = bbox_raw[1] / 1000.0
            x1_norm = bbox_raw[2] / 1000.0
            y1_norm = bbox_raw[3] / 1000.0

            w = x1_norm - x0_norm
            h = y1_norm - y0_norm
            if w <= 0 or h <= 0:
                continue

            bbox = {
                "x": round(max(0, x0_norm), 5),
                "y": round(max(0, y0_norm), 5),
                "w": round(min(1, w), 5),
                "h": round(min(1, h), 5),
            }

            # 映射类型
            elem_type = self._map_mineru_type(item_type)
            if elem_type == "discarded":
                continue

            content, html, latex = self._mineru_content(item, elem_type)
            elem_id = self._make_id(session_id, page_num, elem_type, bbox, content)

            elements.append(StructuredElement(
                id=elem_id,
                type=elem_type,
                page=page_num,
                bbox=bbox,
                content=content,
                html=html,
                latex=latex,
                confidence=0.95,
                metadata={"mineru_type": item_type},
            ))

        # 关联 caption 到 figure/table
        elements = self._associate_captions(elements)

        logger.info(
            f"[PDFStructure] MinerU 解析完成: {page_count} 页, {len(elements)} 元素 "
            f"(text={sum(1 for e in elements if e.type in ('text','heading'))}, "
            f"table={sum(1 for e in elements if e.type == 'table')}, "
            f"figure={sum(1 for e in elements if e.type == 'figure')}, "
            f"formula={sum(1 for e in elements if e.type == 'formula')})"
        )

        return StructureResult(
            elements=elements,
            markdown_text=markdown_text,
            page_count=page_count,
            parse_method="mineru",
        )

    @classmethod
    def _mineru_content(cls, item: dict, kind: str) -> tuple[str, str | None, str | None]:
        """Read MinerU v2 content lists, including table bodies and attached captions."""
        def read(value):
            if isinstance(value, list):
                value = "\n".join(part for part in value if isinstance(part, str))
            if not isinstance(value, str):
                return ""
            return value.encode("utf-8", errors="ignore").decode("utf-8").strip()

        text = read(item.get("text")) or read(item.get("content"))
        html = None
        if kind == "table":
            html = read(item.get("table_body")) or read(item.get("html")) or None
            if html:
                text = cls._html_table_to_markdown(html) or text or html
            else:
                text = read(item.get("latex")) or text or read(item.get("table_caption"))
        elif kind == "figure":
            text = text or read(item.get("image_caption")) or read(item.get("img_caption"))
        return text, html, text if kind == "formula" else None

    @staticmethod
    def _html_table_to_markdown(html: str) -> str:
        """将 HTML 表格转换为 Markdown 格式
        
        如果表格包含 colspan/rowspan（合并单元格），直接返回原始 HTML，
        因为 Markdown 无法表达合并单元格，强制转换会导致列错位。
        """
        # 检测合并单元格 - 如果存在则保留原始 HTML
        if re.search(r'(?:colspan|rowspan)\s*=\s*["\']?\d', html, re.IGNORECASE):
            # 清理 HTML：移除多余空白，保留结构
            cleaned = re.sub(r'\s+', ' ', html).strip()
            return cleaned

        try:
            import pandas as pd
            # pandas can read HTML tables directly
            from io import StringIO

            dfs = pd.read_html(StringIO(html))
            if dfs:
                return dfs[0].to_markdown(index=False)
        except Exception:
            pass

        # Fallback: simple regex-based extraction
        try:
            rows = re.findall(r'<tr[^>]*>(.*?)</tr>', html, re.DOTALL | re.IGNORECASE)
            if not rows:
                return ""
            table_data: list[list[str]] = []
            for row in rows:
                cells = re.findall(r'<t[dh][^>]*>(.*?)</t[dh]>', row, re.DOTALL | re.IGNORECASE)
                # Strip HTML tags from cell content
                clean_cells = [re.sub(r'<[^>]+>', '', c).strip() for c in cells]
                if clean_cells:
                    table_data.append(clean_cells)
            if not table_data:
                return ""
            # Build markdown table
            col_count = max(len(r) for r in table_data)
            lines = []
            for i, row in enumerate(table_data):
                padded = row + [''] * (col_count - len(row))
                lines.append('| ' + ' | '.join(padded) + ' |')
                if i == 0:
                    lines.append('| ' + ' | '.join(['---'] * col_count) + ' |')
            return '\n'.join(lines)
        except Exception:
            return ""

    @staticmethod
    def _map_mineru_type(mineru_type: str) -> str:
        """映射 MinerU 元素类型到本系统类型"""
        mapping = {
            "text": "text",
            "title": "heading",
            "table": "table",
            "figure": "figure",
            "image": "figure",
            "equation": "formula",
            "interline_equation": "formula",
            "inline_equation": "formula",
            "code": "code",
            "caption": "caption",
            "header": "text",
            "footer": "text",
            "list": "text",
            "discarded": "discarded",
        }
        return mapping.get(mineru_type, "text")

    # ── 辅助方法 ────────────────────────────────────────────────
    @staticmethod
    def _extract_block_text(block: dict) -> tuple[str, dict]:
        """提取文本块的文本和字体信息"""
        text = ""
        max_size = 0
        is_bold = False
        font_names = set()

        for line in block.get("lines", []):
            line_text = ""
            for span in line.get("spans", []):
                span_text = span.get("text", "")
                line_text += span_text
                size = span.get("size", 12)
                if size > max_size:
                    max_size = size
                flags = span.get("flags", 0)
                if flags & 2 ** 4:  # bold flag
                    is_bold = True
                font_name = span.get("font", "")
                if font_name:
                    font_names.add(font_name)
            text += line_text + "\n"

        text = text.rstrip("\n")
        return text, {
            "max_size": max_size,
            "is_bold": is_bold,
            "font_names": font_names,
        }

    def _classify_text_block(
        self,
        text: str,
        font_info: dict,
        block: dict,
        skip_formula: bool = False,
    ) -> str:
        """分类文本块类型

        Args:
            skip_formula: 跳过启发式公式检测（hybrid 模式下由 MFD/MFR 负责公式识别）
        """
        first_line = text.split("\n")[0].strip()

        # 公式检测（hybrid 模式跳过，由 MFD/MFR 负责）
        if not skip_formula and self._is_formula(text, font_info):
            return "formula"

        # 标题检测
        max_size = font_info.get("max_size", 12)
        is_bold = font_info.get("is_bold", False)
        if max_size >= 14 and len(first_line) < 120:
            if not first_line.endswith(".") and not first_line.endswith("。"):
                return "heading"
        if is_bold and len(first_line) < 80 and "\n" not in text.strip():
            return "heading"

        # 图注/表注检测
        lower = first_line.lower()
        if lower.startswith(("fig.", "fig ", "figure", "图")) and len(first_line) < 200:
            return "caption"
        if lower.startswith(("table", "tab.", "tab ", "表")) and len(first_line) < 200:
            return "caption"

        return "text"

    def _is_formula(self, text: str, font_info: dict) -> bool:
        """启发式公式检测"""
        stripped = text.strip()
        if not stripped:
            return False

        # 1. 高比例数学 Unicode 字符
        math_chars = sum(1 for c in stripped if c in MATH_UNICODE or MATH_PATTERN.match(c))
        total_chars = len(stripped)
        if total_chars > 0 and math_chars / total_chars > 0.3:
            return True

        # 2. LaTeX 行内公式模式
        if LATEX_INLINE.search(stripped):
            return True

        # 3. 数学字体
        font_names = font_info.get("font_names", set())
        for fn in font_names:
            if SUPERSCRIPT_FONT.search(fn):
                # 如果文本很短且包含数学字体，很可能是公式
                if total_chars < 200:
                    return True

        # 4. 独立行公式特征：短文本 + 包含 =、∑、∫ 等
        if total_chars < 150:
            formula_indicators = set("=∑∫∏∂∇√∞±≤≥≠≈≡∝")
            if any(c in formula_indicators for c in stripped):
                # 排除普通句子（包含大量普通字母）
                alpha_ratio = sum(1 for c in stripped if c.isalpha() and c.isascii()) / max(total_chars, 1)
                if alpha_ratio < 0.6:
                    return True

        return False

    @staticmethod
    def _normalize_bbox(
        x0: float, y0: float, x1: float, y1: float,
        pw: float, ph: float,
    ) -> Optional[dict]:
        """将绝对坐标归一化为 0-1 范围"""
        if pw <= 0 or ph <= 0:
            return None
        x = max(0, x0 / pw)
        y = max(0, y0 / ph)
        w = min(1, (x1 - x0) / pw)
        h = min(1, (y1 - y0) / ph)
        if w <= 0 or h <= 0:
            return None
        return {
            "x": round(x, 5),
            "y": round(y, 5),
            "w": round(w, 5),
            "h": round(h, 5),
        }

    @staticmethod
    def _clean_surrogates(text: str) -> str:
        """去除未配对代理字符（MinerU/OCR 输出偶见），否则 sqlite 入库与 UTF-8 编码会抛 UnicodeEncodeError"""
        if not text:
            return text
        try:
            text.encode("utf-8")
            return text
        except UnicodeEncodeError:
            return text.encode("utf-8", errors="ignore").decode("utf-8")

    @staticmethod
    def _make_id(
        session_id: str,
        page: int,
        elem_type: str,
        bbox: dict,
        content: str,
    ) -> str:
        """生成稳定的元素 ID（FIX: 加入 bbox w/h 提高唯一性，避免同位置同内容前缀的元素碰撞）"""
        raw = f"{session_id}:{page}:{elem_type}:{bbox.get('x',0):.4f}:{bbox.get('y',0):.4f}:{bbox.get('w',0):.4f}:{bbox.get('h',0):.4f}:{content[:80]}"
        # OCR 输出可能含未配对代理字符（surrogates），encode 需容错
        return hashlib.sha1(raw.encode("utf-8", errors="replace")).hexdigest()[:12]

    @staticmethod
    def _associate_captions(elements: list[StructuredElement]) -> list[StructuredElement]:
        """将 caption 元素的文本关联到最近的 figure/table 元素。

        对于 figure 元素，如果 content 只是占位符（如 "[Figure]"），
        则用关联的 caption 文本替换。
        对于 table 元素，caption 文本追加到 metadata 中。
        """
        # 按页分组
        from collections import defaultdict
        pages: dict[int, list[StructuredElement]] = defaultdict(list)
        for e in elements:
            pages[e.page].append(e)

        # 对每页，匹配 caption → 最近的 figure/table
        for page_num, page_elems in pages.items():
            captions = [e for e in page_elems if e.type == "caption"]
            targets = [e for e in page_elems if e.type in ("figure", "table")]
            if not captions or not targets:
                continue

            for cap in captions:
                cap_cy = cap.bbox.get("y", 0) + cap.bbox.get("h", 0) / 2
                cap_cx = cap.bbox.get("x", 0) + cap.bbox.get("w", 0) / 2

                # Find nearest figure/table by vertical distance (captions are usually just above/below)
                best = None
                best_dist = float("inf")
                for t in targets:
                    t_cy = t.bbox.get("y", 0) + t.bbox.get("h", 0) / 2
                    t_cx = t.bbox.get("x", 0) + t.bbox.get("w", 0) / 2
                    dist = abs(cap_cy - t_cy) + abs(cap_cx - t_cx) * 0.3  # weight vertical more
                    if dist < best_dist:
                        best_dist = dist
                        best = t

                if best and best_dist < 0.3:  # reasonable proximity threshold
                    cap_text = cap.content.strip()
                    if best.type == "figure":
                        # Replace placeholder content with caption
                        if best.content in ("", "[Figure]", "[Image]") or best.content.startswith("[Figure"):
                            best.content = cap_text
                        else:
                            # Append caption if figure already has some content
                            if cap_text and cap_text not in best.content:
                                best.content = best.content + "\n" + cap_text
                    elif best.type == "table":
                        # For tables, store caption in metadata and prepend to content if content is placeholder
                        best.metadata["caption"] = cap_text
                        if best.content.startswith("[Table"):
                            best.content = cap_text

        return elements

    @staticmethod
    def _remove_overlapping_text(elements: list[StructuredElement]) -> list[StructuredElement]:
        """移除与表格/图片区域重叠的文本块"""
        # 收集非文本区域
        non_text_regions = [
            e for e in elements if e.type in ("table", "figure")
        ]
        if not non_text_regions:
            return elements

        def overlap_ratio(a_bbox: dict, b_bbox: dict) -> float:
            """计算 a 被 b 覆盖的比例"""
            ax1, ay1 = a_bbox["x"], a_bbox["y"]
            ax2, ay2 = ax1 + a_bbox["w"], ay1 + a_bbox["h"]
            bx1, by1 = b_bbox["x"], b_bbox["y"]
            bx2, by2 = bx1 + b_bbox["w"], by1 + b_bbox["h"]

            ix1 = max(ax1, bx1)
            iy1 = max(ay1, by1)
            ix2 = min(ax2, bx2)
            iy2 = min(ay2, by2)

            if ix1 >= ix2 or iy1 >= iy2:
                return 0.0

            inter_area = (ix2 - ix1) * (iy2 - iy1)
            a_area = a_bbox["w"] * a_bbox["h"]
            return inter_area / a_area if a_area > 0 else 0.0

        result = []
        for elem in elements:
            if elem.type in ("text", "heading", "caption", "formula"):
                # 检查是否被表格或图片覆盖
                is_overlapped = any(
                    elem.page == region.page and overlap_ratio(elem.bbox, region.bbox) > 0.5
                    for region in non_text_regions
                )
                if is_overlapped:
                    continue
            result.append(elem)

        return result


# ─── 单例 ─────────────────────────────────────────────────────────
_service: Optional[PDFStructureService] = None


def get_pdf_structure_service() -> PDFStructureService:
    """获取 PDF 结构化解析服务单例"""
    global _service
    if _service is None:
        _service = PDFStructureService()
    return _service

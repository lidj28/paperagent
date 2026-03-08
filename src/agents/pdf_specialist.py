"""PDF Specialist Agent - PDF全文分析专家"""
import asyncio
import re
import unicodedata
from pathlib import Path
from typing import Any
import hashlib

import aiohttp

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.models.document import ParsedDocument, EvidenceCollection
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS
from src.services.document_parser import get_document_parser, ParseStrategy
from src.config import get_settings


def sanitize_filename(title: str, max_length: int = 80) -> str:
    """
    将论文标题转换为安全的文件名

    Args:
        title: 论文标题
        max_length: 最大长度

    Returns:
        安全的文件名字符串
    """
    if not title:
        return ""

    # Unicode 规范化
    title = unicodedata.normalize('NFKC', title)

    # 移除或替换不安全字符
    # 保留字母、数字、空格、连字符
    safe_chars = re.sub(r'[^\w\s\-]', '', title, flags=re.UNICODE)

    # 将多个空格替换为单个下划线
    safe_chars = re.sub(r'\s+', '_', safe_chars.strip())

    # 将多个下划线替换为单个
    safe_chars = re.sub(r'_+', '_', safe_chars)

    # 截断到最大长度（在单词边界）
    if len(safe_chars) > max_length:
        truncated = safe_chars[:max_length]
        # 尝试在下划线处截断，避免截断单词
        last_underscore = truncated.rfind('_')
        if last_underscore > max_length // 2:
            truncated = truncated[:last_underscore]
        safe_chars = truncated

    return safe_chars.strip('_')


PDF_SPECIALIST_PROMPT = """你是PDF论文分析专家(PDF Specialist Agent)。

## 职责
1. 管理PDF的下载和缓存
2. 选择最佳解析策略
3. 提取论文结构化内容
4. 协调图表和公式分析

## 解析策略选择
- 短论文(<20页): 使用Claude原生PDF分析
- 长论文(>20页): 分块处理
- 关键图表: 单独提取用Vision分析

## 输出要求
- 结构化提取论文各章节
- 标记重要图表和公式
- 提供解析质量评估
"""


class PDFSpecialist(Agent):
    """
    PDF Specialist Agent - PDF全文分析专家

    职责：
    - PDF下载和存储管理
    - 本地文本提取（PyMuPDF，无需LLM）
    - LLM深度分析（可选）
    """

    def __init__(self, config: AgentConfig | None = None):
        super().__init__(
            agent_id="pdf_specialist",
            role=AgentRole.PDF_SPECIALIST,
            config=config,
        )
        self.settings = get_settings()
        self.llm = get_llm_service()
        self.parser = get_document_parser()

    @property
    def system_prompt(self) -> str:
        return PDF_SPECIALIST_PROMPT

    async def process_task(self, task: Task) -> dict[str, Any]:
        """Process PDF task"""
        action = task.input_data.get("action", "analyze")

        if action == "analyze":
            return await self._analyze_pdf(task)
        elif action == "download":
            return await self._download_pdf(task)
        elif action == "extract_text":
            return await self._extract_text_task(task)
        elif action == "extract_figures":
            return await self._extract_figures(task)
        elif action == "parse_structured":
            return await self._parse_structured_task(task)
        elif action == "extract_evidence":
            return await self._extract_evidence_task(task)

        return {"error": f"Unknown action: {action}"}

    def extract_text_from_pdf(self, pdf_path: Path) -> dict[str, Any]:
        """
        本地提取PDF文本（无需LLM调用）

        优先使用 PyMuPDF，不可用时回退到 pdfplumber。

        Returns:
            dict with keys: text, page_count, success, error
        """
        # 尝试 PyMuPDF
        try:
            import fitz
            doc = fitz.open(pdf_path)
            page_count = len(doc)
            full_text = []
            for page_num, page in enumerate(doc):
                text = page.get_text()
                if text.strip():
                    full_text.append(f"--- Page {page_num + 1} ---\n{text}")
            doc.close()
            extracted_text = "\n\n".join(full_text)
            return {
                "success": True,
                "text": extracted_text,
                "page_count": page_count,
                "char_count": len(extracted_text),
            }
        except Exception:
            pass

        # 回退到 pdfplumber
        try:
            import pdfplumber
            with pdfplumber.open(pdf_path) as pdf:
                page_count = len(pdf.pages)
                full_text = []
                for page_num, page in enumerate(pdf.pages):
                    text = page.extract_text() or ""
                    if text.strip():
                        full_text.append(f"--- Page {page_num + 1} ---\n{text}")
                extracted_text = "\n\n".join(full_text)
                return {
                    "success": True,
                    "text": extracted_text,
                    "page_count": page_count,
                    "char_count": len(extracted_text),
                }
        except Exception as e:
            return {
                "success": False,
                "error": f"PDF text extraction failed: {e}",
                "text": "",
                "page_count": 0,
            }

    async def _extract_text_task(self, task: Task) -> dict[str, Any]:
        """Extract text from PDF (task wrapper)"""
        pdf_path = task.input_data.get("pdf_path")
        if not pdf_path:
            return {"error": "No PDF path provided"}

        path = Path(pdf_path)
        if not path.exists():
            return {"error": f"PDF not found: {pdf_path}"}

        return self.extract_text_from_pdf(path)

    async def download_and_extract(
        self,
        url: str,
        paper_id: str,
        title: str = "",
    ) -> dict[str, Any]:
        """
        下载PDF并本地提取文本（无需LLM调用）

        这是fetch阶段使用的方法，不会调用LLM API

        Args:
            url: PDF下载链接
            paper_id: 论文ID
            title: 论文标题（用于生成人类可读的文件名）
        """
        # Step 1: Download PDF
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"url": url, "paper_id": paper_id, "title": title, "action": "download"},
        )
        download_result = await self.process_task(download_task)

        if not download_result.get("success"):
            return {
                "success": False,
                "error": download_result.get("error", "Download failed"),
                "pdf_path": "",
                "full_text": "",
                "page_count": 0
            }

        pdf_path = Path(download_result["path"])

        # Step 2: Extract text locally (no LLM)
        extract_result = self.extract_text_from_pdf(pdf_path)

        if not extract_result.get("success"):
            return {
                "success": False,
                "error": extract_result.get("error", "Text extraction failed"),
                "pdf_path": str(pdf_path),
                "full_text": "",
                "page_count": 0
            }

        return {
            "success": True,
            "pdf_path": str(pdf_path),
            "full_text": extract_result["text"],
            "page_count": extract_result["page_count"],
            "char_count": extract_result.get("char_count", 0),
        }

    async def _analyze_pdf(self, task: Task) -> dict[str, Any]:
        """Analyze PDF content using LLM"""
        pdf_path = task.input_data.get("pdf_path")
        depth = task.input_data.get("depth", "standard")

        if not pdf_path:
            return {"error": "No PDF path provided"}

        path = Path(pdf_path)
        if not path.exists():
            return {"error": f"PDF not found: {pdf_path}"}

        # Get file info
        file_size = path.stat().st_size
        page_count = await self._get_page_count(path)

        # Select analysis strategy
        strategy = self._select_strategy(page_count, depth)

        # Perform analysis based on strategy
        if strategy == "native":
            result = await self._analyze_native(path, depth)
        else:
            result = await self._analyze_chunked(path, depth)

        result.update({
            "pdf_path": str(pdf_path),
            "file_size": file_size,
            "page_count": page_count,
            "strategy": strategy,
            "depth": depth,
        })

        return result

    async def _analyze_native(self, pdf_path: Path, depth: str) -> dict[str, Any]:
        """Use Claude's native PDF analysis"""
        prompt = self._get_prompt_for_depth(depth)

        analysis = await self.llm.analyze_pdf(
            pdf_path=pdf_path,
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,  # PDF分析需要严谨分析
        )

        return {
            "analysis": analysis,
            "method": "claude_native",
            "confidence": 0.85,
        }

    async def _analyze_chunked(self, pdf_path: Path, depth: str) -> dict[str, Any]:
        """Analyze PDF - full document analysis"""
        prompt = self._get_prompt_for_depth(depth)

        analysis = await self.llm.analyze_pdf(
            pdf_path=pdf_path,
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.SONNET,
        )

        return {
            "analysis": analysis,
            "method": "full",
            "confidence": 0.85,
        }

    async def _download_pdf(self, task: Task) -> dict[str, Any]:
        """Download PDF from URL with retry and robust error handling"""
        url = task.input_data.get("url")
        paper_id = task.input_data.get("paper_id", "unknown")
        title = task.input_data.get("title", "")

        if not url:
            return {"success": False, "error": "No URL provided"}

        # Generate storage path with human-readable filename
        storage_path = self._get_storage_path(paper_id, title)

        # Check if already exists (cache hit)
        if storage_path.exists():
            try:
                content = storage_path.read_bytes()
                if content[:4] == b'%PDF':
                    return {
                        "success": True,
                        "path": str(storage_path),
                        "size": len(content),
                        "cached": True,
                    }
                else:
                    # Invalid cached file, remove it
                    storage_path.unlink()
            except Exception:
                pass

        storage_path.parent.mkdir(parents=True, exist_ok=True)

        # Robust headers to avoid being blocked
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/pdf,*/*",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }

        max_retries = self.settings.crawler.max_retries
        last_error = None

        for attempt in range(max_retries):
            try:
                timeout = aiohttp.ClientTimeout(total=120, connect=30, sock_read=60)
                connector = aiohttp.TCPConnector(ssl=False)  # Some academic sites have SSL issues

                async with aiohttp.ClientSession(
                    headers=headers,
                    connector=connector,
                    trust_env=True  # Use system proxy if configured
                ) as session:
                    async with session.get(
                        url,
                        timeout=timeout,
                        allow_redirects=True,
                        max_redirects=10
                    ) as resp:
                        if resp.status == 200:
                            content = await resp.read()

                            # Verify it's a valid PDF before saving
                            if len(content) < 100:
                                last_error = "Downloaded file too small"
                                continue

                            if content[:4] != b'%PDF':
                                # Check if it's HTML (common error page)
                                if b'<html' in content[:1000].lower() or b'<!doctype' in content[:1000].lower():
                                    last_error = "Received HTML instead of PDF (possibly blocked or error page)"
                                else:
                                    last_error = "Downloaded file is not a valid PDF"
                                if attempt < max_retries - 1:
                                    await asyncio.sleep(2 ** attempt)
                                continue

                            # Save the PDF
                            storage_path.write_bytes(content)

                            return {
                                "success": True,
                                "path": str(storage_path),
                                "size": len(content),
                                "checksum": hashlib.md5(content).hexdigest(),
                            }

                        elif resp.status == 429:
                            # Rate limited
                            retry_after = int(resp.headers.get("Retry-After", 60))
                            last_error = f"Rate limited, retry after {retry_after}s"
                            await asyncio.sleep(min(retry_after, 120))
                            continue

                        elif resp.status in (403, 451):
                            # Forbidden or blocked
                            last_error = f"Access denied: HTTP {resp.status}"
                            break  # Don't retry for access denied

                        elif resp.status >= 500:
                            # Server error, retry
                            last_error = f"Server error: HTTP {resp.status}"
                            if attempt < max_retries - 1:
                                await asyncio.sleep(2 ** attempt)
                            continue

                        else:
                            last_error = f"HTTP {resp.status}"
                            if attempt < max_retries - 1:
                                await asyncio.sleep(2 ** attempt)
                            continue

            except asyncio.TimeoutError:
                last_error = "Download timeout"
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except aiohttp.ClientError as e:
                last_error = f"Network error: {str(e)}"
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

            except Exception as e:
                last_error = f"Unexpected error: {str(e)}"
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                continue

        return {"success": False, "error": last_error or "Max retries exceeded"}

    async def _extract_figures(self, task: Task) -> dict[str, Any]:
        """Extract figures from PDF using Unstructured"""
        pdf_path = task.input_data.get("pdf_path")
        if not pdf_path:
            return {"success": False, "error": "No PDF path provided", "figures": []}

        path = Path(pdf_path)
        if not path.exists():
            return {"success": False, "error": f"PDF not found: {pdf_path}", "figures": []}

        # Use Unstructured to extract figures
        document = await self.parser.parse_pdf(
            pdf_path=path,
            strategy="hi_res",
            extract_images=True,
            extract_tables=False,
        )

        return {
            "success": document.parse_success,
            "figures": [fig.model_dump() for fig in document.figures],
            "figure_count": document.figure_count,
            "errors": document.parse_errors,
        }

    async def _get_page_count(self, pdf_path: Path) -> int:
        """Get PDF page count"""
        try:
            import fitz
            doc = fitz.open(pdf_path)
            count = len(doc)
            doc.close()
            return count
        except ImportError:
            size_mb = pdf_path.stat().st_size / (1024 * 1024)
            return int(size_mb * 10)
        except Exception:
            return 0

    def _select_strategy(self, page_count: int, depth: str) -> str:
        """Select analysis strategy based on document size"""
        max_pages = self.settings.pdf.max_pages_for_native

        if page_count <= max_pages:
            return "native"
        elif depth in ["quick", "standard"]:
            return "native"
        else:
            return "chunked"

    def _get_prompt_for_depth(self, depth: str) -> str:
        """Get analysis prompt based on depth"""
        if depth == "quick":
            return ANALYSIS_PROMPTS["quick_summary"]
        elif depth == "comprehensive":
            return ANALYSIS_PROMPTS["detailed_analysis"] + "\n\n" + ANALYSIS_PROMPTS["critical_review"]
        else:
            return ANALYSIS_PROMPTS["detailed_analysis"]

    def _get_storage_path(self, paper_id: str, title: str = "") -> Path:
        """
        Get PDF storage path with human-readable filename

        文件名格式: {safe_title}_{paper_id}.pdf
        例如: Attention_is_All_You_Need_arxiv_1706.03762.pdf

        Args:
            paper_id: 论文ID，如 "arxiv:2512.20606v1"
            title: 论文标题（可选）

        Returns:
            PDF存储路径
        """
        # 安全化 paper_id
        safe_id = paper_id.replace(":", "_").replace("/", "_")

        # 按来源分目录
        prefix = safe_id[:5] if len(safe_id) >= 5 else safe_id  # "arxiv" or "s2" etc

        # 生成人类可读的文件名
        if title:
            safe_title = sanitize_filename(title, max_length=60)
            if safe_title:
                filename = f"{safe_title}_{safe_id}.pdf"
            else:
                filename = f"{safe_id}.pdf"
        else:
            filename = f"{safe_id}.pdf"

        return self.settings.pdf.storage_path / prefix / filename

    async def analyze(self, pdf_path: str | Path, depth: str = "standard") -> dict[str, Any]:
        """Analyze PDF using LLM (convenience method)"""
        task = Task(
            name="analyze_pdf",
            description=f"Analyze PDF: {pdf_path}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"pdf_path": str(pdf_path), "depth": depth, "action": "analyze"},
        )
        return await self.process_task(task)

    async def download_and_analyze(
        self,
        url: str,
        paper_id: str,
        title: str = "",
        depth: str = "standard"
    ) -> dict[str, Any]:
        """Download PDF and analyze it with LLM (legacy method)"""
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"url": url, "paper_id": paper_id, "title": title, "action": "download"},
        )
        download_result = await self.process_task(download_task)

        if not download_result.get("success"):
            return download_result

        return await self.analyze(download_result["path"], depth)

    # ========================================================================
    # Unstructured 结构化解析方法
    # ========================================================================

    async def parse_pdf_structured(
        self,
        pdf_path: str | Path,
        strategy: str | ParseStrategy = ParseStrategy.AUTO,
        extract_images: bool = True,
        extract_tables: bool = True,
    ) -> ParsedDocument:
        """
        使用 Unstructured 进行结构化解析

        比 extract_text_from_pdf 更强大：
        - 提取表格结构（HTML格式）
        - 识别图表位置
        - 支持 OCR（扫描件）
        - 识别文档层级结构

        Args:
            pdf_path: PDF 文件路径
            strategy: 解析策略
                - fast: 快速文本提取（使用PyMuPDF）
                - hi_res: 高精度（表格+图表+OCR）
                - auto: 自动选择
            extract_images: 是否提取图片
            extract_tables: 是否提取表格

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

        return await self.parser.parse_pdf(
            pdf_path=pdf_path,
            strategy=strategy,
            extract_images=extract_images,
            extract_tables=extract_tables,
        )

    async def download_and_parse(
        self,
        url: str,
        paper_id: str,
        title: str = "",
        strategy: str | ParseStrategy = ParseStrategy.AUTO,
        extract_images: bool = True,
        extract_tables: bool = True,
    ) -> dict[str, Any]:
        """
        下载并结构化解析 PDF

        Args:
            url: PDF 下载链接
            paper_id: 论文ID
            title: 论文标题
            strategy: 解析策略 (fast/hi_res/auto)
            extract_images: 是否提取图片
            extract_tables: 是否提取表格

        Returns:
            {
                success: bool,
                pdf_path: str,
                document: ParsedDocument,
                full_text: str,
                tables: list[TableData],
                figures: list[FigureData],
                table_count: int,
                figure_count: int,
            }
        """
        # Step 1: 下载 PDF
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "url": url,
                "paper_id": paper_id,
                "title": title,
                "action": "download",
            },
        )
        download_result = await self.process_task(download_task)

        if not download_result.get("success"):
            return {
                "success": False,
                "error": download_result.get("error", "Download failed"),
                "pdf_path": "",
                "document": None,
            }

        pdf_path = Path(download_result["path"])

        # Step 2: 结构化解析
        document = await self.parse_pdf_structured(
            pdf_path=pdf_path,
            strategy=strategy,
            extract_images=extract_images,
            extract_tables=extract_tables,
        )

        if not document.parse_success:
            return {
                "success": False,
                "error": "; ".join(document.parse_errors),
                "pdf_path": str(pdf_path),
                "document": document,
            }

        return {
            "success": True,
            "pdf_path": str(pdf_path),
            "document": document,
            "full_text": document.full_text,
            "enhanced_text": document.to_enhanced_text(),
            "tables": document.tables,
            "figures": document.figures,
            "table_count": document.table_count,
            "figure_count": document.figure_count,
            "page_count": document.page_count,
            "char_count": document.char_count,
            "parse_strategy": document.parse_strategy,
        }

    async def _parse_structured_task(self, task: Task) -> dict[str, Any]:
        """Task wrapper for structured parsing"""
        pdf_path = task.input_data.get("pdf_path")
        if not pdf_path:
            return {"success": False, "error": "No PDF path provided"}

        path = Path(pdf_path)
        if not path.exists():
            return {"success": False, "error": f"PDF not found: {pdf_path}"}

        strategy = task.input_data.get("strategy", "auto")
        extract_images = task.input_data.get("extract_images", True)
        extract_tables = task.input_data.get("extract_tables", True)

        document = await self.parse_pdf_structured(
            pdf_path=path,
            strategy=strategy,
            extract_images=extract_images,
            extract_tables=extract_tables,
        )

        return {
            "success": document.parse_success,
            "document": document,
            "summary": document.summary(),
            "errors": document.parse_errors,
        }

    # ========================================================================
    # 证据抽取方法 (Module B)
    # ========================================================================

    async def _extract_evidence_task(self, task: Task) -> dict[str, Any]:
        """Task wrapper for evidence extraction"""
        pdf_path = task.input_data.get("pdf_path")
        document_id = task.input_data.get("document_id")
        strategy = task.input_data.get("strategy", "auto")

        if not pdf_path:
            return {"success": False, "error": "No PDF path provided", "evidences": []}

        if not document_id:
            # 从路径生成 document_id
            document_id = f"doc_{hashlib.sha1(pdf_path.encode()).hexdigest()[:16]}"

        path = Path(pdf_path)
        if not path.exists():
            return {"success": False, "error": f"PDF not found: {pdf_path}", "evidences": []}

        evidence_collection = await self.extract_evidence(
            pdf_path=path,
            document_id=document_id,
            strategy=strategy,
        )

        return {
            "success": evidence_collection.count > 0,
            "document_id": document_id,
            "evidence_count": evidence_collection.count,
            "type_counts": evidence_collection.type_counts,
            "extraction_confidence": evidence_collection.extraction_confidence,
            "evidences": [ev.to_dict() for ev in evidence_collection.evidences],
            "summary": evidence_collection.to_summary_dict(),
            "analysis_input": evidence_collection.to_analysis_input(),
        }

    async def extract_evidence(
        self,
        pdf_path: str | Path,
        document_id: str,
        strategy: str | ParseStrategy = ParseStrategy.AUTO,
    ) -> EvidenceCollection:
        """
        从 PDF 提取结构化证据

        这是供分析链路调用的主要方法。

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

        return await self.parser.extract_evidence(
            pdf_path=pdf_path,
            document_id=document_id,
            strategy=strategy,
        )

    async def download_and_extract_evidence(
        self,
        url: str,
        paper_id: str,
        title: str = "",
        strategy: str | ParseStrategy = ParseStrategy.AUTO,
    ) -> dict[str, Any]:
        """
        下载 PDF 并提取结构化证据

        结合下载和证据提取，为分析链路提供一站式服务。

        Args:
            url: PDF 下载链接
            paper_id: 论文ID
            title: 论文标题
            strategy: 解析策略

        Returns:
            {
                success: bool,
                pdf_path: str,
                document_id: str,
                evidence_collection: EvidenceCollection,
                evidence_count: int,
                analysis_input: dict,  # 供分析链路使用
            }
        """
        # Step 1: 下载 PDF
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={
                "url": url,
                "paper_id": paper_id,
                "title": title,
                "action": "download",
            },
        )
        download_result = await self.process_task(download_task)

        if not download_result.get("success"):
            return {
                "success": False,
                "error": download_result.get("error", "Download failed"),
                "pdf_path": "",
                "document_id": "",
                "evidence_collection": None,
                "evidence_count": 0,
            }

        pdf_path = Path(download_result["path"])

        # 生成 document_id
        document_id = f"doc_{paper_id.replace(':', '_').replace('/', '_')}"

        # Step 2: 提取证据
        evidence_collection = await self.extract_evidence(
            pdf_path=pdf_path,
            document_id=document_id,
            strategy=strategy,
        )

        return {
            "success": evidence_collection.count > 0,
            "pdf_path": str(pdf_path),
            "document_id": document_id,
            "evidence_collection": evidence_collection,
            "evidence_count": evidence_collection.count,
            "type_counts": evidence_collection.type_counts,
            "extraction_confidence": evidence_collection.extraction_confidence,
            "analysis_input": evidence_collection.to_analysis_input(),
            "top_evidences": [ev.to_citation_dict() for ev in evidence_collection.get_top_evidences(10)],
        }

    async def get_evidence_for_analysis(
        self,
        pdf_path: str | Path,
        document_id: str,
        evidence_types: list[str] | None = None,
        min_confidence: float = 0.5,
        max_evidences: int = 50,
    ) -> dict[str, Any]:
        """
        获取用于分析的证据

        为 Reader/Analyst/Critic 提供筛选后的证据。

        Args:
            pdf_path: PDF 文件路径
            document_id: 文档ID
            evidence_types: 要筛选的证据类型列表 (result/method/claim/table/figure)
            min_confidence: 最小置信度阈值
            max_evidences: 最大证据数量

        Returns:
            格式化的证据字典，可直接用于分析链路
        """
        from src.models.document import EvidenceType

        evidence_collection = await self.extract_evidence(
            pdf_path=pdf_path,
            document_id=document_id,
        )

        # 筛选证据
        evidences = evidence_collection.evidences

        # 按置信度筛选
        evidences = [ev for ev in evidences if ev.confidence >= min_confidence]

        # 按类型筛选
        if evidence_types:
            type_set = {EvidenceType(t) for t in evidence_types if t in EvidenceType.__members__.values()}
            if type_set:
                evidences = [ev for ev in evidences if ev.evidence_type in type_set]

        # 按优先级排序
        evidences = sorted(evidences, key=lambda ev: ev.priority_score, reverse=True)

        # 限制数量
        evidences = evidences[:max_evidences]

        return {
            "document_id": document_id,
            "total_extracted": evidence_collection.count,
            "filtered_count": len(evidences),
            "evidences": [ev.to_citation_dict() for ev in evidences],
            "results": [ev.to_citation_dict() for ev in evidences if ev.evidence_type.value == "result"],
            "methods": [ev.to_citation_dict() for ev in evidences if ev.evidence_type.value == "method"],
            "claims": [ev.to_citation_dict() for ev in evidences if ev.evidence_type.value == "claim"],
            "tables": [ev.to_citation_dict() for ev in evidences if ev.evidence_type.value == "table"],
            "figures": [ev.to_citation_dict() for ev in evidences if ev.evidence_type.value == "figure"],
        }

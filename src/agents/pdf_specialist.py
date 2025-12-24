"""PDF Specialist Agent - PDF全文分析专家"""
from pathlib import Path
from typing import Any
import hashlib

from src.agents.base import Agent, AgentConfig, AgentRole
from src.models.message import Task
from src.services.llm import get_llm_service, ModelTier, ANALYSIS_PROMPTS
from src.config import get_settings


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

        return {"error": f"Unknown action: {action}"}

    def extract_text_from_pdf(self, pdf_path: Path) -> dict[str, Any]:
        """
        使用PyMuPDF本地提取PDF文本（无需LLM调用）

        Returns:
            dict with keys: text, page_count, success, error
        """
        try:
            import fitz  # PyMuPDF
        except ImportError:
            return {
                "success": False,
                "error": "PyMuPDF not installed. Run: pip install pymupdf",
                "text": "",
                "page_count": 0
            }

        try:
            doc = fitz.open(pdf_path)
            page_count = len(doc)

            # 提取所有页面的文本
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

        except Exception as e:
            return {
                "success": False,
                "error": f"Text extraction failed: {str(e)}",
                "text": "",
                "page_count": 0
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
    ) -> dict[str, Any]:
        """
        下载PDF并本地提取文本（无需LLM调用）

        这是fetch阶段使用的方法，不会调用LLM API
        """
        # Step 1: Download PDF
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"url": url, "paper_id": paper_id, "action": "download"},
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
        """Download PDF from URL"""
        import aiohttp

        url = task.input_data.get("url")
        paper_id = task.input_data.get("paper_id", "unknown")

        if not url:
            return {"error": "No URL provided"}

        # Generate storage path
        storage_path = self._get_storage_path(paper_id)
        storage_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=60)) as resp:
                    if resp.status == 200:
                        content = await resp.read()
                        storage_path.write_bytes(content)

                        # Verify it's a valid PDF
                        if content[:4] != b'%PDF':
                            storage_path.unlink()
                            return {"error": "Downloaded file is not a valid PDF"}

                        return {
                            "success": True,
                            "path": str(storage_path),
                            "size": len(content),
                            "checksum": hashlib.md5(content).hexdigest(),
                        }
                    else:
                        return {"error": f"Download failed: HTTP {resp.status}"}

        except Exception as e:
            return {"error": f"Download error: {str(e)}"}

    async def _extract_figures(self, task: Task) -> dict[str, Any]:
        """Extract and analyze figures from PDF"""
        return {
            "figures": [],
            "note": "Figure extraction not yet implemented",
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

    def _get_storage_path(self, paper_id: str) -> Path:
        """Get PDF storage path"""
        # 使用完整paper_id生成唯一文件名，避免冲突
        # e.g., "arxiv:2512.20606v1" -> "arxiv_2512.20606v1.pdf"
        safe_name = paper_id.replace(":", "_").replace("/", "_")
        # 按来源分目录
        prefix = safe_name[:5] if len(safe_name) >= 5 else safe_name  # "arxiv" or "ss" etc
        return self.settings.pdf.storage_path / prefix / f"{safe_name}.pdf"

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
        depth: str = "standard"
    ) -> dict[str, Any]:
        """Download PDF and analyze it with LLM (legacy method)"""
        download_task = Task(
            name="download_pdf",
            description=f"Download PDF for {paper_id}",
            assigned_to=self.id,
            assigned_by="direct_call",
            input_data={"url": url, "paper_id": paper_id, "action": "download"},
        )
        download_result = await self.process_task(download_task)

        if not download_result.get("success"):
            return download_result

        return await self.analyze(download_result["path"], depth)

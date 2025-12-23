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
    - 选择解析策略
    - 提取结构化内容
    - 协调深度分析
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
        elif action == "extract_figures":
            return await self._extract_figures(task)

        return {"error": f"Unknown action: {action}"}

    async def _analyze_pdf(self, task: Task) -> dict[str, Any]:
        """Analyze PDF content"""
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
            tier=ModelTier.SONNET if depth != "comprehensive" else ModelTier.OPUS,
        )

        return {
            "analysis": analysis,
            "method": "claude_native",
            "confidence": 0.85,
        }

    async def _analyze_chunked(self, pdf_path: Path, depth: str) -> dict[str, Any]:
        """Analyze PDF in chunks for long documents"""
        # For MVP, we'll use native analysis with truncation warning
        # Full chunking implementation would be more complex

        prompt = self._get_prompt_for_depth(depth) + """

注意：这是一篇较长的论文，请重点关注：
1. 摘要和引言
2. 方法论核心部分
3. 主要实验结果
4. 结论"""

        analysis = await self.llm.analyze_pdf(
            pdf_path=pdf_path,
            prompt=prompt,
            system_prompt=self.system_prompt,
            tier=ModelTier.OPUS,  # Use Opus for long documents
        )

        return {
            "analysis": analysis,
            "method": "chunked",
            "confidence": 0.75,
            "warning": "Long document - some details may be summarized",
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
        # This would use PyMuPDF to extract images
        # For MVP, return placeholder
        return {
            "figures": [],
            "note": "Figure extraction not yet implemented in MVP",
        }

    async def _get_page_count(self, pdf_path: Path) -> int:
        """Get PDF page count"""
        try:
            import fitz  # PyMuPDF
            doc = fitz.open(pdf_path)
            count = len(doc)
            doc.close()
            return count
        except ImportError:
            # If PyMuPDF not installed, estimate from file size
            size_mb = pdf_path.stat().st_size / (1024 * 1024)
            return int(size_mb * 10)  # Rough estimate
        except Exception:
            return 0

    def _select_strategy(self, page_count: int, depth: str) -> str:
        """Select analysis strategy based on document size"""
        max_pages = self.settings.pdf.max_pages_for_native

        if page_count <= max_pages:
            return "native"
        elif depth in ["quick", "standard"]:
            return "native"  # Still use native but with focused prompt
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
        # Organize by first characters of ID
        prefix = paper_id.replace(":", "_")[:10]
        return self.settings.pdf.storage_path / prefix[:2] / f"{prefix}.pdf"

    async def analyze(self, pdf_path: str | Path, depth: str = "standard") -> dict[str, Any]:
        """Analyze PDF (convenience method)"""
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
        """Download PDF and analyze it"""
        # First download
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

        # Then analyze
        return await self.analyze(download_result["path"], depth)

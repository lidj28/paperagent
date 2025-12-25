"""
Live Crawler Tests - 验证各爬虫适配器的实际工作情况

运行方式:
    python -m pytest tests/test_crawlers_live.py -v -s

注意：这些测试会进行实际网络请求，可能因网络问题或API变更而失败
"""
import asyncio
import pytest
from datetime import datetime


# ==================== ArXiv Adapter Tests ====================

class TestArxivAdapterLive:
    """ArXiv 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.arxiv import ArxivAdapter
        return ArxivAdapter()

    @pytest.mark.asyncio
    async def test_fetch_latest(self, adapter):
        """测试获取最新论文"""
        papers = await adapter.fetch_latest(max_results=5)

        print(f"\n=== ArXiv fetch_latest ===")
        print(f"获取论文数: {len(papers)}")

        assert len(papers) > 0, "应该获取到论文"

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:100]}..." if paper.abstract else "Abstract: None")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Published: {paper.published_date}")

            # 验证字段
            assert paper.id.startswith("arxiv:"), f"ID应以arxiv:开头: {paper.id}"
            assert paper.title, "标题不能为空"
            assert paper.authors, "作者列表不能为空"
            assert paper.pdf_url and paper.pdf_url.endswith(".pdf"), f"PDF URL 格式错误: {paper.pdf_url}"

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("transformer attention", max_results=5)

        print(f"\n=== ArXiv search 'transformer attention' ===")
        print(f"搜索结果数: {len(papers)}")

        assert len(papers) > 0, "搜索应该返回结果"

        for paper in papers[:2]:
            print(f"- {paper.title[:60]}...")
            # 搜索结果应该包含相关关键词
            text = f"{paper.title} {paper.abstract}".lower()
            assert "transformer" in text or "attention" in text, "搜索结果应包含搜索词"


# ==================== Semantic Scholar Adapter Tests ====================

class TestSemanticScholarAdapterLive:
    """Semantic Scholar 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.semantic_scholar import SemanticScholarAdapter
        return SemanticScholarAdapter()

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("large language model", max_results=5)

        print(f"\n=== Semantic Scholar search 'large language model' ===")
        print(f"搜索结果数: {len(papers)}")

        assert len(papers) > 0, "搜索应该返回结果"

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:100]}..." if paper.abstract else "Abstract: None")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Categories: {paper.categories}")
            print(f"Published: {paper.published_date}")

            assert paper.id.startswith("s2:"), f"ID应以s2:开头: {paper.id}"
            assert paper.title, "标题不能为空"


# ==================== HuggingFace Adapter Tests ====================

class TestHuggingFaceAdapterLive:
    """HuggingFace Daily Papers 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.huggingface import HuggingFaceAdapter
        return HuggingFaceAdapter()

    @pytest.mark.asyncio
    async def test_fetch_latest(self, adapter):
        """测试获取最新论文"""
        papers = await adapter.fetch_latest(max_results=5)

        print(f"\n=== HuggingFace fetch_latest ===")
        print(f"获取论文数: {len(papers)}")

        assert len(papers) > 0, "应该获取到论文"

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:100]}..." if paper.abstract else "Abstract: None")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Published: {paper.published_date}")

            assert paper.id.startswith("hf:"), f"ID应以hf:开头: {paper.id}"
            assert paper.title, "标题不能为空"
            # HuggingFace 论文通常是 arXiv 论文
            if paper.pdf_url:
                assert "arxiv.org/pdf" in paper.pdf_url, f"PDF URL 应指向 arXiv: {paper.pdf_url}"

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("vision", max_results=5)

        print(f"\n=== HuggingFace search 'vision' ===")
        print(f"搜索结果数: {len(papers)}")

        # HuggingFace 不直接支持搜索，通过过滤实现
        for paper in papers[:2]:
            print(f"- {paper.title[:60]}...")


# ==================== Papers With Code Adapter Tests ====================

class TestPapersWithCodeAdapterLive:
    """Papers With Code 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.papers_with_code import PapersWithCodeAdapter
        return PapersWithCodeAdapter()

    @pytest.mark.asyncio
    async def test_fetch_latest(self, adapter):
        """测试获取最新论文"""
        papers = await adapter.fetch_latest(max_results=5)

        print(f"\n=== Papers With Code fetch_latest ===")
        print(f"获取论文数: {len(papers)}")

        assert len(papers) > 0, "应该获取到论文"

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:100]}..." if paper.abstract else "Abstract: None")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Code URL: {paper.code_url}")
            print(f"Published: {paper.published_date}")

            assert paper.id.startswith("pwc:"), f"ID应以pwc:开头: {paper.id}"
            assert paper.title, "标题不能为空"

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("image classification", max_results=5)

        print(f"\n=== Papers With Code search 'image classification' ===")
        print(f"搜索结果数: {len(papers)}")

        assert len(papers) > 0, "搜索应该返回结果"

        for paper in papers[:2]:
            print(f"- {paper.title[:60]}...")


# ==================== DBLP Adapter Tests ====================

class TestDBLPAdapterLive:
    """DBLP 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.dblp import DBLPAdapter
        return DBLPAdapter(enrich_abstracts=False)  # 禁用摘要补充以加快测试

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("neural network", max_results=5)

        print(f"\n=== DBLP search 'neural network' ===")
        print(f"搜索结果数: {len(papers)}")

        assert len(papers) > 0, "搜索应该返回结果"

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:50]}..." if paper.abstract else "Abstract: (DBLP不提供摘要)")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Categories: {paper.categories}")
            print(f"Published: {paper.published_date}")

            assert paper.id.startswith("dblp:"), f"ID应以dblp:开头: {paper.id}"
            assert paper.title, "标题不能为空"

    @pytest.mark.asyncio
    async def test_enrich_abstracts(self):
        """测试从 Semantic Scholar 补充摘要"""
        from src.agents.crawlers.dblp import DBLPAdapter
        adapter = DBLPAdapter(enrich_abstracts=True)

        papers = await adapter.search("attention is all you need", max_results=3)

        print(f"\n=== DBLP with S2 enrichment ===")
        for paper in papers:
            print(f"- {paper.title[:50]}...")
            print(f"  Abstract: {paper.abstract[:80]}..." if paper.abstract else "  Abstract: None")
            print(f"  PDF: {paper.pdf_url}")


# ==================== ACL Anthology Adapter Tests ====================

class TestACLAnthologyAdapterLive:
    """ACL Anthology 适配器实时测试"""

    @pytest.fixture
    def adapter(self):
        from src.agents.crawlers.acl_anthology import ACLAnthologyAdapter
        return ACLAnthologyAdapter()

    @pytest.mark.asyncio
    async def test_fetch_latest(self, adapter):
        """测试获取最新论文（通过 RSS）"""
        papers = await adapter.fetch_latest(max_results=5)

        print(f"\n=== ACL Anthology fetch_latest (RSS) ===")
        print(f"获取论文数: {len(papers)}")

        # ACL RSS 可能有时无法访问
        if len(papers) == 0:
            print("警告: RSS 获取失败，可能是网络问题")
            pytest.skip("ACL RSS unavailable")

        for i, paper in enumerate(papers[:3]):
            print(f"\n--- Paper {i+1} ---")
            print(f"ID: {paper.id}")
            print(f"Title: {paper.title[:80]}...")
            print(f"Authors: {paper.authors[:3]}")
            print(f"Abstract: {paper.abstract[:100]}..." if paper.abstract else "Abstract: None")
            print(f"PDF URL: {paper.pdf_url}")
            print(f"Published: {paper.published_date}")

            assert paper.id.startswith("acl:"), f"ID应以acl:开头: {paper.id}"
            assert paper.title, "标题不能为空"

    @pytest.mark.asyncio
    async def test_search(self, adapter):
        """测试搜索功能"""
        papers = await adapter.search("language model", max_results=5)

        print(f"\n=== ACL Anthology search 'language model' ===")
        print(f"搜索结果数: {len(papers)}")

        # ACL 搜索依赖于网站结构，可能不稳定
        if len(papers) == 0:
            print("警告: 搜索未返回结果，可能是网站结构变化")

        for paper in papers[:3]:
            print(f"- {paper.title[:60]}...")
            print(f"  Abstract: {paper.abstract[:60]}..." if paper.abstract else "  Abstract: None")


# ==================== 综合测试 ====================

class TestUnifiedCrawler:
    """统一 Crawler 测试"""

    @pytest.mark.asyncio
    async def test_crawler_with_multiple_sources(self):
        """测试统一 Crawler 从多个源获取论文"""
        from src.agents.crawler import create_default_crawler

        crawler = create_default_crawler()

        print(f"\n=== Unified Crawler ===")
        print(f"已注册的数据源: {list(crawler.adapters.keys())}")
        print(f"可用数据源: {crawler.available_sources}")

        # 测试 fetch_latest
        papers = await crawler.fetch_latest(limit=3)

        print(f"总获取论文数: {len(papers)}")

        # 按来源统计
        source_counts = {}
        for paper in papers:
            source = paper.source.value if hasattr(paper.source, 'value') else str(paper.source)
            source_counts[source] = source_counts.get(source, 0) + 1

        print(f"来源分布: {source_counts}")

        assert len(papers) > 0, "应该从至少一个源获取到论文"


# ==================== PDF URL 验证 ====================

class TestPDFURLValidity:
    """PDF URL 有效性测试"""

    @pytest.mark.asyncio
    async def test_arxiv_pdf_url_format(self):
        """验证 arXiv PDF URL 格式"""
        from src.agents.crawlers.arxiv import ArxivAdapter

        adapter = ArxivAdapter()
        papers = await adapter.fetch_latest(max_results=3)

        print(f"\n=== PDF URL Format Test ===")
        for paper in papers:
            pdf_url = paper.pdf_url
            print(f"PDF URL: {pdf_url}")

            assert pdf_url, "PDF URL 不能为空"
            assert pdf_url.startswith("https://arxiv.org/pdf/"), f"格式错误: {pdf_url}"
            assert pdf_url.endswith(".pdf"), f"应以.pdf结尾: {pdf_url}"

            # 验证 ID 提取正确
            # URL: https://arxiv.org/pdf/2401.12345.pdf
            # ID: arxiv:2401.12345
            arxiv_id = paper.id.replace("arxiv:", "")
            assert arxiv_id in pdf_url, f"PDF URL 应包含论文 ID: {arxiv_id} not in {pdf_url}"


# ==================== 运行入口 ====================

if __name__ == "__main__":
    # 运行所有测试
    pytest.main([__file__, "-v", "-s"])

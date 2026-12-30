# -*- coding: utf-8 -*-
"""Integration tests for active services

Validates functionality of completed modules:
- Module B: LLM Multi-Provider Layer
- Module D: Paper Lecture/DeepRead
- Module E: PDF Chat
- Module G: Tool Governance
"""
import asyncio
import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ============ Module B: LLM Provider Tests ============

class TestModuleB_LLMProvider:
    """Module B: LLM Multi-Provider Layer Tests"""

    def test_model_tier(self):
        """Test model tier enum"""
        from src.services.llm_provider import ModelTier

        assert ModelTier.OPUS.value == "opus"
        assert ModelTier.SONNET.value == "sonnet"
        assert ModelTier.HAIKU.value == "haiku"
        print("[OK] ModelTier enum works correctly")

    def test_provider_capability(self):
        """Test provider capability enum"""
        from src.services.llm_provider import ProviderCapability

        assert ProviderCapability.TEXT.value == "text"
        assert ProviderCapability.VISION.value == "vision"
        assert ProviderCapability.TOOLS.value == "tools"
        print("[OK] ProviderCapability enum works correctly")

    def test_budget_config(self):
        """Exercise the limits enforced by the LLM tool loop."""
        from src.services.llm_provider import BudgetConfig, BudgetManager

        config = BudgetConfig.quick()
        budget = BudgetManager(config)
        budget.record_input_tokens(config.context_budget_tokens - 1)
        assert budget.check_context_budget(1)
        assert not budget.check_context_budget(2)
        assert budget.check_tool_budget(config.max_tool_rounds, config.max_total_tool_time)
        assert not budget.check_tool_budget(config.max_tool_rounds + 1, 0)
        assert not budget.check_tool_budget(1, config.max_total_tool_time + 1)
        assert "max_images" not in budget.to_dict()["config"]


# ============ Module D: Lecture Tests ============

class TestModuleD_Lecture:
    """Module D: Paper Lecture/DeepRead Tests"""

    def test_lecture_mode(self):
        """Test lecture mode"""
        from src.models.lecture import LectureMode

        assert LectureMode.QUICK.value == "quick"
        assert LectureMode.DEEP.value == "deep"
        print("[OK] LectureMode enum works correctly")

    def test_lecture_citation(self):
        """Test lecture citation"""
        from src.models.lecture import Citation

        citation = Citation(
            element_id="elem_001",
            page_index=5,
            bbox={"x0": 0.1, "y0": 0.2, "x1": 0.9, "y1": 0.3},
            snippet="Key finding about attention",
        )

        assert citation.element_id == "elem_001"
        assert citation.page_index == 5
        print("[OK] Citation model works correctly")

    def test_glossary_term(self):
        """Test glossary term"""
        from src.models.lecture import GlossaryTerm

        term = GlossaryTerm(
            term="Attention",
            definition="A mechanism for weighting inputs",
            related_elements=["elem_001"],
        )

        assert term.term == "Attention"
        print("[OK] GlossaryTerm model works correctly")

    def test_lecture_section(self):
        """Test lecture section"""
        from src.models.lecture import LectureSection

        section = LectureSection(
            id="sec_001",
            title="Paper Overview",
            content="This paper presents...",
            bullets=["Point 1", "Point 2"],
            order=1,
        )

        assert section.id == "sec_001"
        assert section.order == 1
        assert len(section.bullets) == 2
        print("[OK] LectureSection model works correctly")


# ============ Module E: PDF Chat Tests ============

class TestModuleE_PDFChat:
    """Module E: PDF Chat Tests"""

    def test_selection_types(self):
        """Test selection types"""
        from src.models.pdf_chat import SelectionType

        assert SelectionType.TEXT.value == "text"
        assert SelectionType.BBOX.value == "bbox"
        assert SelectionType.TABLE_CELL.value == "table_cell"
        print("[OK] SelectionType enum works correctly")

    def test_query_intent(self):
        """Test query intent"""
        from src.models.pdf_chat import QueryIntent

        assert QueryIntent.TABLE_DATA.value == "table_data"
        assert QueryIntent.FIGURE_EXPLAIN.value == "figure_explain"
        assert QueryIntent.CONCEPT.value == "concept"
        print("[OK] QueryIntent enum works correctly")

    def test_selection_context(self):
        """Test selection context"""
        from src.models.pdf_chat import SelectionContext, SelectionType

        selection = SelectionContext(
            type=SelectionType.TEXT,
            page_index=3,
            text="attention mechanism",
        )

        assert selection.type == SelectionType.TEXT
        assert selection.page_index == 3
        print("[OK] SelectionContext model works correctly")

    def test_answer_citation(self):
        """Test answer citation"""
        from src.models.pdf_chat import AnswerCitation

        citation = AnswerCitation(
            element_id="elem_001",
            page_index=5,
            bbox={"x0": 0.1, "y0": 0.2, "x1": 0.9, "y1": 0.3},
            snippet="The attention weights...",
            confidence=0.95,
        )

        assert citation.confidence == 0.95
        assert citation.element_id == "elem_001"
        print("[OK] AnswerCitation model works correctly")

    def test_sse_event(self):
        """Test SSE event"""
        from src.models.pdf_chat import SSEEvent

        event = SSEEvent(
            type="chunk",
            content="Partial response...",
        )

        assert event.type == "chunk"
        print("[OK] SSEEvent model works correctly")


# ============ Module G: Tool Governance Tests ============

class TestModuleG_ToolGovernance:
    """Module G: Tool Governance Tests"""

    def test_governance_config(self):
        """Test governance config"""
        from src.services.tools import ToolGovernanceConfig

        config = ToolGovernanceConfig()

        assert config.max_tool_rounds == 5
        assert config.max_total_tool_time == 30.0
        assert config.duplicate_threshold == 3
        assert config.audit_retention_days == 3
        print("[OK] ToolGovernanceConfig defaults are correct")

    def test_tool_security_level(self):
        """Test tool security level enum"""
        from src.services.tools import ToolSecurityLevel

        assert ToolSecurityLevel.SAFE.value == "safe"
        assert ToolSecurityLevel.NETWORK.value == "network"
        assert ToolSecurityLevel.CODE_EXEC.value == "code_exec"
        print("[OK] ToolSecurityLevel enum works correctly")

    def test_domain_whitelist(self):
        """Test domain whitelist"""
        from src.services.tools import OFFICIAL_DOMAIN_WHITELIST

        # Verify key domains are in whitelist
        assert "arxiv.org" in OFFICIAL_DOMAIN_WHITELIST
        assert "openreview.net" in OFFICIAL_DOMAIN_WHITELIST
        assert "api.semanticscholar.org" in OFFICIAL_DOMAIN_WHITELIST
        print("[OK] Domain whitelist contains expected domains")

    def test_role_permissions(self):
        """Test role permissions"""
        from src.services.tools import ROLE_TOOL_PERMISSIONS

        # Verify role permissions config
        assert "reader" in ROLE_TOOL_PERMISSIONS
        assert "coordinator" in ROLE_TOOL_PERMISSIONS
        assert "search" in ROLE_TOOL_PERMISSIONS["reader"]["categories"]
        print("[OK] Role permissions are configured correctly")

    def test_duplicate_detector(self):
        """Test duplicate call detector"""
        from src.services.tools import DuplicateCallDetector

        detector = DuplicateCallDetector(threshold=3, window_seconds=60)

        # First 2 calls should be allowed
        allowed1, count1 = detector.check_and_record("test", "hash1")
        allowed2, count2 = detector.check_and_record("test", "hash1")
        assert allowed1 is True
        assert allowed2 is True

        # Third call should be blocked
        allowed3, count3 = detector.check_and_record("test", "hash1")
        assert allowed3 is False
        assert count3 == 3
        print("[OK] DuplicateCallDetector works correctly")

    def test_governed_executor_allowlist(self):
        """Test governed executor allowlist"""
        from src.services.tools import GovernedToolExecutor, ToolGovernanceConfig

        config = ToolGovernanceConfig()
        executor = GovernedToolExecutor(config)

        # reader role cannot use web_search
        executor.start_session("reader")
        result = asyncio.run(executor.execute("web_search", query="test"))
        assert result.success is False
        assert "not allowed" in result.error
        print("[OK] Allowlist enforcement works correctly")

    def test_governed_executor_session_stats(self):
        """Test session stats"""
        from src.services.tools import GovernedToolExecutor, ToolGovernanceConfig

        config = ToolGovernanceConfig()
        executor = GovernedToolExecutor(config)
        executor.start_session("coordinator")

        # Execute a tool
        asyncio.run(executor.execute("query_knowledge", query="test"))

        stats = executor.get_session_stats()
        assert stats["tool_rounds"] == 1
        assert stats["current_role"] == "coordinator"
        print("[OK] Session stats tracking works correctly")


# ============ End-to-End Integration Tests ============

class TestEndToEndIntegration:
    """End-to-End Integration Tests"""

    def test_tool_governance_with_audit(self):
        """Test tool governance with audit integration"""
        from src.services.tools import GovernedToolExecutor, ToolGovernanceConfig

        config = ToolGovernanceConfig(audit_enabled=True)
        executor = GovernedToolExecutor(config)
        executor.start_session("coordinator")

        # Execute tool and check audit
        asyncio.run(executor.execute("query_knowledge", query="test"))

        audit_stats = executor.get_audit_stats()
        assert audit_stats["total_calls"] >= 1
        print("[OK] Tool governance with audit integration works correctly")

    def test_lecture_with_citations(self):
        """Test lecture report with citations"""
        from src.models.lecture import (
            LectureReport, LectureMode, LectureSection, Citation
        )

        citation = Citation(
            element_id="elem_001",
            page_index=3,
            snippet="Key finding",
        )

        section = LectureSection(
            id="sec_001",
            title="Overview",
            content="Paper overview...",
            citations=[citation],
            order=1,
        )

        report = LectureReport(
            id="lec_001",
            paper_id="arxiv:2401.00001",
            paper_title="Test Paper",
            mode=LectureMode.QUICK,
            sections=[section],
        )

        assert report.mode == LectureMode.QUICK
        assert len(report.sections) == 1
        assert len(report.sections[0].citations) == 1
        print("[OK] Lecture with citations works correctly")

    def test_pdf_chat_with_selection(self):
        """Test PDF chat with selection context"""
        from src.models.pdf_chat import (
            SelectionContext, SelectionType, AnswerCitation, QueryIntent
        )

        selection = SelectionContext(
            type=SelectionType.TABLE_CELL,
            page_index=5,
            element_id="table_001",
            row=2,
            col=3,
        )

        citation = AnswerCitation(
            element_id="table_001",
            page_index=5,
            bbox={"x0": 0.1, "y0": 0.2, "x1": 0.5, "y1": 0.3},
            confidence=0.9,
        )

        assert selection.type == SelectionType.TABLE_CELL
        assert citation.confidence == 0.9
        print("[OK] PDF chat with selection works correctly")


# ============ Run Tests ============

def run_all_tests():
    """Run all integration tests"""
    print("=" * 60)
    print("PaperAgent Module A-G Integration Tests")
    print("=" * 60)
    print()

    test_classes = [
        ("Module B: LLM Provider", TestModuleB_LLMProvider),
        ("Module D: Lecture", TestModuleD_Lecture),
        ("Module E: PDF Chat", TestModuleE_PDFChat),
        ("Module G: Tool Governance", TestModuleG_ToolGovernance),
        ("End-to-End Integration", TestEndToEndIntegration),
    ]

    passed = 0
    failed = 0

    for name, test_class in test_classes:
        print(f"\n--- {name} ---")
        instance = test_class()

        for method_name in dir(instance):
            if method_name.startswith("test_"):
                try:
                    method = getattr(instance, method_name)
                    method()
                    passed += 1
                except Exception as e:
                    print(f"[FAIL] {method_name}: {e}")
                    failed += 1

    print()
    print("=" * 60)
    print(f"Test Results: {passed} passed, {failed} failed")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    exit(0 if success else 1)

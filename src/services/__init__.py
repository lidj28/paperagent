"""Services package"""
from src.services.llm import LLMService, ModelTier
from src.services.knowledge import KnowledgeBase, get_knowledge_base, PaperKnowledge
from src.services.memory_v2 import MemorySystem, get_memory_system, MemorySystemV2, get_memory_system_v2
from src.services.quality_gate import (
    QualityGateService,
    QualityConfig,
    GateType,
    GateResult,
    GateCheckResult,
    QualityIssue,
    get_quality_gate_service,
)
from src.services.tools import (
    Tool,
    ToolCategory,
    ToolResult,
    ToolExecutor,
    get_tool_executor,
)
from src.services.resilience import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerError,
    CircuitState,
    RetryConfig,
    circuit_breaker,
    with_retry,
    timeout,
    resilient,
    get_circuit_registry,
)
from src.services.batch_processor import (
    BatchProcessor,
    BatchResult,
    PaperBatchProcessor,
    get_paper_processor,
    parallel_map,
)
from src.services.health import (
    HealthChecker,
    HealthStatus,
    ComponentHealth,
    SystemHealth,
    get_health_checker,
    get_health_endpoint,
)
from src.services.tracing import (
    TracingService,
    MetricsCollector,
    get_tracing_service,
    get_metrics_collector,
    init_observability,
    traced,
    async_traced,
    timed,
)
from src.services.document_parser import (
    DocumentParser,
    DocumentParserConfig,
    ParseStrategy,
    get_document_parser,
)
# Module B: LLM Provider 抽象层
from src.services.llm_provider import (
    LLMProvider,
    AnthropicProvider,
    CLIProvider,
    ProviderManager,
    ProviderCapability,
    BudgetConfig,
    BudgetManager,
    BudgetUsage,
    BudgetExceededError,
    CallContext,
    Message,
    ContentBlock,
    ContentType,
    CompletionResponse,
    get_provider_manager,
    estimate_tokens,
    ModelTier as ProviderModelTier,
)
# Module B: LLM 审计服务
from src.services.llm_audit import (
    LLMAuditService,
    get_llm_audit_service,
)
# Module C: 采集管道服务
from src.services.collection_pipeline import (
    SourcePriority,
    SourceConfig,
    CollectionConfig,
    CollectionResult,
    CollectionPipeline,
    CleanupResult,
    StorageCleanupService,
    get_collection_pipeline,
    get_cleanup_service,
    get_enabled_sources,
    DEFAULT_SOURCE_CONFIGS,
)

__all__ = [
    # LLM
    "LLMService",
    "ModelTier",
    # Knowledge
    "KnowledgeBase",
    "get_knowledge_base",
    "PaperKnowledge",
    # Memory (统一使用 v2)
    "MemorySystem",
    "get_memory_system",
    "MemorySystemV2",
    "get_memory_system_v2",
    # Quality Gate
    "QualityGateService",
    "QualityConfig",
    "GateType",
    "GateResult",
    "GateCheckResult",
    "QualityIssue",
    "get_quality_gate_service",
    # Tools
    "Tool",
    "ToolCategory",
    "ToolResult",
    "ToolExecutor",
    "get_tool_executor",
    # Resilience
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerError",
    "CircuitState",
    "RetryConfig",
    "circuit_breaker",
    "with_retry",
    "timeout",
    "resilient",
    "get_circuit_registry",
    # Batch Processor
    "BatchProcessor",
    "BatchResult",
    "PaperBatchProcessor",
    "get_paper_processor",
    "parallel_map",
    # Health
    "HealthChecker",
    "HealthStatus",
    "ComponentHealth",
    "SystemHealth",
    "get_health_checker",
    "get_health_endpoint",
    # Tracing (v2.0)
    "TracingService",
    "MetricsCollector",
    "get_tracing_service",
    "get_metrics_collector",
    "init_observability",
    "traced",
    "async_traced",
    "timed",
    # Document Parser (Unstructured)
    "DocumentParser",
    "DocumentParserConfig",
    "ParseStrategy",
    "get_document_parser",
    # Module B: LLM Provider 抽象层
    "LLMProvider",
    "AnthropicProvider",
    "CLIProvider",
    "ProviderManager",
    "ProviderCapability",
    "BudgetConfig",
    "BudgetManager",
    "BudgetUsage",
    "BudgetExceededError",
    "CallContext",
    "Message",
    "ContentBlock",
    "ContentType",
    "CompletionResponse",
    "get_provider_manager",
    "estimate_tokens",
    "ProviderModelTier",
    # Module B: LLM 审计服务
    "LLMAuditService",
    "get_llm_audit_service",
    # Module C: 采集管道服务
    "SourcePriority",
    "SourceConfig",
    "CollectionConfig",
    "CollectionResult",
    "CollectionPipeline",
    "CleanupResult",
    "StorageCleanupService",
    "get_collection_pipeline",
    "get_cleanup_service",
    "get_enabled_sources",
    "DEFAULT_SOURCE_CONFIGS",
]

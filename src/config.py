"""Configuration management for PaperAgent"""
from pathlib import Path
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMConfig(BaseSettings):
    """LLM configuration"""
    provider: str = "anthropic"
    model: str = "claude-sonnet"  # 默认模型（Sonnet tier 使用）
    opus_model: str = "claude-opus"  # Opus tier
    haiku_model: str = "claude-haiku"  # Haiku tier
    api_key: str = Field(default="", alias="ANTHROPIC_API_KEY")
    max_tokens: int = 64000  # 与 Claude Code CLI 保持一致
    temperature: float = 1.0  # Claude 默认值，与 Claude Code CLI 保持一致
    default_system_prompt: str = ""  # 默认系统提示词（可为空）

    # PDF support settings
    # litellm/newapi 等代理服务可能不支持 Claude 的原生 PDF 格式
    # 设为 False 时将使用文本提取方式
    native_pdf_support: bool = True


class CrawlerConfig(BaseSettings):
    """Crawler configuration"""
    arxiv_enabled: bool = True
    arxiv_categories: list[str] = Field(
        default=["cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.NE", "cs.MA"]
    )
    arxiv_max_results: int = 100
    semantic_scholar_enabled: bool = True
    semantic_scholar_api_key: str = ""  # 可选，用于更高的速率限制
    semantic_scholar_days_back: int = 7  # 回看天数
    huggingface_enabled: bool = True
    dblp_enabled: bool = True
    openreview_enabled: bool = True
    acl_anthology_enabled: bool = True
    # 请求配置
    request_timeout: int = 30
    request_delay: float = 1.0  # 请求间隔（秒）
    max_retries: int = 3  # 最大重试次数


class QualityConfig(BaseSettings):
    """Quality control configuration - 质量检验配置"""
    # Critic Agent settings
    enable_critic_review: bool = True
    critic_strictness: float = 0.7  # 0-1, higher = stricter

    # Editor Agent settings
    enable_editor_review: bool = True

    # Confidence thresholds
    min_confidence_threshold: float = 0.7
    require_human_review_below: float = 0.5

    # Multi-layer review
    enable_discussion_mode: bool = True
    max_discussion_rounds: int = 5

    # Validation
    validate_data_completeness: bool = True
    validate_analysis_consistency: bool = True

    # Scoring weights for Evaluator
    score_weights: dict = Field(default={
        "innovation": 0.3,
        "rigor": 0.25,
        "clarity": 0.2,
        "impact": 0.25,
    })


class PDFConfig(BaseSettings):
    """PDF analysis configuration"""
    storage_path: Path = Field(default=Path("data/pdfs"))
    cache_path: Path = Field(default=Path("data/cache"))
    figures_path: Path = Field(default=Path("data/figures"))
    default_depth: str = "standard"
    max_pages_for_native: int = 200  # 支持完整PDF分析，不截断
    chunk_max_tokens: int = 16000  # 增加token限制
    cache_enabled: bool = True
    cache_max_age_days: int = 30


class OutputConfig(BaseSettings):
    """Output configuration"""
    output_dir: Path = Field(default=Path("data/output"))
    markdown_enabled: bool = True
    markdown_path: Path = Field(default=Path("data/reports/markdown"))
    html_enabled: bool = True
    html_path: Path = Field(default=Path("data/reports/html"))

    # Email configuration
    email: dict = Field(default={
        "enabled": False,
        "smtp_server": "",
        "smtp_port": 587,
        "username": "",
        "password": "",
        "recipients": [],
    })

    # Webhook configuration (Feishu/DingTalk/Slack/Discord)
    webhook: dict = Field(default={
        "enabled": False,
        "type": "feishu",  # feishu, dingtalk, slack, discord
        "url": "",
    })

    # Custom API configuration
    api: dict = Field(default={
        "enabled": False,
        "url": "",
        "api_key": "",
    })


class Settings(BaseSettings):
    """Main settings"""
    app_name: str = "PaperAgent"
    debug: bool = False
    log_level: str = "INFO"
    data_dir: Path = Field(default=Path("data"))

    llm: LLMConfig = Field(default_factory=LLMConfig)
    crawler: CrawlerConfig = Field(default_factory=CrawlerConfig)
    quality: QualityConfig = Field(default_factory=QualityConfig)
    pdf: PDFConfig = Field(default_factory=PDFConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)

    # User preferences
    focus_keywords: list[str] = Field(
        default=["large language model", "LLM", "GPT", "transformer",
                 "multimodal", "agent", "reasoning", "RAG"]
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    def ensure_directories(self) -> None:
        """Create necessary directories"""
        for d in [self.data_dir, self.pdf.storage_path, self.pdf.cache_path,
                  self.pdf.figures_path, self.output.output_dir,
                  self.output.markdown_path, self.output.html_path]:
            d.mkdir(parents=True, exist_ok=True)


_settings: Optional[Settings] = None

def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_directories()
    return _settings

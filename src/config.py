"""Configuration management for PaperAgent"""
from pathlib import Path
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class _Section(BaseSettings):
    # 升级时忽略旧 .env 中已经停用的嵌套键。
    model_config = SettingsConfigDict(extra="ignore")


class LLMConfig(_Section):
    default_system_prompt: str = ""


class CrawlerConfig(_Section):
    arxiv_enabled: bool = True
    arxiv_categories: list[str] = Field(
        default=["cs.AI", "cs.LG", "cs.CL", "cs.CV", "cs.NE", "cs.MA"]
    )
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


class PDFConfig(_Section):
    storage_path: Path = Field(default=Path("data/pdfs"))
    cache_path: Path = Field(default=Path("data/cache"))
    max_pages_for_native: int = 200  # 支持完整PDF分析，不截断


class OutputConfig(_Section):
    output_dir: Path = Field(default=Path("data/output"))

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
    data_dir: Path = Field(default=Path("data"))

    llm: LLMConfig = Field(default_factory=LLMConfig)
    crawler: CrawlerConfig = Field(default_factory=CrawlerConfig)
    pdf: PDFConfig = Field(default_factory=PDFConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="ignore",
    )

    def ensure_directories(self) -> None:
        """Create necessary directories"""
        for d in (self.data_dir, self.pdf.storage_path, self.pdf.cache_path, self.output.output_dir):
            d.mkdir(parents=True, exist_ok=True)


_settings: Optional[Settings] = None

def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_directories()
    return _settings

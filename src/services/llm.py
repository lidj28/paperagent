"""LLM Service - 支持 Claude CLI 和 Anthropic SDK 两种模式"""
import asyncio
import json
import logging
import os
import subprocess
import tempfile
import threading
import time
from enum import Enum
from pathlib import Path

from src.config import get_settings

# 设置日志
logger = logging.getLogger(__name__)

# 分块配置
CHUNK_SIZE_BYTES = 800 * 1024  # 800KB per chunk (safe margin under 1M)
CHUNK_SIZE_CHARS = 100000  # ~100K chars per text chunk

# 使用 CLI 模式（推荐，自动处理代理和认证）
USE_CLI_MODE = True


class ModelTier(str, Enum):
    """Model tiers for different tasks"""
    OPUS = "opus"
    SONNET = "sonnet"
    HAIKU = "haiku"


def _load_claude_settings() -> dict | None:
    """从 Claude Code 配置文件加载设置"""
    claude_settings_paths = [
        Path.home() / ".claude" / "settings.json",
        Path.home() / ".claude" / "settings.local.json",
        Path(os.environ.get("USERPROFILE", "")) / ".claude" / "settings.json",
        Path(os.environ.get("USERPROFILE", "")) / ".claude" / "settings.local.json",
    ]

    for settings_path in claude_settings_paths:
        if settings_path.exists():
            try:
                import json
                with open(settings_path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception:
                pass
    return None


def _get_api_key_from_helper() -> str | None:
    """从 Claude Code 的 apiKeyHelper 获取 API 密钥"""
    settings = _load_claude_settings()
    if not settings:
        return None

    api_key_helper = settings.get("apiKeyHelper")
    if not api_key_helper:
        return None

    try:
        result = subprocess.run(
            api_key_helper,
            shell=True,
            capture_output=True,
            text=True,
            timeout=10
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return None


def _init_env() -> None:
    """初始化环境变量"""
    settings = _load_claude_settings()
    if not settings:
        return

    env_config = settings.get("env", {})
    for key, value in env_config.items():
        if key not in os.environ:
            os.environ[key] = value

    # 获取 API Key
    if "ANTHROPIC_API_KEY" not in os.environ:
        api_key = _get_api_key_from_helper()
        if api_key:
            os.environ["ANTHROPIC_API_KEY"] = api_key


# 初始化环境变量
_init_env()


class LLMService:
    """LLM 服务 - 支持 CLI 和 SDK 两种模式"""

    def __init__(self):
        self.settings = get_settings()
        self.use_cli = USE_CLI_MODE
        _init_env()

    def _get_model_name(self, tier: ModelTier) -> str:
        """Get model name from tier"""
        model_map = {
            ModelTier.OPUS: "claude-sonnet-4-20250514",
            ModelTier.SONNET: "claude-sonnet-4-20250514",
            ModelTier.HAIKU: "claude-haiku-3-5-20241022",
        }
        return model_map.get(tier, "claude-sonnet-4-20250514")

    async def _call_cli(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        max_retries: int = 3,
    ) -> str:
        """通过 Claude CLI 调用（自动处理代理和认证）- 流式输出，支持断流重试"""
        import sys
        import select

        for attempt in range(max_retries):
            try:
                result = await self._call_cli_once(prompt, system_prompt, max_tokens, attempt + 1)
                return result
            except TimeoutError as e:
                if attempt < max_retries - 1:
                    print(f"\n    [LLM] 响应超时，重试 ({attempt + 2}/{max_retries})...")
                else:
                    raise RuntimeError(f"Claude CLI 多次超时: {e}")
            except Exception as e:
                if attempt < max_retries - 1 and "timeout" in str(e).lower():
                    print(f"\n    [LLM] 连接中断，重试 ({attempt + 2}/{max_retries})...")
                else:
                    raise

        raise RuntimeError("Claude CLI 调用失败")

    async def _call_cli_once(
        self,
        prompt: str,
        system_prompt: str | None = None,
        max_tokens: int | None = None,
        attempt: int = 1,
    ) -> str:
        """单次 CLI 调用"""
        # 构建命令 - 使用流式输出
        # 注意: --output-format stream-json 配合 -p 需要 --verbose
        cmd = ["claude", "-p", "--verbose", "--output-format", "stream-json"]

        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])

        if max_tokens:
            cmd.extend(["--max-tokens", str(max_tokens)])

        cmd.extend(["--tools", ""])

        start_time = time.time()
        loop = asyncio.get_event_loop()

        # 流式读取超时设置（秒）
        STREAM_TIMEOUT = 60  # 60秒无数据视为断流

        def run_streaming():
            process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding='utf-8',
                cwd=tempfile.gettempdir(),
            )

            # 发送 prompt
            process.stdin.write(prompt)
            process.stdin.close()

            full_response = []
            char_count = 0
            last_update = 0
            last_data_time = time.time()

            retry_info = f" (重试{attempt})" if attempt > 1 else ""
            print(f"    [LLM] 等待响应...{retry_info}", end="", flush=True)

            # 设置非阻塞读取
            import io

            while True:
                # 检查进程是否结束
                poll_result = process.poll()
                if poll_result is not None:
                    # 进程已结束，读取剩余输出
                    remaining = process.stdout.read()
                    if remaining:
                        for line in remaining.strip().split('\n'):
                            if line.strip():
                                try:
                                    data = json.loads(line.strip())
                                    if data.get("type") == "result":
                                        result_text = data.get("result", "")
                                        if result_text:
                                            return result_text, 0, ""
                                except:
                                    pass
                    break

                # 尝试读取一行（带超时检测）
                line = process.stdout.readline()

                if line:
                    last_data_time = time.time()
                    line = line.strip()
                    if not line:
                        continue

                    try:
                        data = json.loads(line)
                        msg_type = data.get("type")

                        if msg_type == "assistant":
                            text = data.get("message", {}).get("content", [])
                            for block in text:
                                if block.get("type") == "text":
                                    chunk = block.get("text", "")
                                    full_response.append(chunk)
                                    char_count += len(chunk)
                                    if char_count - last_update >= 100:
                                        elapsed = time.time() - start_time
                                        print(f"\r    [LLM] 响应中... {char_count} 字符 ({elapsed:.0f}s)     ", end="", flush=True)
                                        last_update = char_count

                        elif msg_type == "result":
                            result_text = data.get("result", "")
                            if result_text:
                                return result_text, 0, ""

                    except json.JSONDecodeError:
                        continue
                else:
                    # 没有数据，检查是否超时
                    if time.time() - last_data_time > STREAM_TIMEOUT:
                        process.kill()
                        raise TimeoutError(f"流式响应超时 ({STREAM_TIMEOUT}s 无数据)")
                    time.sleep(0.1)  # 短暂等待

            # 如果没有通过 result 返回，使用收集的响应
            if full_response:
                return "".join(full_response), process.returncode, process.stderr.read()

            stderr = process.stderr.read()
            return "", process.returncode, stderr

        result_text, returncode, stderr = await loop.run_in_executor(None, run_streaming)

        elapsed = time.time() - start_time
        print(f"\r    [LLM] 完成 ({elapsed:.1f}s, {len(result_text)} 字符)                    ")

        if returncode != 0 and not result_text:
            error_msg = stderr or "Unknown error"
            print(f"    [LLM] 错误: {error_msg[:100]}")
            raise RuntimeError(f"Claude CLI error: {error_msg}")

        return result_text.strip()

    async def _call_cli_with_file(
        self,
        file_path: Path,
        prompt: str,
        system_prompt: str | None = None,
    ) -> str:
        """通过 Claude CLI 分析文件"""
        # claude 支持直接读取文件
        full_prompt = f"请分析以下文件：{file_path}\n\n{prompt}"

        cmd = [
            "claude", "-p", full_prompt,
            "--output-format", "text",
            "--allowed-tools", "Read",  # 只允许读取文件
        ]

        if system_prompt:
            cmd.extend(["--append-system-prompt", system_prompt])

        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=600,  # 10分钟超时（PDF可能较大）
                encoding='utf-8',
                cwd=str(file_path.parent),  # 设置工作目录以便读取文件
            )
        )

        if result.returncode != 0:
            error_msg = result.stderr or "Unknown error"
            raise RuntimeError(f"Claude CLI error: {error_msg}")

        return result.stdout.strip()

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        """生成文本 - 自动选择 CLI 或 SDK 模式"""
        if self.use_cli:
            return await self._call_cli(prompt, system_prompt, max_tokens)

        # SDK 模式
        import anthropic

        # 检查是否需要分块
        if len(prompt) > CHUNK_SIZE_CHARS:
            return await self._generate_chunked(prompt, system_prompt, tier, max_tokens)

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)

        response = client.messages.create(
            model=model,
            max_tokens=max_tokens or 8192,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=[{"role": "user", "content": prompt}],
        )

        return response.content[0].text if response.content else ""

    async def _generate_chunked(
        self,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
        max_tokens: int | None = None,
    ) -> str:
        """分块处理长文本"""
        import anthropic

        # 分割文本
        chunks = self._split_text(prompt, CHUNK_SIZE_CHARS)

        if len(chunks) == 1:
            # 单块直接处理
            client = anthropic.Anthropic()
            model = self._get_model_name(tier)
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens or 8192,
                system=system_prompt or self.settings.llm.default_system_prompt,
                messages=[{"role": "user", "content": prompt}],
            )
            return response.content[0].text if response.content else ""

        # 多块处理
        chunk_results = []
        for i, chunk in enumerate(chunks):
            chunk_prompt = f"[第 {i+1}/{len(chunks)} 部分]\n\n{chunk}\n\n请分析以上内容。"

            client = anthropic.Anthropic()
            model = self._get_model_name(tier)
            response = client.messages.create(
                model=model,
                max_tokens=max_tokens or 8192,
                system=system_prompt or self.settings.llm.default_system_prompt,
                messages=[{"role": "user", "content": chunk_prompt}],
            )
            result = response.content[0].text if response.content else ""
            chunk_results.append(f"## 第 {i+1} 部分分析\n\n{result}")

        # 合并并生成综合分析
        combined = "\n\n---\n\n".join(chunk_results)
        summary_prompt = f"""以下是对长文本分块分析的结果：

{combined}

请综合以上分析，给出完整的总结。"""

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)
        response = client.messages.create(
            model=model,
            max_tokens=max_tokens or 8192,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=[{"role": "user", "content": summary_prompt}],
        )
        return response.content[0].text if response.content else ""

    def _split_text(self, text: str, chunk_size: int) -> list[str]:
        """智能分割文本，尽量在段落边界分割"""
        if len(text) <= chunk_size:
            return [text]

        chunks = []
        current_pos = 0

        while current_pos < len(text):
            end_pos = min(current_pos + chunk_size, len(text))

            if end_pos < len(text):
                # 尝试在段落边界分割
                split_pos = text.rfind('\n\n', current_pos, end_pos)
                if split_pos == -1 or split_pos <= current_pos:
                    # 尝试在句子边界分割
                    split_pos = text.rfind('。', current_pos, end_pos)
                    if split_pos == -1 or split_pos <= current_pos:
                        split_pos = text.rfind('. ', current_pos, end_pos)
                if split_pos != -1 and split_pos > current_pos:
                    end_pos = split_pos + 1

            chunks.append(text[current_pos:end_pos].strip())
            current_pos = end_pos

        return [c for c in chunks if c]  # 过滤空块

    async def analyze_pdf(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """分析 PDF 文件 - 自动选择 CLI 或 SDK 模式"""
        if not pdf_path.exists():
            return f"Error: PDF file not found: {pdf_path}"

        if self.use_cli:
            # CLI 模式：直接让 Claude 读取文件
            return await self._call_cli_with_file(pdf_path, prompt, system_prompt)

        # SDK 模式
        import base64

        # 读取 PDF 文件
        pdf_content = pdf_path.read_bytes()
        pdf_size = len(pdf_content)

        # 如果文件小于限制，直接处理
        if pdf_size < CHUNK_SIZE_BYTES:
            return await self._analyze_pdf_direct(pdf_content, prompt, system_prompt, tier)

        # 大文件：分块处理
        return await self._analyze_pdf_chunked(pdf_path, prompt, system_prompt, tier)

    async def _analyze_pdf_direct(
        self,
        pdf_content: bytes,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """直接分析 PDF（不分块）"""
        import base64
        import anthropic

        pdf_base64 = base64.standard_b64encode(pdf_content).decode("utf-8")

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)

        messages = [
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": pdf_base64,
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt,
                    }
                ],
            }
        ]

        response = client.messages.create(
            model=model,
            max_tokens=32768,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=messages,
        )

        return response.content[0].text if response.content else ""

    async def _analyze_pdf_chunked(
        self,
        pdf_path: Path,
        prompt: str,
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """分块分析大 PDF 文件"""
        import fitz  # PyMuPDF

        doc = fitz.open(pdf_path)
        total_pages = len(doc)

        # 按页分组，每组不超过 CHUNK_SIZE
        chunks = []
        current_chunk_pages = []
        current_chunk_size = 0

        for page_num in range(total_pages):
            page = doc[page_num]
            # 估算页面大小（文本+图像）
            page_text = page.get_text()
            page_size = len(page_text.encode('utf-8')) + 50000  # 额外预留图像空间

            if current_chunk_size + page_size > CHUNK_SIZE_BYTES and current_chunk_pages:
                chunks.append(current_chunk_pages)
                current_chunk_pages = []
                current_chunk_size = 0

            current_chunk_pages.append(page_num)
            current_chunk_size += page_size

        if current_chunk_pages:
            chunks.append(current_chunk_pages)

        doc.close()

        # 分块处理
        chunk_results = []
        for i, page_nums in enumerate(chunks):
            chunk_pdf = self._extract_pdf_pages(pdf_path, page_nums)
            chunk_prompt = f"[第 {i+1}/{len(chunks)} 部分，页码 {page_nums[0]+1}-{page_nums[-1]+1}]\n\n{prompt}"

            result = await self._analyze_pdf_direct(chunk_pdf, chunk_prompt, system_prompt, tier)
            chunk_results.append(f"## 第 {i+1} 部分（页 {page_nums[0]+1}-{page_nums[-1]+1}）\n\n{result}")

        # 合并结果
        if len(chunk_results) == 1:
            return chunk_results[0]

        combined = "\n\n---\n\n".join(chunk_results)

        # 生成综合摘要
        summary_prompt = f"""以下是对一篇论文分块分析的结果，请综合这些分析，给出完整的总结：

{combined}

请基于以上分块分析，给出完整、连贯的论文分析。"""

        return await self.generate(summary_prompt, system_prompt, tier)

    def _extract_pdf_pages(self, pdf_path: Path, page_nums: list[int]) -> bytes:
        """提取 PDF 指定页面"""
        import fitz
        import io

        src_doc = fitz.open(pdf_path)
        new_doc = fitz.open()

        for page_num in page_nums:
            new_doc.insert_pdf(src_doc, from_page=page_num, to_page=page_num)

        output = io.BytesIO()
        new_doc.save(output)
        result = output.getvalue()

        new_doc.close()
        src_doc.close()

        return result

    async def analyze_image(
        self,
        image_path: Path,
        prompt: str,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """分析图像"""
        if not image_path.exists():
            return f"Error: Image not found: {image_path}"

        if self.use_cli:
            # CLI 模式：让 Claude 读取图像文件
            return await self._call_cli_with_file(image_path, prompt)

        # SDK 模式
        import base64
        import anthropic

        # 读取图像并转换为 base64
        image_content = image_path.read_bytes()
        image_base64 = base64.standard_b64encode(image_content).decode("utf-8")

        # 确定媒体类型
        suffix = image_path.suffix.lower()
        media_type_map = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".gif": "image/gif",
            ".webp": "image/webp",
        }
        media_type = media_type_map.get(suffix, "image/png")

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)

        response = client.messages.create(
            model=model,
            max_tokens=4096,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_base64,
                        },
                    },
                    {"type": "text", "text": prompt}
                ],
            }],
        )

        return response.content[0].text if response.content else ""

    async def chat(
        self,
        messages: list[dict[str, str]],
        system_prompt: str | None = None,
        tier: ModelTier = ModelTier.SONNET,
    ) -> str:
        """多轮对话"""
        if self.use_cli:
            # CLI 模式：将消息历史拼接为单个 prompt
            conversation = []
            for msg in messages:
                role = msg.get("role", "user")
                content = msg.get("content", "")
                if role == "user":
                    conversation.append(f"User: {content}")
                else:
                    conversation.append(f"Assistant: {content}")

            prompt = "\n\n".join(conversation) + "\n\nAssistant:"
            return await self._call_cli(prompt, system_prompt)

        # SDK 模式
        import anthropic

        client = anthropic.Anthropic()
        model = self._get_model_name(tier)

        # 转换消息格式
        api_messages = []
        for msg in messages:
            role = msg.get("role", "user")
            if role not in ["user", "assistant"]:
                role = "user"
            api_messages.append({
                "role": role,
                "content": msg.get("content", "")
            })

        response = client.messages.create(
            model=model,
            max_tokens=8192,
            system=system_prompt or self.settings.llm.default_system_prompt,
            messages=api_messages,
        )

        return response.content[0].text if response.content else ""


# Prompt templates
ANALYSIS_PROMPTS = {
    "quick_summary": """请快速总结这篇论文的核心内容（200字以内）：
1. 解决什么问题
2. 用什么方法
3. 取得什么效果
4. 主要创新点""",

    "detailed_analysis": """请对这篇论文进行详细分析：

## 1. 概述
- 一句话总结
- 研究领域

## 2. 问题与动机
- 要解决什么问题？
- 现有方法的不足？

## 3. 方法
- 核心方法是什么？
- 关键创新点（列举3-5点）

## 4. 实验
- 数据集
- 基线方法
- 主要结果

## 5. 评价
- 优点
- 不足
- 推荐级别：必读/推荐/可选/跳过""",

    "critical_review": """请以审稿人视角批判性评估这篇论文：

1. 假设是否合理？
2. 实验设计是否严谨？
   - 基线选择公平吗？
   - 有统计显著性测试吗？
3. 结论是否过度声称？
4. 可复现性如何？
5. 主要weakness是什么？

请给出置信度评分（0-1）""",

    "figure_analysis": """请分析这张论文图表：

1. 图表类型（架构图/结果图/对比图等）
2. 主要展示什么内容？
3. 关键发现是什么？
4. 图表质量评价""",
}


# Global instance
_llm_service: LLMService | None = None
_llm_lock = threading.Lock()


def get_llm_service() -> LLMService:
    """获取 LLM 服务单例"""
    global _llm_service
    if _llm_service is None:
        with _llm_lock:
            if _llm_service is None:
                _llm_service = LLMService()
    return _llm_service

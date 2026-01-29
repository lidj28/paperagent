# LLM 适配器层

统一的 LLM API 适配层，支持多个服务商：

- **OpenAI Chat** (GPT-3.5, GPT-4, GPT-4o)
- **OpenAI Responses** (o1, o3 推理模型)
- **Anthropic Messages** (Claude 3/4 系列)
- **Google Gemini** (Gemini Pro, Flash)

## 快速开始

```python
from src.services.llm_adapters import (
    OpenAIChatAdapter,
    AnthropicAdapter,
    GeminiAdapter,
    CompletionRequest,
    create_message,
    create_adapter,
    AdapterType,
)

# 方式 1：直接创建适配器
adapter = OpenAIChatAdapter(
    api_key="sk-xxx",
    base_url="https://api.openai.com/v1",  # 可选
    default_model="gpt-4o"                 # 可选
)

# 方式 2：使用工厂函数
adapter = create_adapter(
    AdapterType.ANTHROPIC,
    api_key="sk-ant-xxx",
    default_model="claude-sonnet-4-20250514"
)

# 测试连接
result = await adapter.test_connection()
if result.success:
    print(f"已连接! 可用模型: {[m.id for m in result.models]}")
else:
    print(f"连接失败: {result.error}")

# 文本生成
response = await adapter.complete(CompletionRequest(
    messages=[create_message("user", "Hello!")],
    max_tokens=100,
    temperature=0.7,
))
print(response.text)
print(f"Token 使用: {response.usage.total_tokens}")

# 流式生成
async for chunk in adapter.stream(request):
    print(chunk.text, end="", flush=True)
    if chunk.is_final:
        print(f"\n总 token: {chunk.usage.total_tokens}")

# 使用完毕后关闭
await adapter.close()
```

## 工具调用

```python
from src.services.llm_adapters import create_tool_definition

# 定义工具
weather_tool = create_tool_definition(
    name="get_weather",
    description="获取指定城市的天气",
    parameters={
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "城市名"},
        },
        "required": ["city"]
    }
)

# 调用
response = await adapter.complete(CompletionRequest(
    messages=[create_message("user", "北京天气怎么样？")],
    tools=[weather_tool],
    tool_choice="auto",  # auto, none, required
))

# 处理工具调用
if response.tool_calls:
    for tc in response.tool_calls:
        print(f"调用工具: {tc.name}")
        print(f"参数: {tc.arguments}")
```

## API Host 兼容

适配器会自动归一化 base_url：

```python
# 以下配置等效
OpenAIChatAdapter(api_key="...", base_url="https://api.example.com")
OpenAIChatAdapter(api_key="...", base_url="https://api.example.com/v1")
OpenAIChatAdapter(api_key="...", base_url="https://api.example.com/v1/")

# Anthropic 不需要 /v1
AnthropicAdapter(api_key="...", base_url="https://api.anthropic.com")
AnthropicAdapter(api_key="...", base_url="https://api.anthropic.com/v1")  # 会自动移除
```

## 错误处理

适配器会自动脱敏 API key：

```python
from src.services.llm_adapters import (
    AdapterError,
    AuthenticationError,
    RateLimitError,
    InvalidRequestError,
    ConnectionError,
)

try:
    response = await adapter.complete(request)
except AuthenticationError as e:
    # API key 已脱敏: "Invalid key: sk-***"
    print(f"认证失败: {e}")
except RateLimitError as e:
    print(f"限流: {e}, 重试间隔: {e.retry_after}秒")
except InvalidRequestError as e:
    print(f"请求参数错误: {e}")
except ConnectionError as e:
    print(f"连接失败: {e}")
except AdapterError as e:
    print(f"其他错误 ({e.status_code}): {e}")
```

## 统一数据结构

### CompletionRequest

```python
@dataclass
class CompletionRequest:
    messages: list[Message]           # 消息列表
    model: Optional[str]              # 模型（可选，覆盖默认）
    max_tokens: Optional[int]         # 最大输出 token
    temperature: Optional[float]      # 温度
    tools: Optional[list[ToolDefinition]]  # 工具定义
    tool_choice: Optional[str]        # auto, none, required
    stream: bool = False              # 是否流式
    extra: dict                       # 额外参数
```

### CompletionResponse

```python
@dataclass
class CompletionResponse:
    text: str                         # 生成文本
    usage: UsageInfo                  # token 使用
    tool_calls: list[ToolCall]        # 工具调用
    finish_reason: str                # 结束原因
    model: str                        # 使用的模型
```

### UsageInfo

```python
@dataclass
class UsageInfo:
    input_tokens: int
    output_tokens: int
    total_tokens: int
```

## 测试

```bash
# 运行所有测试
python -m pytest tests/test_llm_adapters_core.py -q

# 运行指定测试
python -m pytest tests/test_llm_adapters_core.py::TestOpenAIChatAdapter -v
```

## 文件结构

```
src/services/llm_adapters/
├── __init__.py          # 导出、工厂函数
├── base.py              # 基类、数据结构、错误类
├── openai_chat.py       # OpenAI Chat/Completions 适配器
├── openai_responses.py  # OpenAI Responses 适配器
├── anthropic.py         # Anthropic Messages 适配器
└── gemini.py            # Google Gemini 适配器
```

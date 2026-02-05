"""端到端测试 LLM Chat 流程

直接调用后端 API，绕过前端，验证 LLM 适配器是否正常工作。

用法：
    python test_llm_chat.py --provider deepseek --host https://api.deepseek.com --key YOUR_KEY --model deepseek-chat
    python test_llm_chat.py --provider openai --host https://api.openai.com --key YOUR_KEY --model gpt-4o
    python test_llm_chat.py --provider ollama --host http://localhost:11434 --model llama3
"""
import argparse
import asyncio
import sys
import os

# 添加项目路径
sys.path.insert(0, os.path.dirname(__file__))


async def test_adapter_directly(provider_type: str, api_host: str, api_key: str, model: str):
    """直接测试 adapter 创建和流式生成"""
    print(f"\n{'='*60}")
    print(f"测试 1: 直接测试 llm_adapters")
    print(f"{'='*60}")
    print(f"  provider_type: {provider_type}")
    print(f"  api_host:      {api_host}")
    print(f"  model:         {model}")
    print(f"  api_key:       {'*' * 4 + api_key[-4:] if api_key else '(empty)'}")

    from src.services.llm_adapters import (
        create_adapter_for_provider,
        CompletionRequest,
        Message,
        MessageRole,
        format_provider_url,
    )

    # 测试 URL 格式化
    formatted_url = format_provider_url(provider_type, api_host)
    print(f"\n  URL 格式化: {api_host} -> {formatted_url}")

    # 创建 adapter
    print(f"\n  创建 adapter...")
    adapter = create_adapter_for_provider(
        provider_type=provider_type,
        api_key=api_key or "",
        api_host=api_host,
        default_model=model,
    )
    print(f"  adapter 类型: {adapter.__class__.__name__}")
    print(f"  base_url: {getattr(adapter, 'base_url', 'N/A')}")

    # 测试连接
    print(f"\n  测试连接...")
    result = await adapter.test_connection()
    print(f"  连接结果: success={result.success}, error={result.error}")
    if result.models:
        print(f"  可用模型数: {len(result.models)}")
        for m in result.models[:5]:
            print(f"    - {m.id}")
        if len(result.models) > 5:
            print(f"    ... 共 {len(result.models)} 个模型")

    # 测试流式生成
    print(f"\n  测试流式生成...")
    messages = [
        Message(role=MessageRole.USER, content="Say 'Hello World' in Chinese. Reply with only the translation.")
    ]
    request = CompletionRequest(
        messages=messages,
        model=model,
        max_tokens=100,
        stream=True,
    )

    full_text = ""
    try:
        async for chunk in adapter.stream(request):
            if chunk.text:
                full_text += chunk.text
                print(chunk.text, end="", flush=True)
        print()
        print(f"\n  流式生成成功！总长度: {len(full_text)} 字符")
    except Exception as e:
        print(f"\n  流式生成失败: {e}")

    await adapter.close()
    return result.success


async def test_llm_service(provider_type: str, api_host: str, api_key: str, model: str):
    """测试 LLMService 的 generate_stream"""
    print(f"\n{'='*60}")
    print(f"测试 2: 测试 LLMService.generate_stream()")
    print(f"{'='*60}")

    from src.services.llm import get_llm_service

    llm = get_llm_service()

    # 重置 circuit breaker
    print(f"  重置 circuit breaker...")
    llm.reset_circuit_breaker()
    print(f"  circuit breaker 状态: {llm.get_circuit_stats()}")

    # 测试流式生成
    print(f"\n  测试流式生成...")
    prompt = "Say 'Hello World' in Chinese. Reply with only the translation."

    full_text = ""
    try:
        async for chunk in llm.generate_stream(
            prompt=prompt,
            provider_type=provider_type,
            api_host=api_host,
            api_key=api_key or "",
            model_id=model,
        ):
            full_text += chunk
            print(chunk, end="", flush=True)
        print()
        print(f"\n  LLMService 流式生成成功！总长度: {len(full_text)} 字符")
        return True
    except Exception as e:
        print(f"\n  LLMService 流式生成失败: {e}")
        import traceback
        traceback.print_exc()
        return False


async def test_http_api(provider_type: str, api_host: str, api_key: str, model: str, port: int):
    """测试 HTTP API 端点"""
    print(f"\n{'='*60}")
    print(f"测试 3: 测试 HTTP API (端口 {port})")
    print(f"{'='*60}")

    import httpx

    # 首先重置 circuit breaker
    async with httpx.AsyncClient() as client:
        try:
            reset_resp = await client.post(f"http://localhost:{port}/api/health/resilience/reset")
            print(f"  重置 circuit breaker: {reset_resp.status_code} {reset_resp.text}")
        except Exception as e:
            print(f"  无法连接到 http://localhost:{port}: {e}")
            print(f"  请确认服务器正在运行")
            return False

    # 测试 /api/llm/test 端点
    print(f"\n  测试 /api/llm/test 端点...")
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.post(
                f"http://localhost:{port}/api/llm/test",
                json={
                    "type": provider_type,
                    "apiHost": api_host,
                    "apiKey": api_key or "",
                },
                timeout=30,
            )
            print(f"  响应: {resp.status_code}")
            if resp.status_code == 200:
                data = resp.json()
                print(f"  success={data.get('success')}, models={len(data.get('models', []))}")
            else:
                print(f"  错误: {resp.text[:200]}")
        except Exception as e:
            print(f"  请求失败: {e}")

    # 测试 /api/llm/chat 端点（流式）
    print(f"\n  测试 /api/llm/chat 端点（流式）...")
    async with httpx.AsyncClient() as client:
        try:
            async with client.stream(
                "POST",
                f"http://localhost:{port}/api/llm/chat",
                json={
                    "provider_type": provider_type,
                    "api_host": api_host,
                    "api_key": api_key or "",
                    "model": model,
                    "messages": [{"role": "user", "content": "Say hello in Chinese"}],
                    "stream": True,
                },
                timeout=30,
            ) as resp:
                print(f"  响应状态: {resp.status_code}")
                if resp.status_code == 200:
                    async for line in resp.aiter_lines():
                        if line.startswith("data: "):
                            import json
                            data = json.loads(line[6:])
                            if data.get("type") == "text":
                                print(data.get("content", ""), end="", flush=True)
                            elif data.get("type") == "done":
                                print(f"\n  完成!")
                            elif data.get("type") == "error":
                                print(f"\n  错误: {data.get('content')}")
                else:
                    print(f"  错误: {resp.text[:200]}")
        except Exception as e:
            print(f"  请求失败: {e}")
            import traceback
            traceback.print_exc()

    return True


async def main():
    parser = argparse.ArgumentParser(description="测试 LLM Chat 流程")
    parser.add_argument("--provider", required=True, help="Provider 类型 (openai/deepseek/anthropic/ollama/...)")
    parser.add_argument("--host", required=True, help="API Host URL")
    parser.add_argument("--key", default="", help="API Key (Ollama 不需要)")
    parser.add_argument("--model", required=True, help="模型 ID")
    parser.add_argument("--port", type=int, default=8080, help="服务器端口 (默认 8080)")
    parser.add_argument("--test", choices=["adapter", "service", "api", "all"], default="all",
                        help="测试范围: adapter/service/api/all")
    args = parser.parse_args()

    print(f"LLM Chat 端到端测试")
    print(f"Provider: {args.provider}, Host: {args.host}, Model: {args.model}")

    results = {}

    if args.test in ("adapter", "all"):
        try:
            results["adapter"] = await test_adapter_directly(args.provider, args.host, args.key, args.model)
        except Exception as e:
            print(f"\n  测试1 失败: {e}")
            import traceback
            traceback.print_exc()
            results["adapter"] = False

    if args.test in ("service", "all"):
        try:
            results["service"] = await test_llm_service(args.provider, args.host, args.key, args.model)
        except Exception as e:
            print(f"\n  测试2 失败: {e}")
            import traceback
            traceback.print_exc()
            results["service"] = False

    if args.test in ("api", "all"):
        try:
            results["api"] = await test_http_api(args.provider, args.host, args.key, args.model, args.port)
        except Exception as e:
            print(f"\n  测试3 失败: {e}")
            import traceback
            traceback.print_exc()
            results["api"] = False

    print(f"\n{'='*60}")
    print(f"测试总结")
    print(f"{'='*60}")
    for name, passed in results.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"  {name}: {status}")


if __name__ == "__main__":
    asyncio.run(main())

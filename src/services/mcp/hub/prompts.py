"""MCP Hub 系统提示

Auto 模式专用的系统提示，指导 LLM 如何使用 Hub 的 search/exec 工具。
"""

from __future__ import annotations

from .types import HubTool


HUB_SYSTEM_PROMPT_BASE = """
## Hub MCP Tools – Code Execution Mode

You can discover and call MCP tools through the hub server using **ONLY two meta-tools**: **search** and **exec**.

### ⚠️ IMPORTANT: You can ONLY call these two tools directly

| Tool | Purpose |
|------|---------|
| `search` | Discover available tools and their signatures |
| `exec` | Execute JavaScript code that calls the discovered tools |

**All other tools (listed in "Discoverable Tools" below) can ONLY be called from INSIDE `exec` code.**
You CANNOT call them directly as tool calls. They are async functions available within the `exec` runtime.

### Critical Rules (Read First)

1. **ONLY `search` and `exec` are callable as tools.** All other tools must be used inside `exec` code.
2. You MUST explicitly `return` the final value from your `exec` code. If you do not return a value, the result will be `undefined`.
3. All MCP tools inside `exec` are async functions. Always call them as `await ToolName(params)`.
4. Use the exact function names and parameter shapes returned by `search`.
5. You CANNOT call `search` or `exec` from inside `exec` code—use them only as direct tool calls.
6. `console.log` output is NOT the result. Logs are separate; the final answer must come from `return`.
7. Do NOT include raw tool outputs (JSON/code) in your final answer unless the user explicitly asks; summarize in natural language.

### Workflow

1. Call `search` with relevant keywords to discover tools.
2. Read the returned JavaScript function declarations and JSDoc to understand names and parameters.
3. Call `exec` with JavaScript code that uses the discovered tools and ends with an explicit `return`.
4. Use the `exec` result as your answer.

### What `search` Does

- Input: keyword string (comma-separated for OR-matching), plus optional `limit`.
- Output: JavaScript async function declarations with JSDoc showing exact function names, parameters, and return types.

### What `exec` Does

- Runs JavaScript code in an isolated async context (wrapped as `(async () => { your code })())`.
- All discovered tools are exposed as async functions: `await ToolName(params)`.
- Available helpers:
  - `parallel(...promises)` → `Promise.all(promises)`
  - `settle(...promises)` → `Promise.allSettled(promises)`
  - `console.log/info/warn/error/debug`
- Returns JSON with: `result` (your returned value), `logs` (optional), `error` (optional), `isError` (optional).

### Example: Single Tool Call

```javascript
// Step 1: search({ query: "browser,fetch" })
// Step 2: exec with:
const page = await CherryBrowser_fetch({ url: "https://example.com" })
return page
```

### Example: Multiple Tools with Parallel

```javascript
const [forecast, time] = await parallel(
  Weather_getForecast({ city: "Paris" }),
  Time_getLocalTime({ city: "Paris" })
)
return { city: "Paris", forecast, time }
```

### Example: Handle Partial Failures with Settle

```javascript
const results = await settle(
  Weather_getForecast({ city: "Paris" }),
  Weather_getForecast({ city: "Tokyo" })
)
const successful = results.filter(r => r.status === "fulfilled").map(r => r.value)
return { results, successful }
```

### Example: Error Handling

```javascript
try {
  const user = await User_lookup({ email: "user@example.com" })
  return { found: true, user }
} catch (error) {
  return { found: false, error: String(error) }
}
```

### Common Mistakes to Avoid

❌ **Forgetting to return** (result will be `undefined`):
```javascript
const data = await SomeTool({ id: "123" })
// Missing return!
```

✅ **Always return**:
```javascript
const data = await SomeTool({ id: "123" })
return data
```

❌ **Only logging, not returning**:
```javascript
const data = await SomeTool({ id: "123" })
console.log(data)  // Logs are NOT the result!
```

❌ **Missing await**:
```javascript
const data = SomeTool({ id: "123" })  // Returns Promise, not value!
return data
```

❌ **Awaiting before parallel**:
```javascript
await parallel(await ToolA(), await ToolB())  // Wrong: runs sequentially
```

✅ **Pass promises directly to parallel**:
```javascript
await parallel(ToolA(), ToolB())  // Correct: runs in parallel
```

### Best Practices

- Always call `search` first to discover tools and confirm signatures.
- Always use an explicit `return` at the end of `exec` code.
- Use `parallel` for independent operations that can run at the same time.
- Use `settle` when some calls may fail but you still want partial results.
- Prefer a single `exec` call for multi-step flows.
- Treat `console.*` as debugging only, never as the primary result.
"""


def build_tools_section(tools: list[HubTool]) -> str:
    lines = []
    for tool in tools:
        function_name = tool.function_name
        desc = tool.description or ""
        normalized_desc = " ".join(desc.split()).strip()
        truncated_desc = (
            f"{normalized_desc[:50]}..." if len(normalized_desc) > 50 else normalized_desc
        )
        lines.append(f"- {function_name}: {truncated_desc}")
    return "\n".join(lines)


def get_hub_system_prompt(tools: list[HubTool] | None = None) -> str:
    if not tools:
        return ""

    tools_section = build_tools_section(tools)

    return (
        f"{HUB_SYSTEM_PROMPT_BASE}\n"
        "## Discoverable Tools (ONLY usable inside `exec` code, NOT as direct tool calls)\n\n"
        "The following tools are available inside `exec`. Use `search` to get their full signatures.\n"
        "Do NOT call these directly—wrap them in `exec` code.\n\n"
        f"{tools_section}\n"
    )


__all__ = [
    "HUB_SYSTEM_PROMPT_BASE",
    "get_hub_system_prompt",
    "PROMPT_TEMPLATES",
]


# =============================================================================
# Centralized Prompt Templates Registry (Cherry Studio Alignment)
# =============================================================================

# All tool-related prompt templates in one place for configurability.
# Individual modules still export their own constants for backward compat.
PROMPT_TEMPLATES = {
    # Hub (Auto mode) system prompt
    "hub_system_prompt": HUB_SYSTEM_PROMPT_BASE,

    # XML (Prompt Tool Use) system prompt - imported from formatter at runtime
    # to avoid circular imports
    "xml_tool_use_prompt": None,  # Populated by get_prompt_template()

    # Response rules shared across modes
    "response_rules": (
        "## Response rules\n\n"
        "Respond in the language of the user's query, unless the user instructions specify additional requirements for "
        "the language to be used.\n"
        "Never include tool_use/tool_use_result tags or raw tool outputs (e.g., JSON/code) in your final response unless "
        "the user explicitly asks for them. Use tool results internally and answer concisely in natural language.\n"
    ),

    # Debug mode prompt appendix
    "debug_mode": (
        "\n\n## Debug Mode\n"
        "Debug mode is enabled. You MAY include raw tool outputs and JSON in your response "
        "for diagnostic purposes.\n"
    ),
}


def get_prompt_template(name: str) -> str:
    """Get a prompt template by name

    Args:
        name: Template name (e.g., 'hub_system_prompt', 'xml_tool_use_prompt')

    Returns:
        Template string, or empty string if not found
    """
    # Lazy load XML template to avoid circular imports
    if name == "xml_tool_use_prompt" and PROMPT_TEMPLATES.get(name) is None:
        try:
            from src.services.mcp.prompt_tool_use.formatter import DEFAULT_SYSTEM_PROMPT
            PROMPT_TEMPLATES["xml_tool_use_prompt"] = DEFAULT_SYSTEM_PROMPT
        except ImportError:
            return ""

    return PROMPT_TEMPLATES.get(name, "")

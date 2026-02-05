## 1. 开发注意事项
- cherry-studio 为客户端参考实现
- 修复 bug 以"达到预期功能"为准，不只是"跑通"
- 不允许只写架空/未接入的代码
- 一次只完成一个功能，确保可验收后再推进
- 不要使用端口8000，5173，那里跑着其它程序，目前项目前端端口5000，后端8100
- 你可以用 playwright mcp 调试
- 前端风格应该统一

## 2. MCP Hub Server

MCP Hub 是对齐 Cherry Studio 的核心功能，提供三种模式：

### 模式说明
| 模式 | 工具注入 | 系统提示 | 适用场景 |
|------|---------|---------|---------|
| **Auto** | Hub 工具 (search, exec) | Hub workflow 提示 | LLM 自主发现和调用工具 |
| **Manual** | 选中服务器的工具 | 无 | 用户指定特定工具集 |
| **Off** | 无 | 无 | 纯文本对话 |

### Hub 工具
- `search(query, limit)`: 通过关键词搜索所有活跃 MCP 服务器的工具，返回 JavaScript 函数声明
- `exec(code)`: 执行 JavaScript 代码调用工具，代码在 Node.js 沙箱中运行

### API 端点
- `GET /api/mcp/hub/tools` - 获取 Hub 工具定义
- `POST /api/mcp/hub/search` - 搜索工具
- `POST /api/mcp/hub/exec` - 执行代码
- `POST /api/mcp/hub/call` - 统一工具调用入口

### 代码位置
- Hub 模块: `src/services/mcp/hub/`
- Manager 集成: `src/services/mcp/manager.py`
- API 路由: `src/web/mcp_routes.py`
- PDF Chat 集成: `src/services/pdf_chat.py`
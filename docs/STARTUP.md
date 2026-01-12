# PaperAgent 启动指南

## 环境要求

| 组件 | 版本要求 |
|------|----------|
| Python | >= 3.10 |
| Node.js | >= 18.0 |
| Rust | >= 1.70 (仅 Tauri 桌面版) |

## 快速启动

### 方式一：仅后端 API

```bash
# 1. 安装 Python 依赖
pip install -e .

# 2. 设置环境变量
export ANTHROPIC_API_KEY="sk-ant-xxx"  # Linux/Mac
set ANTHROPIC_API_KEY=sk-ant-xxx       # Windows CMD
$env:ANTHROPIC_API_KEY="sk-ant-xxx"    # Windows PowerShell

# 3. 启动 FastAPI 服务
python -m uvicorn src.web.app:app --reload --host 0.0.0.0 --port 8000
```

API 文档: http://localhost:8000/docs

### 方式二：前端 + 后端 (开发模式)

**终端 1 - 后端:**
```bash
python -m uvicorn src.web.app:app --reload --port 8000
```

**终端 2 - 前端:**
```bash
cd src/web/frontend
npm install
npm run dev
```

访问: http://localhost:5173

### 方式三：Tauri 桌面客户端 (Windows)

```bash
# 1. 安装 Rust (如未安装)
# 访问 https://rustup.rs/ 下载安装

# 2. 安装前端依赖
cd src/web/frontend
npm install

# 3. 启动 Tauri 开发模式
cd ../../../src-tauri
cargo tauri dev
```

Tauri 会自动管理前端和后端的生命周期。

## 生产部署

### 构建前端

```bash
cd src/web/frontend
npm run build
```

输出目录: `src/web/frontend/dist/`

### 构建 Windows 安装包

```bash
cd src-tauri
cargo tauri build
```

输出位置:
- MSI 安装包: `src-tauri/target/release/bundle/msi/`
- NSIS 安装包: `src-tauri/target/release/bundle/nsis/`

### Docker 部署 (仅后端)

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY . .
RUN pip install -e .

EXPOSE 8000
CMD ["uvicorn", "src.web.app:app", "--host", "0.0.0.0", "--port", "8000"]
```

```bash
docker build -t paperagent .
docker run -p 8000:8000 -e ANTHROPIC_API_KEY=sk-ant-xxx paperagent
```

## 配置说明

### 环境变量

| 变量名 | 说明 | 默认值 |
|--------|------|--------|
| `ANTHROPIC_API_KEY` | Anthropic API 密钥 | - |
| `OPENAI_API_KEY` | OpenAI API 密钥 (可选) | - |
| `DATABASE_URL` | 数据库连接字符串 | `sqlite:///paperagent.db` |
| `LOG_LEVEL` | 日志级别 | `INFO` |

### Tauri 桌面版配置

桌面版通过设置界面配置:
- **LLM Provider**: Anthropic / OpenAI
- **模型选择**: Claude 3.5 Sonnet / GPT-4o 等
- **API Key**: 安全存储在 Windows 凭据管理器
- **推荐设置**: Top-N 数量、推荐阈值

## 常见问题

### Q: 前端无法连接后端?

确保后端运行在 `localhost:8000`，检查 CORS 配置。

### Q: Tauri 构建失败?

1. 确保已安装 Visual Studio Build Tools (Windows)
2. 运行 `rustup update` 更新 Rust

### Q: API Key 无效?

1. 检查环境变量是否正确设置
2. 桌面版检查设置页面的 API Key 状态

## 开发命令速查

```bash
# 运行测试
pytest tests/

# 运行集成测试
python tests/test_module_integration.py

# 类型检查
mypy src/

# 代码格式化
black src/ tests/
```

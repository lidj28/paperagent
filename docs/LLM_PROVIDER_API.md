# LLM Provider API Contract

> 后端 Provider 管理与调用链接口契约文档。

## 概述

Provider API 提供 LLM 提供商的 CRUD 操作、模型发现、可用性测试等功能。支持 OpenAI、Anthropic、Gemini 等多种 Provider 类型。

## 基础约定

### 响应格式

所有 API 响应使用统一 JSON 格式：

```json
{
  "success": true,
  "data": { ... },
  "error": null
}
```

错误响应：

```json
{
  "detail": "错误描述（已脱敏）"
}
```

### API Key 脱敏

- Provider 响应**永不返回** `apiKey` 字段
- 使用 `hasApiKey: boolean` 表示是否已配置 API Key
- 错误消息自动脱敏，移除敏感信息（API Key、Bearer Token 等）

---

## API 端点

### 1. 列出所有 Provider

```
GET /api/providers
```

**响应**：

```json
{
  "providers": [
    {
      "id": "abc12345",
      "name": "OpenAI",
      "type": "openai",
      "apiHost": "https://api.openai.com/v1",
      "hasApiKey": true,
      "enabled": true,
      "defaultModel": "gpt-4o",
      "models": [...],
      "createdAt": "2025-01-29T12:00:00",
      "updatedAt": "2025-01-29T12:00:00"
    }
  ],
  "defaultProvider": "abc12345"
}
```

### 2. 创建 Provider

```
POST /api/providers
```

**请求体**：

```json
{
  "name": "OpenAI",
  "type": "openai",
  "apiHost": "https://api.openai.com/v1",
  "apiKey": "sk-...",
  "enabled": true,
  "defaultModel": "gpt-4o"
}
```

**Provider 类型** (`type`)：
- `openai` - OpenAI Chat/Completions
- `openai-response` - OpenAI Responses API
- `anthropic` - Anthropic Claude
- `gemini` - Google Gemini
- `openai-image` - OpenAI Images
- `jina-rerank` - Jina Rerank

**响应**：

```json
{
  "provider": {
    "id": "abc12345",
    "name": "OpenAI",
    "type": "openai",
    "hasApiKey": true,
    ...
  }
}
```

### 3. 获取单个 Provider

```
GET /api/providers/{provider_id}
```

**响应**：

```json
{
  "provider": { ... }
}
```

**错误**：
- `404` - Provider not found

### 4. 更新 Provider

```
PUT /api/providers/{provider_id}
```

**请求体**（所有字段可选）：

```json
{
  "name": "新名称",
  "apiHost": "新地址",
  "apiKey": "新密钥",
  "enabled": false,
  "defaultModel": "gpt-4o-mini"
}
```

### 5. 删除 Provider

```
DELETE /api/providers/{provider_id}
```

**响应**：

```json
{
  "success": true
}
```

### 6. 刷新模型列表

```
POST /api/providers/{provider_id}/models/refresh
```

从 Provider API 拉取最新模型列表。

**响应**：

```json
{
  "models": [
    {
      "id": "gpt-4o",
      "name": "GPT-4o",
      "endpointType": "openai",
      "contextLength": 0,
      "capabilities": {
        "text": true,
        "stream": true,
        "vision": false
      }
    }
  ]
}
```

### 7. 获取模型列表

```
GET /api/providers/{provider_id}/models
```

返回已缓存的模型列表（不发起网络请求）。

### 8. 测试 Provider

```
POST /api/providers/{provider_id}/test
```

测试 Provider 可用性（实际调用模型列表 API）。

**成功响应**：

```json
{
  "success": true,
  "models": [...]
}
```

**失败响应** (`400`)：

```json
{
  "detail": "Client error '401 Unauthorized' for url 'https://...?key=***'"
}
```

> 注意：错误消息中的 API Key 会被自动脱敏为 `***`。

**错误**：
- `404` - Provider not found（当 provider_id 不存在时）
- `400` - 测试失败（网络错误、认证失败等）

### 9. 获取默认 Provider

```
GET /api/providers/default
```

**响应**：

```json
{
  "defaultProvider": "abc12345",
  "provider": { ... }
}
```

### 10. 设置默认 Provider

```
PUT /api/providers/default?providerId={provider_id}
```

**响应**：

```json
{
  "success": true,
  "defaultProvider": "abc12345"
}
```

---

## 错误脱敏

所有返回给客户端的错误消息会自动脱敏，移除以下敏感信息：

| 模式 | 替换为 |
|------|--------|
| `key=AIza...` (Gemini URL 参数) | `key=***` |
| `Bearer sk-...` | `Bearer ***` |
| `sk-abcdef...` (OpenAI Key) | `sk-***` |
| `sk-ant-...` (Anthropic Key) | `sk-ant-***` |
| `api_key=...` | `api_key=***` |

---

## 路由策略

调用链根据以下条件选择适配器：

1. **Provider Type** - 决定 API 端点格式
2. **Model Endpoint Type** - 模型的 `endpointType` 字段
3. **Capabilities** - 模型支持的能力 (`text`, `stream`, `vision`)

### 能力标记

```json
{
  "capabilities": {
    "text": true,    // 文本生成
    "stream": true,  // 流式输出
    "vision": false  // 图像理解
  }
}
```

### 特殊能力

- **OpenAI Images** (`openai-image`): `text=false, vision=true`
- **Jina Rerank** (`jina-rerank`): `text=false, stream=false, vision=false`

---

## 默认 Provider 行为

1. 创建第一个 Provider 时自动设为默认
2. 删除默认 Provider 后，`defaultProvider` 变为 `null`
3. 可通过 `PUT /api/providers/default` 手动设置
4. `GET /api/providers` 响应中包含 `defaultProvider` 字段

---

## 测试命令

```bash
python -m pytest tests/test_providers_api.py -v
```

验收测试：
- `/api/providers/{id}/test` 不存在返回 `404`
- Gemini 401 错误不泄露 API Key
- `defaultProvider` 行为与存储一致

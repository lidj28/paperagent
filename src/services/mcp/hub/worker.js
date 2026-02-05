/**
 * MCP Hub Worker - Node.js 子进程执行 JavaScript 代码
 *
 * 通过 stdin/stdout 与 Python 父进程进行 JSON-line 通信。
 *
 * 消息协议：
 * - Python → Node: { type: 'exec', code: string, tools: [{functionName}] }
 * - Node → Python: { type: 'log', entry: string }
 * - Node → Python: { type: 'callTool', requestId, functionName, params }
 * - Python → Node: { type: 'toolResult', requestId, result }
 * - Python → Node: { type: 'toolError', requestId, error }
 * - Node → Python: { type: 'progress', progress: 0-1, message?: string, stage?: string }
 * - Node → Python: { type: 'result', result, logs? }
 * - Node → Python: { type: 'error', error, logs? }
 */

const readline = require('readline');
const crypto = require('crypto');

const MAX_LOGS = 1000;
const logs = [];
const pendingCalls = new Map();
let isExecuting = false;

// 创建 readline 接口读取 stdin
const rl = readline.createInterface({
  input: process.stdin,
  output: process.stdout,
  terminal: false
});

/**
 * 将值转换为字符串（用于日志）
 */
const stringify = (value) => {
  if (value === undefined) return 'undefined';
  if (value === null) return 'null';
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (value instanceof Error) return value.message;

  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
};

/**
 * 发送消息到父进程
 */
const send = (msg) => {
  console.log(JSON.stringify(msg));
};

/**
 * 记录日志并发送到父进程
 */
const pushLog = (level, args) => {
  if (logs.length >= MAX_LOGS) return;

  const message = args.map(arg => stringify(arg)).join(' ');
  const entry = `[${level}] ${message}`;
  logs.push(entry);
  send({ type: 'log', entry });
};

/**
 * 捕获的 console 对象
 */
const capturedConsole = {
  log: (...args) => pushLog('log', args),
  warn: (...args) => pushLog('warn', args),
  error: (...args) => pushLog('error', args),
  info: (...args) => pushLog('info', args),
  debug: (...args) => pushLog('debug', args)
};

/**
 * 调用 MCP 工具（通过 IPC 桥接到 Python）
 */
const callTool = (functionName, params) =>
  new Promise((resolve, reject) => {
    const requestId = crypto.randomUUID();
    pendingCalls.set(requestId, { resolve, reject });
    send({ type: 'callTool', requestId, functionName, params: params || {} });
  });

/**
 * 报告执行进度
 * @param {number} progress - 进度值 0-1
 * @param {string} [message] - 进度描述
 * @param {string} [stage] - 当前阶段名称
 */
const reportProgress = (progress, message, stage) => {
  // 确保 progress 在 0-1 范围内
  const normalizedProgress = Math.max(0, Math.min(1, progress));
  send({
    type: 'progress',
    progress: normalizedProgress,
    message: message || undefined,
    stage: stage || undefined,
  });
};

/**
 * 构建执行上下文
 */
const buildContext = (tools) => {
  const context = {
    __callTool: callTool,
    parallel: (...promises) => Promise.all(promises),
    settle: (...promises) => Promise.allSettled(promises),
    console: capturedConsole,
    reportProgress,
  };

  // 为每个工具创建函数
  for (const tool of tools) {
    context[tool.functionName] = (params) => callTool(tool.functionName, params);
  }

  return context;
};

/**
 * 执行用户代码
 */
const runCode = async (code, context) => {
  const contextKeys = Object.keys(context);
  const contextValues = contextKeys.map(k => context[k]);

  // 将代码包装在 async IIFE 中
  const wrappedCode = `return (async () => { ${code} })()`;

  // 创建函数并执行
  const fn = new Function(...contextKeys, wrappedCode);
  return await fn(...contextValues);
};

/**
 * 处理执行请求
 */
const handleExec = async (code, tools) => {
  if (isExecuting) return;
  isExecuting = true;

  try {
    const context = buildContext(tools);
    const result = await runCode(code, context);
    send({
      type: 'result',
      result,
      logs: logs.length > 0 ? logs : undefined
    });
  } catch (error) {
    send({
      type: 'error',
      error: error instanceof Error ? error.message : String(error),
      logs: logs.length > 0 ? logs : undefined
    });
  } finally {
    pendingCalls.clear();
    process.exit(0);
  }
};

/**
 * 处理工具调用结果
 */
const handleToolResult = (message) => {
  const pending = pendingCalls.get(message.requestId);
  if (!pending) return;

  pendingCalls.delete(message.requestId);
  pending.resolve(message.result);
};

/**
 * 处理工具调用错误
 */
const handleToolError = (message) => {
  const pending = pendingCalls.get(message.requestId);
  if (!pending) return;

  pendingCalls.delete(message.requestId);
  pending.reject(new Error(message.error));
};

// 监听来自 Python 的消息
rl.on('line', (line) => {
  try {
    const msg = JSON.parse(line);

    switch (msg.type) {
      case 'exec':
        handleExec(msg.code, msg.tools || []);
        break;
      case 'toolResult':
        handleToolResult(msg);
        break;
      case 'toolError':
        handleToolError(msg);
        break;
      default:
        break;
    }
  } catch (e) {
    // 忽略 JSON 解析错误
  }
});

// 处理未捕获的异常
process.on('uncaughtException', (error) => {
  send({
    type: 'error',
    error: `Uncaught exception: ${error.message}`,
    logs: logs.length > 0 ? logs : undefined
  });
  process.exit(1);
});

process.on('unhandledRejection', (reason) => {
  send({
    type: 'error',
    error: `Unhandled rejection: ${reason}`,
    logs: logs.length > 0 ? logs : undefined
  });
  process.exit(1);
});

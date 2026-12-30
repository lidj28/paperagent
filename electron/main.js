/**
 * PaperAgent Desktop - Electron 主进程
 *
 * 职责：
 * 1. spawn Python FastAPI 后端（--port 0 自动选空闲端口）
 * 2. 解析后端 stdout 的 PAPERAGENT_URL= 标记获取实际地址
 * 3. 打开 BrowserWindow 加载后端同源托管的前端
 * 4. 退出时杀干净后端进程树
 *
 * 环境变量：
 * - PAPERAGENT_PYTHON: python 可执行文件路径（默认 "python"，
 *   配合 start-desktop.bat 里 conda activate paperagent 使用）
 * - ELECTRON_START_URL: 覆盖窗口加载地址（前端热更调试时指向 vite dev server，
 *   后端仍正常拉起提供 API）
 */
const { app, BrowserWindow, dialog } = require('electron')
const { spawn, spawnSync } = require('child_process')
const fs = require('fs')
const path = require('path')
const readline = require('readline')

// 仓库根目录（开发模式：electron/ 的上一级）
const REPO_ROOT = path.resolve(__dirname, '..')
const BACKEND_READY_TIMEOUT_MS = 60_000

let mainWindow = null
let backendProc = null
let backendUrl = null
let quitting = false

// ==================== 单实例锁 ====================
const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore()
      mainWindow.focus()
    }
  })

  app.whenReady().then(startApp)
}

// ==================== 后端进程管理 ====================

function resolveBackendCommand() {
  /** 返回 { command, args, cwd }
   *
   * 打包模式：resources/backend/paperagent-backend.exe（PyInstaller onedir），
   *   cwd 指向 %APPDATA%/PaperAgent —— 后端的 data/ 目录是 cwd 相对路径，
   *   安装目录（Program Files）不可写，数据必须落用户目录。
   * 开发模式：conda python -m src.main web，cwd 为仓库根。
   */
  if (app.isPackaged) {
    const backendExe = path.join(process.resourcesPath, 'backend', 'paperagent-backend.exe')
    const dataHome = path.join(app.getPath('appData'), 'PaperAgent')
    fs.mkdirSync(dataHome, { recursive: true })
    return {
      command: backendExe,
      args: ['--port', '0'],
      cwd: dataHome,
    }
  }
  const python = process.env.PAPERAGENT_PYTHON || 'python'
  return {
    command: python,
    args: ['-m', 'src.main', 'web', '--port', '0'],
    cwd: REPO_ROOT,
  }
}

function spawnBackend() {
  const { command, args, cwd } = resolveBackendCommand()

  const proc = spawn(command, args, {
    cwd,
    env: { ...process.env, PYTHONUNBUFFERED: '1' },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  })

  // stdout 逐行解析：等 PAPERAGENT_URL= 标记；全部转发到控制台便于排查
  const rl = readline.createInterface({ input: proc.stdout })
  const urlPromise = new Promise((resolve, reject) => {
    const timer = setTimeout(
      () => reject(new Error(`后端启动超时（${BACKEND_READY_TIMEOUT_MS / 1000}s 内未就绪）`)),
      BACKEND_READY_TIMEOUT_MS
    )
    rl.on('line', (line) => {
      console.log(`[backend] ${line}`)
      const m = line.match(/^PAPERAGENT_URL=(\S+)/)
      if (m) {
        clearTimeout(timer)
        resolve(m[1])
      }
    })
    proc.on('exit', (code) => {
      clearTimeout(timer)
      reject(new Error(`后端进程提前退出 (code=${code})，请检查 conda 环境与依赖`))
    })
    proc.on('error', (err) => {
      clearTimeout(timer)
      reject(new Error(`无法启动后端: ${err.message}（command=${command}）`))
    })
  })

  proc.stderr.on('data', (chunk) => {
    process.stderr.write(`[backend:err] ${chunk}`)
  })

  // 后端自行退出（崩溃）后清空引用：否则退出时 taskkill 会拿着
  // 已死 PID 强杀（Windows PID 复用会误伤无关进程树）
  proc.on('exit', () => {
    if (backendProc === proc) backendProc = null
  })

  return { proc, urlPromise }
}

function killBackend() {
  if (!backendProc || backendProc.killed) return
  try {
    if (process.platform === 'win32') {
      // Windows: 同步杀整棵进程树（python -> uvicorn -> MCP 子进程）。
      // 必须用 spawnSync：app 退出前异步 spawn 可能来不及执行。
      spawnSync('taskkill', ['/pid', String(backendProc.pid), '/T', '/F'], {
        windowsHide: true,
      })
    } else {
      backendProc.kill('SIGTERM')
    }
  } catch (err) {
    console.error('killBackend failed:', err)
  }
  backendProc = null
}

// ==================== 窗口 ====================

function createWindow(url) {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 900,
    minWidth: 1024,
    minHeight: 640,
    title: 'PaperAgent',
    backgroundColor: '#0d1117',
    autoHideMenuBar: true,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  mainWindow.loadURL(url)

  mainWindow.on('closed', () => {
    mainWindow = null
  })
}

// ==================== 启动流程 ====================

async function startApp() {
  try {
    const { proc, urlPromise } = spawnBackend()
    backendProc = proc
    backendUrl = await urlPromise
    console.log(`[electron] backend ready at ${backendUrl}`)

    // 前端热更调试：ELECTRON_START_URL 指向 vite dev server
    const startUrl = process.env.ELECTRON_START_URL || backendUrl
    createWindow(startUrl)
  } catch (err) {
    dialog.showErrorBox('PaperAgent 启动失败', String(err.message || err))
    app.quit()
  }
}

app.on('window-all-closed', () => {
  // Windows 关全部窗口即退出
  app.quit()
})

app.on('before-quit', () => {
  if (quitting) return
  quitting = true
  killBackend()
})

process.on('exit', killBackend)

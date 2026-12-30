@echo off
chcp 65001 >nul
REM PaperAgent Windows 桌面客户端一键启动
REM 依赖: conda paperagent 环境 + electron/node_modules (npm install)
REM 前端如未构建会先提示构建。

setlocal
cd /d "%~dp0"

REM VSCode/Electron 宿主终端会继承此变量，导致 Electron 以纯 Node 模式启动而黑屏报错
set ELECTRON_RUN_AS_NODE=

REM ---- 激活 conda 环境（powershell 不支持，须用 cmd）----
call conda activate paperagent
if errorlevel 1 (
    echo [ERROR] 无法激活 conda 环境 paperagent
    pause
    exit /b 1
)

REM ---- 检查前端构建产物 ----
if not exist "frontend\dist\index.html" (
    echo [WARN] frontend\dist 不存在，正在构建前端...
    pushd frontend
    call npm run build
    if errorlevel 1 (
        echo [ERROR] 前端构建失败，请手动执行: cd frontend ^&^& npm run build
        popd
        pause
        exit /b 1
    )
    popd
)

REM ---- 检查 electron 依赖 ----
if not exist "electron\node_modules\electron\dist\electron.exe" (
    echo [INFO] 安装 Electron 依赖...
    pushd electron
    call npm install
    if errorlevel 1 (
        echo [ERROR] npm install 失败
        popd
        pause
        exit /b 1
    )
    popd
)

REM ---- 启动客户端（Electron 会自动 spawn 后端并自动选端口）----
set "PAPERAGENT_PYTHON=%CONDA_PREFIX%\python.exe"
pushd electron
call npm start
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" (
    echo [ERROR] PaperAgent exited with code %rc%.
    pause
)
exit /b %rc%

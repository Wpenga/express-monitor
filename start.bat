@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title express-monitor 本地服务

rem ============================================================
rem  express-monitor 本地启动脚本（双击运行）
rem    start.bat          停掉旧服务并启动，自动打开浏览器
rem    start.bat build    先重新构建前端（npm run build）再启动
rem    start.bat dev      后端 8767 + Vite 前端热更新调试（http://127.0.0.1:5173）
rem  设置环境变量 EXPRESS_NO_BROWSER=1 可不自动打开浏览器
rem  注意：本文件为 GBK/ANSI 编码（中文 Windows cmd 直接可读），不要转成 UTF-8
rem ============================================================
set "MODE=%~1"
if "%MODE%"=="" set "MODE=run"
set "PYTHONUTF8=1"
set "PYTHONUNBUFFERED=1"

rem ---- 读取同目录 .env（若存在），例如 KUAIDI100_API_KEY=xxx ----
rem 已存在的系统/用户环境变量优先，.env 只补充未设置的项
if exist ".env" call :load_env
if defined KUAIDI100_API_KEY (
  echo [环境] 快递100 Key: 已配置
) else (
  echo [环境] 快递100 Key: 未设置环境变量（回退读取 kuaidi100-skill\config.json；也可在 .env 配置）
)

rem ---- 查找可用的 Python 3 ----
set "PY="
py -3 --version >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  python --version >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY (
  echo [错误] 未找到可用的 Python 3，请先安装 Python 3.10+ 并勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)
echo [环境] Python: %PY%

rem ---- 停止占用 8767 的旧服务（上次启动的进程）----
set "OLD="
for /f "tokens=5" %%a in ('%SystemRoot%\System32\netstat.exe -ano ^| %SystemRoot%\System32\findstr.exe ":8767" ^| %SystemRoot%\System32\findstr.exe "LISTENING"') do (
  if not "%%a"=="0" (
    echo [停止] 结束旧服务进程 PID %%a
    %SystemRoot%\System32\taskkill.exe /F /PID %%a >nul 2>&1
    set "OLD=1"
  )
)
if defined OLD %SystemRoot%\System32\timeout.exe /t 1 /nobreak >nul

if /i "%MODE%"=="build" (
  echo [构建] npm run build ...
  call npm run build
  if errorlevel 1 (
    echo [错误] 前端构建失败，请查看上面的报错。
    pause
    exit /b 1
  )
  echo [构建] 前端构建完成。
)

if /i "%MODE%"=="dev" goto :dev

if not exist "data" mkdir "data"
if not exist "dist\index.html" (
  echo [提示] 缺少 dist\index.html，管理端页面会提示未构建；可运行 start.bat build。
)
if not exist "data\config.json" (
  echo [提示] 缺少 data\config.json，将以示例配置启动；首次使用请先设置密码:
  echo        %PY% set_password.py 你的密码
)

rem ---- 等端口健康后自动打开浏览器（后台运行，不占窗口）----
if defined EXPRESS_NO_BROWSER goto :no_open
start "" /b "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "for($i=0;$i -lt 30;$i++){try{Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8767/api/health' -TimeoutSec 1 | Out-Null; Start-Process 'http://127.0.0.1:8767/#/overview'; break}catch{Start-Sleep -Milliseconds 400}}"
:no_open

echo [启动] http://127.0.0.1:8767/#/overview （按 Ctrl+C 或关闭窗口停止）
%PY% server.py
set "CODE=%ERRORLEVEL%"
echo.
echo [退出] 服务已结束，退出码 %CODE%
pause
exit /b %CODE%

:dev
echo [调试] 后端 8767 + Vite 5173，修改 web/ 源码会热更新
start "express-monitor 后端 (8767)" cmd /k "%PY% server.py"
%SystemRoot%\System32\timeout.exe /t 2 /nobreak >nul
if not defined EXPRESS_NO_BROWSER start "" "http://127.0.0.1:5173/#/overview"
call npm run dev
pause
exit /b %ERRORLEVEL%

rem ============================================================
rem  子过程：解析 .env（每行 KEY=VALUE，# 开头为注释；值可带引号）
rem ============================================================
:load_env
for /f "usebackq eol=# tokens=1,* delims==" %%a in (".env") do call :set_env "%%a" "%%b"
exit /b 0

:set_env
set "ENV_KEY=%~1"
set "ENV_VAL=%~2"
for /f "tokens=1" %%k in ("%ENV_KEY%") do set "ENV_KEY=%%k"
if "%ENV_KEY%"=="" exit /b 0
if "%ENV_VAL%"=="" exit /b 0
if not defined %ENV_KEY% set "%ENV_KEY%=%ENV_VAL%"
exit /b 0

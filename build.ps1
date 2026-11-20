# 打包脚本：dist\desktop.dist\青草.exe
#
# 关键点：必须先构建到 .tmp\nuitka-out，再把 desktop.dist 移动到 dist。
# 直接 --output-dir=dist 构建出来的 exe，运行时会在
#   webview.start() -> guilib.initialize() -> import_winforms() -> import clr
# 处报 "Failed to resolve Python.Runtime.Loader.Initialize"，
# 原生窗口起不来（pythonnet 的 .NET Framework 初始化在那种目录下失败）。
# 构建到临时目录再 move 过去就正常，同一个二进制、同样的参数。

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 关掉可能还挂着的旧进程，否则文件被占用会导致构建失败
Get-Process | Where-Object { $_.ProcessName -eq '青草' } | ForEach-Object { try { $_.Kill() } catch {} }
Start-Sleep -Seconds 2

# 备份用户数据：重建会整个替换 dist，不备份的话 chat.db 和 providers.json 会被删掉
$DataBackup = Join-Path $Root '.tmp\instance-backup'
Remove-Item $DataBackup -Recurse -Force -ErrorAction SilentlyContinue
$OldInstance = Join-Path $Root 'dist\desktop.dist\instance'
if (Test-Path $OldInstance) {
    Copy-Item $OldInstance $DataBackup -Recurse -Force
    Write-Output "已备份旧 instance -> .tmp\instance-backup"
}

$Tmp = Join-Path $Root '.tmp\nuitka-out'
Remove-Item $Tmp -Recurse -Force -ErrorAction SilentlyContinue

# Nuitka 把进度写到 stderr。Stop 模式下 PowerShell 会把它当成致命错误直接中断，
# 所以调用期间临时放宽错误策略，靠 $LASTEXITCODE 判断成败。
$ErrorActionPreference = 'Continue'
& .\.venv\Scripts\python.exe -m nuitka runner.py `
    --standalone `
    --output-dir=$Tmp `
    --output-filename=desktop.exe `
    --include-data-dir=templates=templates `
    --include-data-dir=static=static `
    --include-data-dir=my_skills=my_skills `
    --include-data-dir=migrations=migrations `
    --include-data-files=migrations/env.py=migrations/env.py `
    --include-data-files=migrations/versions/*.py=migrations/versions/ `
    --include-package=mako `
    --include-package-data=selenium `
    --include-package=pynput `
    --include-package=flask_socketio `
    --noinclude-pytest-mode=nofollow `
    --windows-console-mode=disable `
    --assume-yes-for-downloads
$NuitkaExit = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
if ($NuitkaExit -ne 0) { throw "Nuitka 构建失败 (exit $NuitkaExit)" }

$Dist = Join-Path $Root 'dist'
Remove-Item $Dist -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $Dist -Force | Out-Null
Move-Item (Join-Path $Tmp 'desktop.dist') (Join-Path $Dist 'desktop.dist') -Force
Rename-Item (Join-Path $Dist 'desktop.dist\desktop.exe') '青草.exe' -Force

# 恢复用户数据
if (Test-Path $DataBackup) {
    Copy-Item $DataBackup (Join-Path $Dist 'desktop.dist\instance') -Recurse -Force
    Write-Output "已恢复 instance（数据库 / 服务商配置）"
}

Write-Output "完成: dist\desktop.dist\青草.exe"

# Gemini 生图控制台 安装脚本（Windows PowerShell 5.1+）
# 用法: .\install.ps1 [-Dest 目录] [-NoDesktopShortcut] [-NoStartMenuShortcut]
param(
    [string]$Dest = (Join-Path $env:USERPROFILE "gemini-image-gen"),
    [switch]$NoDesktopShortcut,
    [switch]$NoStartMenuShortcut
)

$ErrorActionPreference = "Stop"
$Source = Split-Path -Parent $MyInvocation.MyCommand.Path
$KeepIfExists = @(".env", "config.json", "prompt_index.json", "cosplay_history.json", "character_cache.json")
$SkipCopy = @("install.ps1", "install.bat")

Write-Host ""
Write-Host "== Gemini 生图控制台 安装程序 ==" -ForegroundColor Cyan
Write-Host "安装包目录: $Source"
Write-Host "安装目录  : $Dest"
Write-Host ""

# 1) 检查 Python
$pyOk = $false
try {
    $pyVersion = (& python --version 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -eq 0 -and $pyVersion) {
        $pyOk = $true
        Write-Host "[OK] $pyVersion"
    }
} catch { }
if (-not $pyOk) {
    Write-Host "[警告] 没有检测到 python 命令。请先安装 Python 3.8+，安装时勾选 'Add python.exe to PATH'：" -ForegroundColor Yellow
    Write-Host "       https://www.python.org/downloads/" -ForegroundColor Yellow
}

# 2) 复制程序文件（保留已有密钥与个人数据）
$srcFull = (Resolve-Path -LiteralPath $Source).Path.TrimEnd("\")
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
$dstFull = (Resolve-Path -LiteralPath $Dest).Path.TrimEnd("\")

if ($srcFull -ieq $dstFull) {
    Write-Host "[提示] 已在安装目录中运行，跳过文件复制。"
} else {
    $copied = 0
    Get-ChildItem -LiteralPath $Source -File | ForEach-Object {
        if ($SkipCopy -contains $_.Name) { return }
        $target = Join-Path $Dest $_.Name
        if (($KeepIfExists -contains $_.Name) -and (Test-Path -LiteralPath $target)) {
            Write-Host "[保留] $($_.Name)（已存在，不覆盖）"
            return
        }
        Copy-Item -LiteralPath $_.FullName -Destination $target -Force
        $copied++
    }
    Write-Host "[OK] 已复制 $copied 个文件"
}

# 3) 准备 .env 与 output 目录
$envPath = Join-Path $Dest ".env"
if (-not (Test-Path -LiteralPath $envPath)) {
    $example = Join-Path $Source ".env.example"
    if (Test-Path -LiteralPath $example) {
        Copy-Item -LiteralPath $example -Destination $envPath -Force
    } else {
        New-Item -ItemType File -Path $envPath -Force | Out-Null
    }
    Write-Host "[OK] 已创建空 .env（API Key 可在控制台网页里保存，也可手动编辑它）"
} else {
    Write-Host "[保留] .env（已存在，不覆盖）"
}
New-Item -ItemType Directory -Force -Path (Join-Path $Dest "output") | Out-Null

# 4) 创建快捷方式
$bat = Join-Path $Dest "start-panel.bat"
function New-AppShortcut([string]$LinkPath, [string]$Target, [string]$WorkDir) {
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut($LinkPath)
    $shortcut.TargetPath = $Target
    $shortcut.WorkingDirectory = $WorkDir
    $shortcut.Description = "Gemini 生图控制台"
    $shortcut.Save()
}
if (-not $NoDesktopShortcut) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    if ($desktop) {
        New-AppShortcut (Join-Path $desktop "Gemini 生图控制台.lnk") $bat $Dest
        Write-Host "[OK] 已创建桌面快捷方式：Gemini 生图控制台"
    }
}
if (-not $NoStartMenuShortcut) {
    $programs = [Environment]::GetFolderPath("Programs")
    if ($programs) {
        New-AppShortcut (Join-Path $programs "Gemini 生图控制台.lnk") $bat $Dest
        Write-Host "[OK] 已创建开始菜单快捷方式：Gemini 生图控制台"
    }
}

Write-Host ""
Write-Host "安装完成！" -ForegroundColor Green
Write-Host "  1. 双击桌面「Gemini 生图控制台」快捷方式（或运行 $bat）"
Write-Host "  2. 在网页左侧选供应商，粘贴 API Key 点「保存密钥」"
Write-Host "  3. 选模型 / 比例 / 提示词，点「生成图片」"
Write-Host ""
Write-Host "也可手动启动："
Write-Host "  cd `"$Dest`""
Write-Host "  python panel.py"
Write-Host ""
Write-Host "卸载：删除安装目录 $Dest 与快捷方式即可（记得先删掉 .env 里的 Key）。"

# 流云族谱安装包构建脚本（固定约定：不随包浏览器、不携带族谱数据）
# 用法：在项目根目录运行 powershell -ExecutionPolicy Bypass -File _installer\build_installer.ps1
param(
    [string]$Version = "2.43"
)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$stage = Join-Path $here "stage"
$html = Join-Path $root "流云族谱.html"
$icon = Join-Path $here "流云族谱.ico"
$launcher = Join-Path $here "LyzpLauncher.cs"
$nsi = Join-Path $here "installer.nsi"
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$makensis = Join-Path $here "tools\nsis-3.11\makensis.exe"
$out = Join-Path $root ("发布包\流云族谱_V$Version" + "_安装包.exe")

if (-not (Test-Path $html)) { throw "缺少构建产物：$html" }
if ($stage -and (Test-Path $stage)) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item $html (Join-Path $stage "流云族谱.html")
Copy-Item $icon (Join-Path $stage "流云族谱.ico")

# 字体：V2.38 起全部使用系统字体，不再随安装包下发 fonts\（若目录里仍有 woff2 则照旧打包，便于回退）
$fontSrc = Join-Path $root "fonts"
$fontFiles = @()
if (Test-Path $fontSrc) { $fontFiles = @(Get-ChildItem $fontSrc -Filter *.woff2 -File) }
$fontBytes = 0
if ($fontFiles.Count -gt 0) {
    $fontStage = Join-Path $stage "fonts"
    New-Item -ItemType Directory -Force $fontStage | Out-Null
    $fontFiles | ForEach-Object { Copy-Item $_.FullName (Join-Path $fontStage $_.Name) }
    $fontBytes = ($fontFiles | Measure-Object Length -Sum).Sum
}

# 启动器只调用系统浏览器，不复制 runtime 目录
$stageExe = Join-Path $stage "流云族谱.exe"
& $csc /nologo /target:winexe "/out:$stageExe" /r:System.Windows.Forms.dll $launcher
if ($LASTEXITCODE -ne 0) { throw "启动器编译失败" }

# NSIS 脚本必须为 UTF-8 BOM，否则中文报 Bad text encoding
$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$text = [System.IO.File]::ReadAllText($nsi, [System.Text.Encoding]::UTF8)
[System.IO.File]::WriteAllText($nsi, $text, $utf8Bom)

& $makensis $nsi
if ($LASTEXITCODE -ne 0) { throw "NSIS 编译失败" }

$stageSize = (Get-ChildItem $stage -Recurse -File | Measure-Object Length -Sum).Sum
# 上限 = HTML + 外置字体（系统字体模式下为 0） + 图标 + 启动器，仅用于拦“误带入 runtime 目录”
$stageLimit = (Get-Item $html).Length + $fontBytes + 6MB
if ($stageSize -gt $stageLimit) { throw ("安装暂存目录体积异常（约 " + [math]::Round($stageSize / 1MB, 1) + "MB，上限 " + [math]::Round($stageLimit / 1MB, 1) + "MB），可能误带入 runtime") }
$file = Get-Item $out
"安装包：$($file.FullName)"
"大小：$($file.Length) 字节（$( [math]::Round($file.Length / 1MB, 1) ) MB）"
"SHA256：$((Get-FileHash $file.FullName -Algorithm SHA256).Hash)"
"暂存体积：$( [math]::Round($stageSize / 1MB, 1) ) MB（字体 $( [math]::Round($fontBytes / 1MB, 1) ) MB，不含浏览器 runtime）"

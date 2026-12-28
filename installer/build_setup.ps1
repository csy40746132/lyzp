# 流云族谱安装包构建脚本（自包含 .NET 安装器，不依赖 NSIS）
# 用法：在 pwsh 中运行 _installer\build_setup.ps1 [-Version 2.38]
# 产物：发布包\流云族谱_V<版本>_安装包.exe
param(
    [string]$Version = "3.87"
)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$root = Split-Path $here -Parent
$stage = Join-Path $here "stage"
$html = Join-Path $root "流云族谱.html"
$icon = Join-Path $here "流云族谱.ico"
$launcher = Join-Path $here "LyzpLauncher.cs"
$setupCs = Join-Path $here "Setup.cs"
$payload = Join-Path $here "payload.bin"
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$out = Join-Path $root ("发布包\流云族谱_V$Version" + "_安装包.exe")

if (-not (Test-Path $html)) { throw "缺少构建产物：$html" }
if (-not (Test-Path $setupCs)) { throw "缺少安装器源码：$setupCs" }
if (-not (Test-Path $csc)) { throw "缺少 csc.exe：$csc" }

# 版本号唯一来源：把 Setup.cs 中的 __VER__ / __AVER__ 令牌替换成当前版本，生成临时源码再编译
$setupGen = Join-Path $here "_setup_gen.cs"
$setupText = [System.IO.File]::ReadAllText($setupCs, [System.Text.Encoding]::UTF8)
if ($setupText -notmatch '__VER__') { throw "Setup.cs 缺少 __VER__ 版本令牌，安装器版本会与安装包不一致" }
$setupText = $setupText.Replace('__AVER__', ($Version + ".0.0")).Replace('__VER__', $Version)
[System.IO.File]::WriteAllText($setupGen, $setupText, (New-Object System.Text.UTF8Encoding($false)))

if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory -Force $stage | Out-Null
Copy-Item $html (Join-Path $stage "流云族谱.html")
Copy-Item $icon (Join-Path $stage "流云族谱.ico")
Set-Content -LiteralPath (Join-Path $stage "version.txt") -Value "V$Version" -Encoding ASCII

# 启动器：V3.00 起改为 Python 桌面程序（PyInstaller 单文件，内置 SQLite 数据层）
$appExe = Join-Path $root "dist\流云族谱.exe"
if (-not (Test-Path $appExe)) { throw "缺少桌面程序：$appExe（先运行 python -m PyInstaller _build\lyp_app.spec）" }
Copy-Item $appExe (Join-Path $stage "流云族谱.exe")

# 声音视频播放转发器：注册 lyzpmedia 协议，点「播放」由系统默认播放器打开
# 有源码则现场编译；源码缺失时复用已随安装目录携带的 流云媒体.exe（转发器长期未改动）
$mediaCs = Join-Path $here "流云媒体.cs"
$mediaExe = Join-Path $here "流云媒体.exe"
if (Test-Path $mediaCs) {
    & $csc /nologo /codepage:65001 /target:winexe /platform:anycpu "/out:$mediaExe" `
        /r:System.dll /r:System.Windows.Forms.dll $mediaCs
    if ($LASTEXITCODE -ne 0) { throw "流云媒体编译失败" }
} elseif (-not (Test-Path $mediaExe)) {
    throw "缺少播放转发器源码与已编译程序：$mediaCs / $mediaExe"
}
Copy-Item $mediaExe (Join-Path $stage "流云媒体.exe")
"播放转发器：$((Get-Item $mediaExe).Length) 字节"

# 体积守卫：html + ico + 桌面程序（约 9MB），不允许误带入其它目录
$stageFiles = @(Get-ChildItem $stage -Recurse -File)
$stageSize = ($stageFiles | Measure-Object Length -Sum).Sum
$stageLimit = (Get-Item $html).Length + (Get-Item $appExe).Length + 3MB
if ($stageSize -gt $stageLimit) { throw ("暂存目录体积异常（" + [math]::Round($stageSize / 1MB, 1) + "MB，上限 " + [math]::Round($stageLimit / 1MB, 1) + "MB），可能误带入 runtime/fonts") }

# 打载荷：LYP1 + 条目数 + [名长/名/原始长/压缩长/deflate]
Add-Type -AssemblyName System.IO.Compression | Out-Null
$fs = [System.IO.File]::Create($payload)
$bw = New-Object System.IO.BinaryWriter($fs, (New-Object System.Text.UTF8Encoding($false)))
try {
    $bw.Write([System.Text.Encoding]::ASCII.GetBytes("LYP1"))
    $bw.Write([int32]$stageFiles.Count)
    foreach ($f in $stageFiles) {
        $rel = $f.FullName.Substring($stage.Length + 1).Replace('\', '/')
        $nameBytes = [System.Text.Encoding]::UTF8.GetBytes($rel)
        $raw = [System.IO.File]::ReadAllBytes($f.FullName)
        $msComp = New-Object System.IO.MemoryStream
        $ds = New-Object System.IO.Compression.DeflateStream($msComp, [System.IO.Compression.CompressionMode]::Compress, $true)
        $ds.Write($raw, 0, $raw.Length)
        $ds.Dispose()
        $comp = $msComp.ToArray()
        $msComp.Dispose()
        $bw.Write([int16]$nameBytes.Length)
        $bw.Write($nameBytes)
        $bw.Write([int32]$raw.Length)
        $bw.Write([int32]$comp.Length)
        $bw.Write($comp)
    }
}
finally {
    $bw.Dispose()
    $fs.Dispose()
}
$payloadSize = (Get-Item $payload).Length
"载荷：$payloadSize 字节（原始 $stageSize 字节，$( [math]::Round(100 * $payloadSize / $stageSize, 1) )%）"

# 编译安装器（资源名必须是 payload.bin，与 Setup.cs 中一致）
New-Item -ItemType Directory -Force (Split-Path $out -Parent) | Out-Null
& $csc /nologo /codepage:65001 /target:winexe /platform:anycpu "/out:$out" `
    "/win32icon:$icon" "/resource:$payload,payload.bin" `
    /r:System.dll /r:System.Core.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll `
    /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll $setupGen
if ($LASTEXITCODE -ne 0) { throw "安装器编译失败" }
Remove-Item $setupGen -Force -ErrorAction SilentlyContinue

$file = Get-Item $out
"安装包：$($file.FullName)"
"大小：$($file.Length) 字节（$( [math]::Round($file.Length / 1MB, 2) ) MB）"
"SHA256：$((Get-FileHash $file.FullName -Algorithm SHA256).Hash)"

# 桌面只留最新一份安装包：先删桌面上的旧版流云族谱安装包，再复制本次产物
try {
    $desk = [Environment]::GetFolderPath('Desktop')
    if ($desk -and (Test-Path $desk)) {
        Get-ChildItem $desk -Filter '流云族谱_V*_安装包.exe' -File -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -ne (Join-Path $desk $file.Name) } |
            ForEach-Object { Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue; "已删桌面旧包：$($_.Name)" }
        Copy-Item $file.FullName (Join-Path $desk $file.Name) -Force
        "已复制桌面：$(Join-Path $desk $file.Name)"
    }
} catch { "桌面复制失败：$($_.Exception.Message)" }


param(
    [Parameter(Position = 0)]
    [ValidateSet('prepare', 'replay', 'start', 'status', 'stop', 'check')]
    [string]$Action = 'start',
    [string]$CaptureDir = 'nl_lab/runtime/datasetfnl',
    [int]$Port = 8765,
    [int]$ReplayPort = 9091,
    [string]$Model = 'qwen2.5:3b-instruct-q4_k_m',
    [string]$RuntimeDir = 'nl_lab/runtime/windows',
    [string]$OllamaExe,
    [switch]$WithModel,
    [switch]$NoModel,
    [string]$Python,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
if ($WithModel -and $NoModel) { throw 'Choose WithModel or NoModel, not both.' }

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$EmbeddedPythonVersion = '3.15.3'
$EmbeddedPythonArchive = "python-$EmbeddedPythonVersion-embed-amd64.zip"
$EmbeddedPythonSha256 = '7a81e95e5d28752c0a22b3eb6511738ce22749c78d58785bcd41678477b1be50'
$EmbeddedPythonUrl = "https://www.python.org/ftp/python/$EmbeddedPythonVersion/$EmbeddedPythonArchive"

function Test-PythonExecutable {
    param([Parameter(Mandatory = $true)][string]$Executable)

    try {
        $ReportedVersion = & $Executable -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $ReportedVersion) { return $false }
        return ([version]$ReportedVersion.Trim() -ge [version]'3.10')
    } catch {
        return $false
    }
}

function Resolve-PythonExecutable {
    param([Parameter(Mandatory = $true)][string]$RuntimePath)

    if ($Python) {
        $Requested = Get-Command $Python -ErrorAction SilentlyContinue
        if ($Requested -and $Requested.CommandType -eq 'Application' -and (Test-PythonExecutable $Requested.Source)) {
            return $Requested.Source
        }
        throw "Python '$Python' was not found or is older than Python 3.10."
    }

    $SystemPython = Get-Command 'python.exe' -CommandType Application -ErrorAction SilentlyContinue
    if ($SystemPython -and (Test-PythonExecutable $SystemPython.Source)) {
        return $SystemPython.Source
    }

    $PythonDirectory = Join-Path $RuntimePath "python-$EmbeddedPythonVersion-embed-amd64"
    $PythonExecutable = Join-Path $PythonDirectory 'python.exe'
    if ((Test-Path -LiteralPath $PythonExecutable -PathType Leaf) -and (Test-PythonExecutable $PythonExecutable)) {
        return $PythonExecutable
    }

    $DownloadDirectory = Join-Path $RuntimePath 'downloads'
    New-Item -ItemType Directory -Force -Path $DownloadDirectory | Out-Null
    $ArchivePath = Join-Path $DownloadDirectory $EmbeddedPythonArchive
    $PartialPath = "$ArchivePath.part"
    $ArchiveIsValid = $false
    if (Test-Path -LiteralPath $ArchivePath -PathType Leaf) {
        $ArchiveIsValid = (Get-FileHash -LiteralPath $ArchivePath -Algorithm SHA256).Hash.ToLowerInvariant() -eq $EmbeddedPythonSha256
    }
    if (-not $ArchiveIsValid) {
        Remove-Item -LiteralPath $ArchivePath -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $PartialPath -Force -ErrorAction SilentlyContinue
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Write-Host "Đang tải Python $EmbeddedPythonVersion (gói portable chính thức, không cần quyền admin)..."
        Invoke-WebRequest -Uri $EmbeddedPythonUrl -OutFile $PartialPath -UseBasicParsing
        $DownloadedHash = (Get-FileHash -LiteralPath $PartialPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($DownloadedHash -ne $EmbeddedPythonSha256) {
            Remove-Item -LiteralPath $PartialPath -Force -ErrorAction SilentlyContinue
            throw 'Tệp Python tải về không khớp SHA-256; đã dừng để tránh dùng gói bị thay đổi.'
        }
        Move-Item -LiteralPath $PartialPath -Destination $ArchivePath -Force
    }

    New-Item -ItemType Directory -Force -Path $PythonDirectory | Out-Null
    Expand-Archive -LiteralPath $ArchivePath -DestinationPath $PythonDirectory -Force
    if (-not (Test-Path -LiteralPath $PythonExecutable -PathType Leaf) -or -not (Test-PythonExecutable $PythonExecutable)) {
        throw 'Không khởi chạy được Python portable sau khi giải nén.'
    }
    return $PythonExecutable
}

if ([IO.Path]::IsPathRooted($RuntimeDir)) {
    $RuntimePath = [IO.Path]::GetFullPath($RuntimeDir)
} else {
    $RuntimePath = [IO.Path]::GetFullPath((Join-Path $ProjectRoot $RuntimeDir))
}

$PythonExecutable = Resolve-PythonExecutable -RuntimePath $RuntimePath
$LabArgs = @('-B', '-X', 'utf8', 'tools/windows_lab.py', $Action,
    '--capture-dir', $CaptureDir, '--runtime-dir', $RuntimeDir,
    '--port', $Port, '--replay-port', $ReplayPort, '--model', $Model)
if ($NoModel) { $LabArgs += '--no-model' }
if ($WithModel) { $LabArgs += '--with-model' }
if ($OllamaExe) { $LabArgs += @('--ollama-exe', $OllamaExe) }

Push-Location -LiteralPath $ProjectRoot
try {
    & $PythonExecutable @LabArgs
    $LabExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}

if ($LabExitCode -eq 0 -and $Action -eq 'start' -and -not $NoBrowser) {
    $WebUrl = "http://127.0.0.1:$Port/"
    Write-Host "Giao diện đã sẵn sàng: $WebUrl"
    Start-Process $WebUrl
}
exit $LabExitCode

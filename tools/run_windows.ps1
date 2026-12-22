param(
    [Parameter(Position = 0)]
    [ValidateSet('prepare', 'replay', 'start', 'status', 'stop', 'check')]
    [string]$Action = 'start',
    [string]$CaptureDir = 'nl_lab/runtime/datasetfnl',
    [int]$Port = 8765,
    [int]$ReplayPort = 9091,
    [string]$Model = 'qwen2.5:3b-instruct-q4_K_M',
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
        $VersionOutput = (& $Executable --version 2>&1 | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) { return $false }
        if ($VersionOutput -notmatch '^Python\s+(\d+\.\d+)') { return $false }
        return ([version]$Matches[1] -ge [version]'3.10')
    } catch {
        return $false
    }
}

function Resolve-PythonExecutable {
    param([Parameter(Mandatory = $true)][string]$RuntimePath)

    if ($Python) {
        $RequestedCommands = @(Get-Command $Python -ErrorAction SilentlyContinue)
        foreach ($RequestedCommand in $RequestedCommands) {
            if ($RequestedCommand.CommandType -eq 'Application' -and (Test-PythonExecutable ([string]$RequestedCommand.Source))) {
                return [string]$RequestedCommand.Source
            }
        }
        throw "Python '$Python' was not found or is older than Python 3.10."
    }

    $SystemPythons = @(Get-Command 'python.exe' -CommandType Application -ErrorAction SilentlyContinue)
    foreach ($SystemPython in $SystemPythons) {
        $SystemPythonPath = [string]$SystemPython.Source
        if ($SystemPythonPath -and (Test-PythonExecutable $SystemPythonPath)) {
            return $SystemPythonPath
        }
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

function Find-OllamaExecutable {
    $Candidates = @()
    if ($OllamaExe) { $Candidates += $OllamaExe }
    $Commands = @(Get-Command 'ollama.exe' -CommandType Application -ErrorAction SilentlyContinue)
    foreach ($Command in $Commands) { $Candidates += [string]$Command.Source }
    if ($env:LOCALAPPDATA) {
        $Candidates += (Join-Path $env:LOCALAPPDATA 'Programs/Ollama/ollama.exe')
    }
    $Candidates += 'E:/Tool/Ollama/ollama.exe'
    foreach ($Candidate in $Candidates) {
        if ($Candidate -and (Test-Path -LiteralPath $Candidate -PathType Leaf)) {
            return [IO.Path]::GetFullPath($Candidate)
        }
    }
    return $null
}

function Install-OllamaIfMissing {
    $Executable = Find-OllamaExecutable
    if (-not $Executable) {
        Write-Host 'Đang cài Ollama bằng trình cài chính thức...'
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $InstallResponse = Invoke-WebRequest -Uri 'https://ollama.com/install.ps1' -UseBasicParsing
        $InstallScript = [string]$InstallResponse.Content
        if ([string]::IsNullOrWhiteSpace($InstallScript)) {
            throw 'Không tải được script cài Ollama từ ollama.com.'
        }
        Invoke-Expression $InstallScript | Out-Host
        $Executable = Find-OllamaExecutable
    }
    if (-not $Executable) {
        throw 'Không tìm thấy ollama.exe sau khi cài. Hãy kiểm tra Ollama rồi chạy lại launcher.'
    }
    $OllamaDirectory = Split-Path -Parent $Executable
    if (($env:PATH -split ';') -notcontains $OllamaDirectory) {
        $env:PATH = "$OllamaDirectory;$env:PATH"
    }
    return $Executable
}

if ([IO.Path]::IsPathRooted($RuntimeDir)) {
    $RuntimePath = [IO.Path]::GetFullPath($RuntimeDir)
} else {
    $RuntimePath = [IO.Path]::GetFullPath((Join-Path $ProjectRoot $RuntimeDir))
}

if ($Action -eq 'start') {
    $CapturePath = if ([IO.Path]::IsPathRooted($CaptureDir)) {
        [IO.Path]::GetFullPath($CaptureDir)
    } else {
        [IO.Path]::GetFullPath((Join-Path $ProjectRoot $CaptureDir))
    }
    if (-not (Test-Path -LiteralPath (Join-Path $CapturePath 'manifest.json') -PathType Leaf)) {
        throw "Capture không tồn tại hoặc thiếu manifest: $CapturePath. Hãy đảm bảo nl_lab/runtime/datasetfnl đã có trong repository."
    }
}

$PythonExecutable = Resolve-PythonExecutable -RuntimePath $RuntimePath
$UseModel = ($Action -eq 'start' -and -not $NoModel)
$ResolvedOllamaExe = $null
if ($UseModel) {
    $ModelDirectory = if ($env:OLLAMA_MODELS) {
        [IO.Path]::GetFullPath($env:OLLAMA_MODELS)
    } else {
        Join-Path $RuntimePath 'models'
    }
    if ([IO.Path]::GetPathRoot($ModelDirectory) -ieq 'C:\') {
        $ModelDirectory = Join-Path $RuntimePath 'models'
    }
    New-Item -ItemType Directory -Force -Path $ModelDirectory | Out-Null
    $env:OLLAMA_MODELS = $ModelDirectory
    $ResolvedOllamaExe = Install-OllamaIfMissing
}

$LabArgs = @('-B', '-X', 'utf8', 'tools/windows_lab.py', $Action,
    '--capture-dir', $CaptureDir, '--runtime-dir', $RuntimeDir,
    '--port', $Port, '--replay-port', $ReplayPort, '--model', $Model)
if ($UseModel) { $LabArgs += '--with-model' } else { $LabArgs += '--no-model' }
if ($ResolvedOllamaExe) { $LabArgs += @('--ollama-exe', $ResolvedOllamaExe) }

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

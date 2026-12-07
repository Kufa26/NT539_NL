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
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
if ($WithModel -and $NoModel) { throw 'Choose WithModel or NoModel, not both.' }
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LabArgs = @('-B', '-X', 'utf8', 'tools/windows_lab.py', $Action,
    '--capture-dir', $CaptureDir, '--runtime-dir', $RuntimeDir,
    '--port', $Port, '--replay-port', $ReplayPort, '--model', $Model)
if ($NoModel) { $LabArgs += '--no-model' }
if ($WithModel) { $LabArgs += '--with-model' }
if ($OllamaExe) { $LabArgs += @('--ollama-exe', $OllamaExe) }
Push-Location -LiteralPath $ProjectRoot
try {
    & $Python @LabArgs
    $LabExitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $LabExitCode

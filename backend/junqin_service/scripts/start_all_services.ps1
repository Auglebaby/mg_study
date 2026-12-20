param(
    [ValidateSet('start', 'stop', 'restart', 'status', 'logs')]
    [string] $Action = 'start',
    [string[]] $Services = @(),
    [switch] $Mock,
    [switch] $NoQuickLogin,
    [switch] $WithTunnel,
    [switch] $WithDifyTunnel,
    [switch] $Foreground,
    [string] $Database = '',
    [string] $GatewayHost = '',
    [string] $Config = '',
    [ValidateRange(5, 300)]
    [int] $Timeout = 35,
    [ValidateRange(1, 500)]
    [int] $Tail = 40
)

$ErrorActionPreference = 'Stop'

$scriptDir = $PSScriptRoot
$devStack = Join-Path $scriptDir 'dev_stack.py'
if (-not (Test-Path -LiteralPath $devStack)) {
    throw "Missing dev_stack.py at $devStack"
}

$venvPython = Join-Path $scriptDir '..\.venv\Scripts\python.exe'
if (Test-Path -LiteralPath $venvPython) {
    $pythonExe = (Resolve-Path -LiteralPath $venvPython).Path
} else {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $cmd) {
        throw 'Python not found. Create backend\junqin_service\.venv or add python to PATH.'
    }
    $pythonExe = $cmd.Source
}

$cliArgs = @($devStack, $Action)

if ($Services.Count -gt 0) {
    $cliArgs += '--services'
    $cliArgs += $Services
}

if ($Action -in @('start', 'restart', 'status')) {
    if ($Mock) { $cliArgs += '--mock' }
    if ($NoQuickLogin) { $cliArgs += '--no-quick-login' }
    if ($Database) { $cliArgs += @('--database', $Database) }
    if ($GatewayHost) { $cliArgs += @('--gateway-host', $GatewayHost) }
    if ($Config) { $cliArgs += @('--config', $Config) }
}

if ($Action -in @('start', 'restart')) {
    $cliArgs += @('--timeout', "$Timeout")
    if ($WithTunnel) { $cliArgs += '--with-tunnel' }
    if ($WithDifyTunnel) { $cliArgs += '--with-dify-tunnel' }
    if ($Foreground) { $cliArgs += '--foreground' }
}

if ($Action -eq 'logs') {
    $cliArgs += @('--tail', "$Tail")
}

& $pythonExe @cliArgs
exit $LASTEXITCODE

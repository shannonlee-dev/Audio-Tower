param([Parameter(Mandatory=$true)][string]$Source)
$ErrorActionPreference = 'Stop'
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (-not $vs) { throw "Visual Studio C++ x64 tools are required." }
Import-Module (Join-Path $vs 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll')
Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64' | Out-Null
Set-Location -LiteralPath $Source
cl.exe /nologo /O2 /fp:fast /EHsc /std:c++20 /utf-8 /MT /LD /I. /DWIN32_LEAN_AND_MEAN api\ta_tune.cpp platform\windows\wasapi_engine.cpp platform\windows\process_loopback.cpp /link /OUT:ta_tune.dll ole32.lib avrt.lib mmdevapi.lib
exit $LASTEXITCODE

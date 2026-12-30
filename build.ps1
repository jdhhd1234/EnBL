# Visual Studio에 포함된 CMake와 Ninja로 C++ 코어를 빌드한다.
# Ninja를 쓰는 이유: Visual Studio generator는 clangd용 compile_commands.json을 만들지 않는다.
$ErrorActionPreference = "Stop"
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -property installationPath
& "$vs\Common7\Tools\Launch-VsDevShell.ps1" -VsInstallationPath $vs -Arch amd64 -HostArch amd64 -SkipAutomaticLocation
$cmake = "$vs\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe"

& $cmake -S $PSScriptRoot -B "$PSScriptRoot\build" -G "Ninja Multi-Config" -DCMAKE_CONFIGURATION_TYPES=Release @args
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $cmake --build "$PSScriptRoot\build" --config Release
exit $LASTEXITCODE

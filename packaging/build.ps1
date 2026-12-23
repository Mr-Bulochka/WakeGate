# Builds dist\WakeGate-windows-x64.zip. Run from an environment with WakeGate and PyInstaller installed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $root 'build'
$bundle = Join-Path $work 'WakeGate'

Set-Location -LiteralPath $root
python -m PyInstaller --noconfirm --log-level WARN --onedir --console --name wakegate `
    --recursive-copy-metadata wakegate --specpath $work --workpath "$work\obj" --distpath "$work\bin" packaging\entry.py
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

New-Item -ItemType Directory -Force "$bundle\deploy", "$bundle\docs", dist | Out-Null
Copy-Item -Recurse -Force "$work\bin\wakegate\*" $bundle
Copy-Item -Force README.md, LICENSE, CHANGELOG.md, config.example.toml, .env.example $bundle
Copy-Item -Force deploy\autostart.ps1 "$bundle\deploy"
Copy-Item -Force docs\*.md "$bundle\docs"
Copy-Item -Force (Join-Path (python -c 'import sys; print(sys.base_prefix)') 'LICENSE.txt') "$bundle\_internal\PYTHON-LICENSE.txt"
Compress-Archive -Force -Path $bundle -DestinationPath dist\WakeGate-windows-x64.zip

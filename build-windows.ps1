$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
uv sync --locked --group build
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run --locked --no-sync python packaging/build_ppt_guard.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run --locked --no-sync pyinstaller --noconfirm packaging/windows.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run --locked --no-sync python packaging/release.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run --locked --no-sync python packaging/make_source.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
uv run --locked --no-sync python packaging/make_installer.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host '安装版 release 已生成：release\v版本号\install.exe'

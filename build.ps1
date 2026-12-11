$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

python tools/make_icon.py
python -m PyInstaller --noconfirm --clean --onefile --windowed `
  --name "MianJi-ASMR" `
  --icon "assets/icon.ico" `
  --add-data "web;web" `
  --add-data "data/seed.db;." `
  --add-data "assets/icon.ico;assets" `
  --collect-all webview `
  --additional-hooks-dir (python -c "import pathlib, webview; print(pathlib.Path(webview.__file__).parent / '__pyinstaller')") `
  --hidden-import "PIL.Image" `
  --hidden-import "PIL.ImageOps" `
  --hidden-import "asmr_hub.crawl" `
  --hidden-import "clr" `
  --hidden-import "clr_loader" `
  --paths . `
  run.py

python tools/install_desktop.py
Write-Host "Built dist\MianJi-ASMR.exe and copied it to the Desktop."

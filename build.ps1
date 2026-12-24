param([string] $Python = "python", [switch] $LocalExample)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$params = @("-m","PyInstaller","--noconsole","--onedir","--name","XuanJia","--icon","ui/xj.ico","--add-data","ui;ui","--hidden-import","defusedxml.ElementTree","--exclude-module","tkinter","--clean","--noconfirm")
if ($LocalExample -and (Test-Path -LiteralPath "local/board.tsv")) {
  foreach ($file in @("board.tsv","lookup.json","review.json")) {
    $params+=@("--add-data","local/$file;local")
  }
}
& $Python @params app.py
if ($LASTEXITCODE -ne 0) { throw "Build failed" }

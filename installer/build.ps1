# Baut dist\Bildsortierer (PyInstaller) und dist\Bildsortierer-Setup-<Version>.exe (Inno Setup 6).
# Die Version kommt ausschliesslich aus bildsortierer\__init__.py.
# Aufruf:  powershell -ExecutionPolicy Bypass -File installer\build.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$src = Get-Content "bildsortierer\__init__.py" -Raw
if ($src -notmatch '__version__\s*=\s*"(\d+)\.(\d+)\.(\d+)"') { throw "__version__ nicht gefunden" }
$version = "$($Matches[1]).$($Matches[2]).$($Matches[3])"
$tuple = "($($Matches[1]), $($Matches[2]), $($Matches[3]), 0)"

New-Item -ItemType Directory -Force build | Out-Null
@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=$tuple, prodvers=$tuple, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040704B0', [
      StringStruct('CompanyName', 'phillhf'),
      StringStruct('FileDescription', 'Bildsortierer'),
      StringStruct('FileVersion', '$version'),
      StringStruct('OriginalFilename', 'Bildsortierer.exe'),
      StringStruct('ProductName', 'Bildsortierer'),
      StringStruct('ProductVersion', '$version')])]),
    VarFileInfo([VarStruct('Translation', [1031, 1200])])
  ]
)
"@ | Set-Content "build\version_info.txt" -Encoding utf8

# OpenCV und das enthaltene FFmpeg verlangen, dass ihre Lizenztexte beiliegen
$python = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }
New-Item -ItemType Directory -Force build\lizenzen | Out-Null
$pakete = & $python -c "import cv2, os; print(os.path.dirname(os.path.dirname(cv2.__file__)))"
$lizenzen = Get-ChildItem "$pakete\cv2", "$pakete\opencv_python_headless-*.dist-info" -Recurse -Filter "LICENSE*"
if (-not $lizenzen) { throw "Lizenztexte von OpenCV nicht gefunden" }
$lizenzen | Copy-Item -Destination build\lizenzen -Force
& $python -m PyInstaller --noconfirm --windowed --name Bildsortierer `
    --icon "$root\installer\app.ico" --add-data "$root\installer\app.ico;." --add-data "$root\build\lizenzen;lizenzen" --version-file "$root\build\version_info.txt" `
    --distpath dist --workpath build\pyinstaller --specpath build --log-level WARN app.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller fehlgeschlagen" }

$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 nicht gefunden (winget install JRSoftware.InnoSetup)" }

& $iscc /Q "/DAppVersion=$version" installer\Bildsortierer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup fehlgeschlagen" }

$setup = Get-Item "dist\Bildsortierer-Setup-$version.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
"$hash  $($setup.Name)" | Set-Content "$($setup.FullName).sha256" -NoNewline -Encoding ascii
Write-Host ("{0} {1:N1} MB" -f $setup.Name, ($setup.Length / 1MB))

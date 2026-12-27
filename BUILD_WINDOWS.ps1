$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
function Invoke-CineusBuild([string]$program, [string[]]$arguments) {
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "Build step failed ($program)" }
}
Invoke-CineusBuild 'npm.cmd' @('ci')
Invoke-CineusBuild 'npm.cmd' @('run','build')
Invoke-CineusBuild 'python' @('package_backend.py')
Invoke-CineusBuild 'python' @('tests/packaged.py','out/cineus-api.exe')
$triplet = "x86_64-pc-windows-msvc"
New-Item -ItemType Directory -Force src-tauri/binaries | Out-Null
Copy-Item out/cineus-api.exe "src-tauri/binaries/cineus-api-$triplet.exe" -Force
Invoke-CineusBuild 'npx.cmd' @('tauri','build','--bundles','nsis','--','--locked')
$dir = 'src-tauri/target/release'
$portable = 'out/CineusNext'
New-Item -ItemType Directory -Force $portable | Out-Null
Copy-Item "$dir/cineus-next.exe", 'out/cineus-api.exe', 'README.md', 'LICENSE' $portable -Force
New-Item -ItemType File -Force "$portable/portable.flag" | Out-Null
New-Item -ItemType Directory -Force artifacts | Out-Null
Compress-Archive -Path "$portable/cineus-next.exe","$portable/cineus-api.exe","$portable/portable.flag","$portable/README.md","$portable/LICENSE" -DestinationPath artifacts/CineusNext-portable-x64.zip -Force
Copy-Item "$dir/bundle/nsis/*.exe" artifacts -Force
Get-ChildItem artifacts -File | Where-Object Extension -in '.zip','.exe' | ForEach-Object {
    "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
} | Set-Content artifacts/SHA256SUMS.txt -Encoding ascii

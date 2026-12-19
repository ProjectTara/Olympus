# Olympus: pasang atau perbarui dengan satu perintah. Tanpa admin, tanpa menjalankan exe asing.
#
#   irm https://github.com/ProjectTara/Olympus/releases/latest/download/pasang.ps1 | iex
#
# Yang dilakukan:
#   1. Unduh Olympus-portable.zip dan SHA256SUMS.txt dari rilis resmi terbaru.
#   2. Cocokkan SHA-256 zip; berhenti kalau beda.
#   3. Tutup Olympus yang sedang berjalan dengan rapi (taskbar Windows dipulihkan).
#   4. Salin ke %LOCALAPPDATA%\Olympus. Pengaturan, pin, dan log yang ada tidak disentuh.
#   5. Buat shortcut di Start Menu, lalu jalankan Olympus.
# Yang dijalankan hanya pythonw.exe resmi python.org (bertanda tangan Python Software Foundation).
#
# Hapus Olympus:
#   powershell -NoProfile -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\Olympus\pasang.ps1" -Hapus
#
# Untuk uji: OLYMPUS_SUMBER = URL atau folder lain berisi file rilis yang sama.

& {
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'      # bilah progres membuat unduhan PowerShell 5.1 sangat lambat

$Hapus = ($args -contains '-Hapus') -or ($env:OLYMPUS_HAPUS -eq '1')
$Sumber = if ($env:OLYMPUS_SUMBER) { $env:OLYMPUS_SUMBER } else {
    'https://github.com/ProjectTara/Olympus/releases/latest/download' }
$App = Join-Path $env:LOCALAPPDATA 'Olympus'
$Programs = [Environment]::GetFolderPath('Programs')
$Startup = [Environment]::GetFolderPath('Startup')
$Desktop = [Environment]::GetFolderPath('Desktop')

function Info($t) { Write-Host "  $t" }
function Langkah($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }

try {
    [Net.ServicePointManager]::SecurityProtocol =
        [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
} catch { }

function Ambil($nama, $tujuan) {
    if (Test-Path -LiteralPath $Sumber -PathType Container) {
        Copy-Item -LiteralPath (Join-Path $Sumber $nama) -Destination $tujuan -Force
    } else {
        Invoke-WebRequest -UseBasicParsing -Uri "$Sumber/$nama" -OutFile $tujuan
    }
}

function Hash-Diharapkan($sums, $nama) {
    foreach ($baris in (Get-Content -LiteralPath $sums)) {
        $kolom = $baris -split '\s+', 2
        if ($kolom.Count -eq 2 -and $kolom[1].Trim() -eq $nama) { return $kolom[0].Trim().ToLower() }
    }
    throw "SHA256SUMS.txt tidak memuat $nama"
}

function Cek-Hash($file, $sums) {
    $nama = Split-Path $file -Leaf
    $harap = Hash-Diharapkan $sums $nama
    $dapat = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLower()
    if ($dapat -ne $harap) { throw "hash $nama tidak cocok (unduhan rusak atau diubah). Pemasangan dihentikan." }
    Info "SHA-256 $nama cocok"
}

function Proses-Olympus {
    @(Get-Process -ErrorAction SilentlyContinue | Where-Object {
        try { $_.Path -and $_.Path.StartsWith($App, [StringComparison]::OrdinalIgnoreCase) } catch { $false }
    })
}

function Hentikan-Olympus {
    $p = Proses-Olympus
    if ($p.Count -eq 0) { return $false }
    Info "menutup Olympus yang sedang berjalan"
    $state = Join-Path $App 'state'
    New-Item -ItemType Directory -Force $state | Out-Null
    Set-Content -LiteralPath (Join-Path $state 'quit-request') -Value 'pasang.ps1' -Encoding ascii
    foreach ($i in 1..20) { if ((Proses-Olympus).Count -eq 0) { break }; Start-Sleep 1 }
    $sisa = Proses-Olympus
    if ($sisa.Count -gt 0) {
        Info "Olympus tidak keluar sendiri; dihentikan paksa"
        $sisa | Stop-Process -Force -ErrorAction SilentlyContinue
        Start-Sleep 1
        return $true
    }
    return $false
}

function Pulihkan-Taskbar {
    $py = Join-Path $App 'runtimes\base\pythonw.exe'
    $boot = Join-Path $App 'boot.pyw'
    if ((Test-Path $py) -and (Test-Path $boot)) {
        Start-Process $py -ArgumentList "`"$boot`"", '--restore-taskbar' -WorkingDirectory $App -Wait
    }
}

$UninstKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Olympus-pasang'

function Daftar-Aplikasi($versi) {
    # Muncul di Settings > Apps (dan Control Panel) seperti aplikasi biasa, per pengguna.
    try {
        New-Item -Path $UninstKey -Force | Out-Null
        $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $ukuran = [int]((Get-ChildItem -LiteralPath $App -Recurse -File -ErrorAction SilentlyContinue |
            Measure-Object -Property Length -Sum).Sum / 1KB)
        $nilai = @{
            DisplayName = 'Olympus'; DisplayVersion = $versi; Publisher = 'ProjectTara'
            InstallLocation = $App; DisplayIcon = (Join-Path $App 'olympus.ico')
            UninstallString = "`"$ps`" -NoProfile -ExecutionPolicy Bypass -File `"$App\pasang.ps1`" -Hapus"
            URLInfoAbout = 'https://github.com/ProjectTara/Olympus'
        }
        foreach ($k in $nilai.Keys) { Set-ItemProperty -Path $UninstKey -Name $k -Value $nilai[$k] }
        foreach ($k in @('NoModify', 'NoRepair')) {
            New-ItemProperty -Path $UninstKey -Name $k -Value 1 -PropertyType DWord -Force | Out-Null }
        New-ItemProperty -Path $UninstKey -Name 'EstimatedSize' -Value $ukuran -PropertyType DWord -Force | Out-Null
        Info "terdaftar di Settings > Apps"
    } catch {
        Info "tidak bisa didaftarkan di Settings > Apps (kebijakan kantor?): $($_.Exception.Message)"
    }
}

function Shortcut($lnk, $target, $argumen, $ikon) {
    try {
        $sh = New-Object -ComObject WScript.Shell
        $s = $sh.CreateShortcut($lnk)
        $s.TargetPath = $target
        $s.Arguments = $argumen
        $s.WorkingDirectory = $App
        if ($ikon) { $s.IconLocation = $ikon }
        $s.Save()
        return $true
    } catch {
        Info "shortcut $(Split-Path $lnk -Leaf) tidak bisa dibuat (kebijakan kantor?): $($_.Exception.Message)"
        return $false
    }
}

# ------------------------------------------------------------------ hapus
if ($Hapus) {
    Langkah "Menghapus Olympus"
    $unins = Join-Path $App 'unins000.exe'
    if (Test-Path $unins) {
        Info "dipasang lewat Setup: menjalankan uninstaller-nya"
        Start-Process $unins -ArgumentList '/SILENT' -Wait
        return
    }
    $paksa = Hentikan-Olympus
    if ($paksa) { Pulihkan-Taskbar }
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'Olympus' -ErrorAction SilentlyContinue
    Remove-Item -Path $UninstKey -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -Path 'HKCU:\Software\Classes\AppUserModelId\ProjectTara.Olympus' -Recurse -Force -ErrorAction SilentlyContinue
    foreach ($l in @("$Programs\Olympus.lnk", "$Programs\Hapus Olympus.lnk", "$Startup\Olympus.lnk", "$Desktop\Olympus.lnk")) {
        Remove-Item -LiteralPath $l -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $App -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $App) { Info "sebagian file masih dipakai; hapus folder $App setelah restart" }
    else { Info "Olympus dihapus (termasuk pengaturan; ekspor dulu kalau ingin disimpan)" }
    return
}

# ------------------------------------------------------------------ pasang
$tmp = Join-Path $env:TEMP ("olympus-pasang-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $tmp | Out-Null
try {
    Langkah "Mengunduh rilis Olympus"
    Info "dari $Sumber"
    $sums = Join-Path $tmp 'SHA256SUMS.txt'
    $zip = Join-Path $tmp 'Olympus-portable.zip'
    $skrip = Join-Path $tmp 'pasang.ps1'
    Ambil 'SHA256SUMS.txt' $sums
    Ambil 'Olympus-portable.zip' $zip
    Ambil 'pasang.ps1' $skrip
    Cek-Hash $zip $sums
    Cek-Hash $skrip $sums

    Langkah "Membuka paket"
    $x = Join-Path $tmp 'x'
    Expand-Archive -LiteralPath $zip -DestinationPath $x -Force
    $src = Join-Path $x 'Olympus'
    $versi = (Get-Content -LiteralPath (Join-Path $src 'state\current') -Raw).Trim()
    if ($versi -notmatch '^v\d+\.\d+\.\d+(-pratinjau\.\d+)?$') { throw "paket tidak berisi versi yang sah: $versi" }
    Info "versi $versi"

    Langkah "Memasang ke $App"
    $paksa = Hentikan-Olympus
    foreach ($d in @('versions', 'state', 'config', 'logs', 'runtimes')) {
        New-Item -ItemType Directory -Force (Join-Path $App $d) | Out-Null
    }
    # Runtime diganti utuh (seperti installer); folder versi lama tidak pernah ditimpa.
    $rt = Join-Path $App 'runtimes\base'
    if (Test-Path $rt) { Remove-Item -LiteralPath $rt -Recurse -Force }
    Copy-Item -LiteralPath (Join-Path $src 'runtimes\base') -Destination (Join-Path $App 'runtimes') -Recurse -Force
    $dv = Join-Path $App "versions\$versi"
    if (-not (Test-Path $dv)) {
        Copy-Item -LiteralPath (Join-Path $src "versions\$versi") -Destination (Join-Path $App 'versions') -Recurse
    }
    foreach ($f in @('boot.pyw', 'Olympus.cmd', 'olympus.ico')) {
        Copy-Item -LiteralPath (Join-Path $src $f) -Destination $App -Force
    }
    Copy-Item -LiteralPath $skrip -Destination $App -Force
    # Boot memasang "pending" saat start; "current" hanya diisi kalau belum ada.
    Set-Content -LiteralPath (Join-Path $App 'state\pending') -Value $versi -Encoding ascii -NoNewline
    if (-not (Test-Path (Join-Path $App 'state\current'))) {
        Set-Content -LiteralPath (Join-Path $App 'state\current') -Value $versi -Encoding ascii -NoNewline
    }
    if ($paksa) { Pulihkan-Taskbar }

    Langkah "Shortcut"
    $py = Join-Path $App 'runtimes\base\pythonw.exe'
    $boot = Join-Path $App 'boot.pyw'
    $ico = Join-Path $App 'olympus.ico'
    if (Shortcut "$Programs\Olympus.lnk" $py "`"$boot`"" "$ico,0") { Info "Start Menu: Olympus" }
    if (-not (Test-Path (Join-Path $App 'unins000.exe'))) {
        # Dipasang lewat skrip ini (bukan Setup): daftarkan sendiri supaya bisa dihapus dari Settings.
        $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $arg = "-NoProfile -ExecutionPolicy Bypass -File `"$App\pasang.ps1`" -Hapus"
        if (Shortcut "$Programs\Hapus Olympus.lnk" $ps $arg "$ico,0") { Info "Start Menu: Hapus Olympus" }
        Daftar-Aplikasi $versi
    }

    Langkah "Menjalankan Olympus"
    Start-Process $py -ArgumentList "`"$boot`"" -WorkingDirectory $App
    Write-Host ""
    Write-Host "Olympus $versi terpasang di $App" -ForegroundColor Green
    Write-Host "Di perangkat baru, wizard pertama kali akan muncul (bisa impor pengaturan dari perangkat lain)."
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
} @args

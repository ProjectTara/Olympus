# Rilis resmi Olympus

Rilis resmi = tag `vX.Y.Z` yang **ditandatangani di laptop Anda** dengan kunci SSH Ed25519.
Olympus yang terpasang hanya mau update ke tag yang tanda tangannya cocok dengan salah satu
kunci di `launcher/olympus_launcher/trusted_keys.py`. Kunci rahasia tidak pernah diunggah,
tidak pernah dikirim ke siapa pun (termasuk Claude), dan dilindungi passphrase.

Ada dua kunci:

| Kunci | Tempat | Dipakai untuk |
|---|---|---|
| `olympus-rilis-laptop` | laptop pribadi, `%USERPROFILE%\.ssh\` | setiap rilis |
| `olympus-rilis-cadangan` | USB/kertas, disimpan offline | darurat: laptop hilang/rusak, atau ganti kunci |

## 1. Sekali saja: buat kunci (laptop, PowerShell)

Butuh [Git for Windows](https://git-scm.com/download/win). Passphrase ditanya dua kali; pakai
passphrase yang kuat dan simpan di pengelola kata sandi.

```powershell
ssh-keygen -t ed25519 -C "olympus-rilis-laptop" -f "$env:USERPROFILE\.ssh\olympus_rilis"
```

Kunci cadangan dibuat langsung ke USB (ganti `E:` dengan huruf USB Anda), lalu USB disimpan:

```powershell
ssh-keygen -t ed25519 -C "olympus-rilis-cadangan" -f "E:\olympus_rilis_cadangan"
```

Kirim **hanya** isi kedua file `.pub` (satu baris, diawali `ssh-ed25519`) ke Claude:

```powershell
Get-Content "$env:USERPROFILE\.ssh\olympus_rilis.pub"
Get-Content "E:\olympus_rilis_cadangan.pub"
```

File tanpa `.pub` adalah kunci rahasia: jangan pernah dikirim, diunggah, atau di-commit.

## 2. Sekali saja: siapkan clone repo (laptop)

```powershell
git clone https://github.com/ProjectTara/Olympus.git
cd Olympus
git config gpg.format ssh
git config user.signingkey "$env:USERPROFILE\.ssh\olympus_rilis.pub"
git config user.name "Nama Anda"
git config user.email "email@anda"
```

## 3. Setiap rilis

Claude menyiapkan commit rilis di `main` (CHANGELOG punya bagian `## [X.Y.Z]`, dan versi di
`.github/workflows/preview.yml` sama dengan versi yang akan dirilis). Setiap push ke `main`
membuat build pratinjau `vX.Y.Z-pratinjau.N`. Pasang build itu di laptop dan jalankan
[daftar cek pratinjau](UJI-PRATINJAU.md) dulu. Setelah semua lolos:

```powershell
cd Olympus
git pull
& "$env:LOCALAPPDATA\Olympus\runtimes\base\python.exe" scripts\release.py v1.1.0 --coba
& "$env:LOCALAPPDATA\Olympus\runtimes\base\python.exe" scripts\release.py v1.1.0
```

`--coba` menjalankan semua pemeriksaan dan tanda tangan, lalu menghapus tag lagi tanpa push.
Tanpa `--coba`, skrip:

1. memastikan repo bersih, di `main`, sama dengan GitHub;
2. memastikan versi lebih baru dari tag terakhir dan ada di CHANGELOG;
3. memastikan kunci Git Anda termasuk kunci tepercaya;
4. memastikan workflow **CI** dan **Installer pratinjau** hijau untuk commit itu;
5. memastikan build pratinjau dibuat dari commit yang sama, meminta versi yang tampil di tray
   laptop uji (harus sama persis), dan konfirmasi daftar cek;
6. menghitung manifest SHA-256, lalu `git tag -s` (passphrase ditanya);
7. memeriksa tag dengan kode yang sama persis dengan peluncur;
8. push tag, menunggu workflow **Rilis**, dan memastikan installer benar-benar ada di GitHub Release.

### Pratinjau lewat tombol update

Untuk perangkat yang memakai build pratinjau: setelah workflow **Installer pratinjau** hijau,

```powershell
cd $env:USERPROFILE\Olympus-rilis
git pull
& "$env:LOCALAPPDATA\Olympus\runtimes\base\python.exe" scripts\release.py --pratinjau
```

Skrip menandatangani tag `vX.Y.Z-pratinjau.N` (nomor sama dengan build pratinjau commit itu)
dan mem-push-nya. Perangkat uji: Tray > Cek update. Pemeriksaannya sama dengan rilis resmi
(tanda tangan, manifest, versi hanya naik). Instalasi resmi tidak pernah menerima tag
pratinjau, dan tag pratinjau tidak memicu workflow Rilis.

Workflow **Rilis** memeriksa tanda tangan sekali lagi sebelum membangun installer. CI tidak
pernah membuat atau menandatangani tag.

## Kalau kunci laptop hilang atau bocor

1. Tandatangani rilis berikutnya dengan kunci cadangan (setel `user.signingkey` ke file `.pub`
   cadangan). Rilis itu menghapus kunci lama dari `trusted_keys.py` dan menambah kunci baru.
2. Setelah PC pengguna terupdate ke rilis itu, kunci lama tidak dipercaya lagi.
3. Buat kunci cadangan baru kalau cadangan lama sudah dipakai di laptop.

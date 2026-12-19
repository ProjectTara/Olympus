# Olympus

Notch (seperti MacBook) dan taskbar pengganti untuk Windows. Berjalan tanpa hak admin,
di folder pengguna, dan diperbarui lewat Git ke tag rilis yang ditandatangani.

> **Status: v1.0.0 dirilis resmi.** Notch, taskbar tiga pulau (beta), dan update otomatis
> ke tag rilis bertanda tangan dengan rollback.

## Pasang

Cara termudah, di perangkat mana pun (juga PC kantor tanpa admin): buka **PowerShell**, lalu

```powershell
irm https://github.com/ProjectTara/Olympus/releases/latest/download/pasang.ps1 | iex
```

Skrip itu mengunduh rilis resmi terbaru, mencocokkan SHA-256, memasang ke
`%LOCALAPPDATA%\Olympus`, membuat shortcut Start Menu, dan menjalankan Olympus. Tidak ada exe
yang dijalankan selain `pythonw.exe` resmi python.org, jadi SmartScreen/antivirus jarang
menahannya. Perintah yang sama dipakai untuk memperbarui secara manual. Untuk menghapus: Start
Menu > **Hapus Olympus**.

Link tetap (selalu ke rilis resmi terbaru):

- Installer: <https://github.com/ProjectTara/Olympus/releases/latest/download/Olympus-Setup.exe>
- Portable: <https://github.com/ProjectTara/Olympus/releases/latest/download/Olympus-portable.zip>
  (ekstrak, lalu jalankan `Olympus.cmd`)
- Hash: <https://github.com/ProjectTara/Olympus/releases/latest/download/SHA256SUMS.txt>

**Pindah perangkat.** Di perangkat lama: ikon Olympus di tray > **Perangkat ini > Ekspor
pengaturan**. Di perangkat baru, wizard pertama kali punya tombol **Impor pengaturan dari
perangkat lain**. Pin yang aplikasinya tidak ada di perangkat baru dilewati.

## Installer pratinjau

Setiap push ke `main` membuat prerelease **pratinjau** di halaman
[Releases](https://github.com/ProjectTara/Olympus/releases/tag/pratinjau) (installer, zip
portable, `pasang.ps1`, `SHA256SUMS.txt`). Bukan rilis resmi, dan tidak pernah dipasang lewat
update otomatis.

## Notch (tahap 2)

- **Notch kecil** di tengah atas layar utama: sampul dan equalizer saat ada media.
- **Kartu media**: arahkan kursor ke notch (atau klik). Isinya judul, artis, sumber
  (Spotify, Chrome, Edge, dll.), progres, dan tombol mundur / putar-jeda / maju.
  Sumbernya SMTC, sama dengan panel media bawaan Windows.
- **Mode Mengalah** (bawaan): kalau jendela aktif menyentuh area notch (mis. browser
  dimaksimalkan), notch jadi garis 4 px dan klik tembus ke tab di bawahnya. Diamkan
  kursor di tepi atas tengah ±0,3 detik untuk memunculkannya sementara.
- **Layar penuh** (F11, video, presentasi): notch disembunyikan.
- **Jam** di notch (format 24 jam, `18.42`). Tanpa media, kartu yang terbuka berisi jam besar
  dan tanggal ("Minggu, 13 Desember 2026").
- **Beberapa monitor:** notch di monitor utama saja, atau satu notch di setiap monitor.
  Monitor yang dicolok/dicabut dan perubahan skala DPI ditangani otomatis. Mode Mengalah dan
  layar penuh dihitung per monitor (video layar penuh di monitor 2 tidak menyembunyikan notch di monitor 1).
- **Niat hover:** kartu baru terbuka kalau kursor diam ±0,3 detik di notch, bukan saat kursor
  sekadar lewat menuju tab. Bisa diganti jadi "Hanya saat diklik".
- **Klik kanan notch** membuka menu yang sama dengan ikon tray: Tampilkan notch, Jam di notch
  (+ detik), Monitor, Saat jendela menutupi notch, Buka kartu.

## Notch besar dan Live Activity (tahap 3A)

- **Buka notch besar:** klik notch atau kartu, atau seret file ke notch (langsung ke tab Rak).
  Tutup dengan Esc, tombol ✕, atau gerakkan kursor menjauh ±1,2 detik.
- **Musik:** sampul besar, judul, artis, album, sumber, progres, tombol.
- **Rak:** taruh file sementara. Rak hanya menyimpan pintasan, file tetap di tempatnya.
  Seret file keluar ke Explorer/email/chat untuk menyalinnya; klik dua kali untuk membuka.
- **Timer:** hitung mundur (1–60 menit, +1 menit) atau stopwatch. Saat berjalan, waktunya
  tampil oranye di notch kecil; saat selesai muncul Live Activity "Timer selesai" dan bunyi.
- **Clip:** riwayat teks yang disalin, hanya di memori (hilang 8 jam kemudian atau saat Olympus
  ditutup). Teks yang ditandai rahasia oleh password manager tidak disimpan.
- **Sistem:** hostname, pengguna, IP, Wi-Fi, VPN, CPU, RAM, disk, lama menyala, baterai.
  Klik untuk menyalin; "Salin semua" untuk ditempel ke tiket.
- **Live Activity:** notch melebar sebentar saat charger dicolok/dicabut, baterai lemah
  (20% dan 10%), internet putus/tersambung kembali, VPN aktif/mati.
- **Pesan ruang:** strip hitam 32 px di atas layar (AppBar Windows). Jendela yang dimaksimalkan
  mulai di bawah strip, jadi notch dan jam selalu terlihat. Kiri: hostname · IP; kanan: tanggal · baterai.

## Taskbar tiga pulau (tahap 3B, beta)

Mati secara bawaan. Nyalakan lewat klik kanan notch → **Ganti taskbar Windows (beta)**.

- **Kiri:** Mulai dan Cari membuka **Menu Mulai Olympus**: ketik untuk mencari, semua aplikasi
  (Start Menu + aplikasi Store, dengan ikon aslinya), Pengaturan, Kunci, dan menu Daya (Keluar akun, Mulai ulang, Matikan).
  Start Windows asli tidak dipakai karena selalu memunculkan taskbar asli; tetap tersedia
  lewat klik kanan tombol Mulai. Tombol **Win di keyboard** tetap membuka Start Windows,
  kecuali opsi **Tombol Win membuka Menu Mulai Olympus** dinyalakan (mati secara bawaan:
  memakai hook keyboard yang bisa dicurigai antivirus kantor).
- **Tengah:** aplikasi tersemat. Mengikuti pin taskbar Windows dua arah: disematkan di Windows
  ikut masuk, dilepas di Windows ikut dilepas. Yang Anda lepas di Olympus tidak kembali
  (kecuali Anda menyematkannya lagi di Windows). Ditambah aplikasi
  yang terbuka. Titik = terbuka, garis = beberapa jendela, latar terang = jendela aktif.
  Klik: buka / pindah / minimalkan. Banyak jendela: muncul pratinjau (thumbnail DWM).
  Arahkan kursor sebentar untuk pratinjau. Klik kanan: Sematkan / Lepas sematan / Buka jendela
  baru / Tutup. Klik tengah: jendela baru.
- **Kanan:** `^` memunculkan taskbar asli monitor utama sementara (menimpa pulau, jendela
  tidak bergeser) dan membuka ikon tersembunyinya tepat di atas tombol `^` (ikon tray Teams, VPN, antivirus hanya ada di sana, juga saat diklik dari
  monitor lain). Kembali sendiri 20 detik setelah kursor meninggalkan taskbar/panel ikon, atau
  klik `^` lagi. Kalau "selalu tampilkan semua ikon" aktif di Windows, panel tidak dibuka
  otomatis (Enter bisa membuka aplikasi lain);
  status jaringan, VPN, volume (gulir untuk mengubah), baterai → klik membuka Pengaturan cepat
  Windows (Win+A); jam → notifikasi & kalender (Win+N).
- Pulau memesan ruang di bawah layar (AppBar), jadi jendela yang dimaksimalkan tidak tertutup.
  Saat layar penuh, pulau disembunyikan.

**Pengaman taskbar asli.** Taskbar Windows hanya disembunyikan; pengaturan "sembunyikan
taskbar otomatis" milik Anda dicatat dulu di `state\taskbar.json`, lalu dipulihkan oleh:
aplikasi saat keluar, **Ctrl+Alt+Shift+T** (darurat), peluncur saat aplikasi crash, boot saat
Olympus dibuka lagi, dan installer/uninstaller. Manual: `pythonw.exe boot.pyw --restore-taskbar`.

Monitor: bawaan **semua monitor** (pulau di setiap layar, taskbar asli di semua layar disembunyikan); bisa diganti **Monitor utama saja** dari menu **Monitor taskbar**. Setiap pulau menampilkan semua aplikasi. Ikon tray aplikasi lain lewat tombol `^`.

Uji manual setelah memasang:
1. Putar lagu di Spotify atau video YouTube. Notch menampilkan sampul dan equalizer.
2. Arahkan kursor ke notch. Kartu media terbuka; coba putar/jeda dan maju.
3. Maksimalkan browser. Notch jadi garis tipis dan tab di tengah atas bisa diklik.
4. Diamkan kursor di tepi atas tengah. Notch muncul; gerakkan kursor menjauh, notch kembali jadi garis.
5. Tekan F11 di browser. Notch hilang; tekan F11 lagi, notch kembali.

Gambar keadaan notch tanpa Windows: `QT_QPA_PLATFORM=offscreen python scripts/render_notch.py keluaran/`.

## Cara kerja singkat

```
pythonw boot.pyw  ─►  versions\<current>\launcher  ─►  versions\<current>\app
   │                      │
   │                      └─ cek / ambil / verifikasi tag rilis lewat dulwich
   └─ pasang "pending", hitung kegagalan, rollback kalau versi baru gagal 2x
```

- **boot.pyw** tidak pernah diperbarui. Ia hanya memakai pustaka standar Python.
- Setiap versi disalin utuh ke `versions\vX.Y.Z\` dan tidak pernah ditimpa.
  Pergantian versi dilakukan dengan mengganti penunjuk `state\current` secara atomik.
- Update hanya diterima kalau semua syarat ini terpenuhi:
  1. Nama tag berbentuk `vX.Y.Z` dan lebih tinggi dari versi sekarang (downgrade ditolak).
  2. Tag beranotasi dengan tanda tangan SSH Ed25519 dari kunci yang disematkan di peluncur.
  3. Nama tag di dalam objek tag sama dengan nama ref-nya.
  4. SHA-256 seluruh file sama dengan nilai `manifest-sha256` di pesan tag.
  5. Tidak ada symlink, submodule, atau nama file yang tidak aman di Windows.
- Versi yang gagal dua kali sebelum dinyatakan sehat (20 detik berjalan) di-rollback,
  dicatat di `state\bad.json`, dan tidak ditawarkan lagi.

## Struktur repo

| Folder | Isi |
|---|---|
| `boot/boot.pyw` | Boot: pilih versi, jalankan, rollback |
| `launcher/olympus_launcher/` | Peluncur: `fetch`, `sshsig`, `gitobj`, `manifest`, `update`, `state`, `watchdog`, `tagging` |
| `app/olympus/` | Aplikasi (tahap 1: tray placeholder, pengaturan, log, klien update) |
| `tests/` | Tes pytest: unit, update end-to-end, boot, aplikasi, integrasi |
| `scripts/dev_trial.py` | Uji coba lokal alur update dan rollback |
| `keys/allowed_signers` | Kunci publik rilis (masih kosong di tahap 1) |
| `release.json` | Runtime yang dibutuhkan versi ini |

## Menjalankan tes

```
python -m pip install -r requirements/dev.txt
python -m pytest -q
```

Tes GUI memakai Qt offscreen. Di Linux jalankan dengan `QT_QPA_PLATFORM=offscreen`.
Setiap push juga dites otomatis oleh GitHub Actions di Linux dan Windows.

## Uji coba manual tahap 1 (Windows)

Uji coba ini memakai kunci uji dan remote lokal. GitHub dan kunci asli belum dipakai.

**1. Siapkan Python dan kodenya**

- Laptop dengan Git:
  ```
  git clone https://github.com/ProjectTara/Olympus.git
  cd Olympus
  ```
- PC kantor tanpa Git: unduh ZIP dari halaman repo (**Code** lalu **Download ZIP**), lalu ekstrak.

Lalu pasang dependensi. Di PC kantor, pakai Python embeddable yang sudah ada
(misalnya `%USERPROFILE%\python312\python.exe`) sebagai pengganti `python`:

```
python -m pip install -r requirements/runtime.txt
```

**2. Pasang versi uji v1.0.0**

```
python scripts\dev_trial.py setup
python scripts\dev_trial.py jalankan
```

Yang diharapkan: ikon Olympus muncul di tray. Arahkan kursor ke ikon: tooltip menampilkan
`Olympus v1.0.0`.

**3. Uji update**

Buka terminal kedua di folder yang sama:

```
python scripts\dev_trial.py release v1.0.1
```

Klik kanan ikon tray, pilih **Cek update**, jawab **Yes** dua kali.

Yang diharapkan: aplikasi menutup lalu terbuka lagi, dan tooltip menjadi `Olympus v1.0.1`.

**4. Uji rollback**

```
python scripts\dev_trial.py release v1.0.2 --rusak
```

Pilih **Cek update** lalu jawab **Yes** dua kali lagi. Versi v1.0.2 sengaja gagal saat start.

Yang diharapkan:
- Muncul pesan "Olympus v1.0.2 gagal dijalankan. Dikembalikan ke v1.0.1."
- Tooltip kembali `Olympus v1.0.1`.
- **Cek update** menjawab "sudah versi terbaru", karena v1.0.2 sudah ditandai buruk.

**5. Periksa status dan log**

```
python scripts\dev_trial.py status
```

Log ada di `dev-home\logs\` (`boot.log`, `launcher.log`, `olympus.log`).

Untuk mengulang dari awal: `python scripts\dev_trial.py setup --ulang`.

## Rencana tahap berikutnya

1. **Tahap 1 (selesai):** boot, peluncur, update lewat Git, rollback, tes.
2. **Tahap 2 (selesai):** notch kecil, kartu media (Windows SMTC), mode Mengalah.
3. **Tahap 3:** notch besar dengan tab, dan taskbar tiga pulau.
4. **Tahap 4:** CI rilis, `scripts/release.py`, kunci asli, runtime, `Olympus-Setup.exe`,
   dan `Olympus-portable.zip`.

## Rilis resmi

Rilis resmi adalah tag `vX.Y.Z` yang ditandatangani di perangkat pemilik kunci. Panduan lengkap: [`docs/RILIS.md`](docs/RILIS.md).

## Lisensi

MIT, lihat [LICENSE](LICENSE).

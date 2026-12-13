# Olympus

Notch (seperti MacBook) dan taskbar pengganti untuk Windows. Berjalan tanpa hak admin,
di folder pengguna, dan diperbarui lewat Git ke tag rilis yang ditandatangani.

> **Status: tahap 1 dari 4.** Isinya boot, peluncur, update lewat Git, rollback, dan tes.
> Aplikasinya masih placeholder: ikon tray dengan menu **Cek update**.
> Notch dan taskbar dibangun di tahap 2 dan 3.

## Installer pratinjau

Setiap push ke `main` membuat prerelease **pratinjau** di halaman
[Releases](https://github.com/ProjectTara/Olympus/releases/tag/pratinjau):

- `Olympus-Setup-v0.1.0-pratinjau.exe`: dipasang per pengguna ke `%LOCALAPPDATA%\Olympus`, tanpa admin.
- `Olympus-portable-v0.1.0-pratinjau.zip`: ekstrak ke mana saja, lalu jalankan `Olympus.cmd`.
- `SHA256SUMS.txt`: hash untuk mencocokkan unduhan.

Ini bukan rilis resmi. Exe belum ditandatangani, dan update dari GitHub ditolak sampai
kunci rilis asli ditambahkan di tahap 4. Versi pratinjau perlu dipasang ulang setelah itu.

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
2. **Tahap 2:** notch kecil dan kontrol media (Windows SMTC).
3. **Tahap 3:** notch besar dengan tab, dan taskbar tiga pulau.
4. **Tahap 4:** CI rilis, `scripts/release.py`, kunci asli, runtime, `Olympus-Setup.exe`,
   dan `Olympus-portable.zip`.

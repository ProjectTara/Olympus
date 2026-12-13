# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/).
Versi mengikuti tag `vMAJOR.MINOR.PATCH`.

## [Belum dirilis]

### Ditambahkan
- Notch kecil di tengah atas layar dengan sampul dan equalizer, dan kartu media saat
  di-hover/diklik (judul, artis, sumber, progres, mundur / putar-jeda / maju) lewat Windows SMTC.
- Mode Mengalah: notch jadi garis 4 px yang klik-tembus saat jendela aktif menyentuh
  area notch, zona panas di tepi atas, dan sembunyi otomatis saat layar penuh.
- Menu tray: Tampilkan notch dan Perilaku notch (Mengalah / Selalu di atas).
- Installer dan uninstaller menutup Olympus yang sedang berjalan: menulis
  `state/quit-request` (aplikasi keluar rapi, boot tidak mengulang), lalu menghentikan paksa
  kalau perlu. Diuji otomatis di CI: pasang, upgrade saat berjalan, uninstall.
- Installer pratinjau menulis `state/pending`, jadi pasang di atas versi lama tetap bisa rollback.
- Boot (`boot/boot.pyw`): memasang versi pending secara atomik, mencoba ulang sekali,
  lalu rollback ke versi sebelumnya kalau versi baru gagal dua kali sebelum sehat.
- Peluncur (`olympus_launcher`):
  - cek dan ambil tag rilis lewat dulwich (depth 1),
  - verifikasi tanda tangan SSH Ed25519 (format SSHSIG),
  - tolak tag yang diganti nama, downgrade, dan versi yang pernah gagal,
  - verifikasi manifest SHA-256 sebelum folder versi diberi nama final,
  - watchdog yang memunculkan lagi taskbar asli saat aplikasi berhenti.
- Aplikasi placeholder: ikon tray dengan Cek update, Buka folder log, dan Keluar.
- `scripts/dev_trial.py` untuk uji coba lokal update dan rollback, tanpa Git CLI.
- Installer pratinjau (`Olympus-Setup-...-pratinjau.exe`) dan zip portable, dibuat GitHub Actions
  dengan Python embeddable 3.12.10, diuji asap di runner, lalu dicek bisa diunduh publik.
- Tes pytest (unit, update end-to-end, boot, aplikasi, integrasi) dan CI GitHub Actions
  di Linux dan Windows.

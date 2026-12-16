# Daftar cek uji pratinjau (sebelum rilis resmi)

Uji di laptop yang dipakai sehari-hari, dengan versi pratinjau terbaru:

```powershell
$env:OLYMPUS_SUMBER = 'https://github.com/ProjectTara/Olympus/releases/download/pratinjau'; irm "$env:OLYMPUS_SUMBER/pasang.ps1" | iex
```

Pakai Olympus seperti biasa minimal satu jam kerja, lalu cek:

1. Menu tray menampilkan versi `vX.Y.Z-pratinjau.N` yang sama dengan judul rilis pratinjau.
2. Menu Mulai: buka, ketik mencari, gulir sampai bawah. Tidak ada jeda, ikon muncul bertahap.
3. Tombol Win di keyboard (kalau diaktifkan): mengetik di aplikasi lain tetap lancar.
4. Daya: Kunci, Keluar akun, Mulai ulang (batal di konfirmasi), pesan galat terbaca kalau ditolak.
5. Pulau taskbar: klik pin, buka aplikasi, `^` ikon tersembunyi, di semua monitor.
6. Notch: media, jam, rak file, clipboard.
7. Pindah jaringan (Wi-Fi/VPN nyala-mati) dan tidur/bangun laptop: Olympus tetap merespons.
8. Taskbar Olympus: ukuran Kecil/Sedang/Besar, posisi kiri/tengah, sembunyikan otomatis
   (muncul di tepi bawah semua monitor), jam detik. Jendela maksimal tidak tertutup pulau.
9. Ikon tajam di 125%/150%; Ganti ikon lalu Kembalikan ikon asli.
10. Tray > "Salin info untuk laporan masalah", tempel di Notepad: baris "Macet tercatat: 0 kali".

Kalau ada poin yang gagal: salin info laporan (poin 10), kirim ke chat, dan JANGAN rilis.
`scripts/release.py` meminta versi dari poin 1 dan konfirmasi daftar cek ini sebelum menandatangani.

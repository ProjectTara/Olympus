# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/).
Versi mengikuti tag `vMAJOR.MINOR.PATCH`.

## [Belum dirilis]

### Diubah (rapikan tampilan)
- Pusat Kontrol: ikon garis menggantikan emoji (speaker, kecerahan, pengaturan); ubin Wi-Fi,
  VPN, Bluetooth, Mode fokus berikon dengan judul tebal dan status redup; tinggi panel menyusut
  kalau baris kecerahan hilang (tanpa celah).
- Scrollbar dan tooltip gelap di seluruh Olympus (Pengaturan, daftar, nama ikon taskbar).
- Notch besar: tab Musik menampilkan 3 baris lirik (karaoke) bila liriknya ketemu; tab Sistem
  memakai label kecil redup dan nilai tebal ("Disk C: kosong · 120,4 / 256,0 GB", tidak
  terpotong); tab Clip menulis waktu kecil redup di bawah isi; tab Timer rata tengah; Rak
  menulis "(hilang)" di baris kedua.
- Menu Mulai: judul bagian seragam ("SEMUA APLIKASI · 12"), baris Terakhir dibuka sejajar
  dengan kolom daftar (maks 5), huruf yang cocok tetap terbaca di baris terpilih.
- Pratinjau jendela: lebar kartu mengikuti bentuk jendela (tinggi tetap) dan bertepi tipis.
- Strip Pesan ruang: emoji petir diganti teks "mengisi".

### Ditambahkan (animasi minimalkan seperti macOS)
- Pengaturan > Taskbar > Animasi minimalkan: Scale (bawaan; jendela mengecil sambil meluncur
  ke ikonnya, 300 ms), Genie (sisi bawah menyempit lalu tersedot ke ikon, 450 ms), atau
  Bawaan Windows. Gambar jendelanya diambil langsung dari DWM (seperti pratinjau taskbar).
- Olympus menjawab posisi ikon ke Windows (HSHELL_GETMINRECT), jadi animasi Windows ke tombol
  taskbar yang tersembunyi tidak muncul lagi.
- Buka kembali lewat ikon Olympus (atau pratinjaunya): animasinya dibalik, jendela keluar dari
  ikon lalu dipulihkan di akhir animasi. Gambarnya dari saat diminimalkan (4 jendela terakhir,
  maksimal 30 menit). Lewat Alt+Tab, notifikasi, atau aplikasinya sendiri jendela tetap
  langsung muncul (Olympus tidak bisa menahan jendela aplikasi lain).
- Ikut setelan "Efek animasi" Windows: kalau dimatikan, animasi Olympus juga mati.
- Jendela tidak lagi terlihat dobel saat diminimalkan atau dibuka kembali: animasi bawaan
  Windows ("Animate windows when minimizing and maximizing") ikut berjalan ke ikon Olympus,
  jadi dimatikan selama taskbar Olympus memakai Scale atau Genie. Hanya untuk sesi ini;
  pilihan pengguna di Windows tidak diubah dan dikembalikan saat Olympus keluar atau saat
  memilih "Bawaan Windows". Selama itu animasi maksimalkan bawaan Windows juga tidak jalan.
- Akhir buka kembali tidak lagi "meloncat": animasi memakai posisi jendela yang sebenarnya,
  dicatat saat Windows menanyakan tujuan animasi (jendela masih di tempatnya), bukan posisi
  "normal" GetWindowPlacement yang salah untuk jendela yang di-snap. Tepi tak terlihat
  jendela dibuang berdasarkan kotak terlihat dari DWM, bukan tebakan warna gelap (tema gelap
  seperti Telegram tidak ikut terpotong).
- Kalau jendela ternyata dipulihkan di tempat lain dari gambar animasinya, gambar yang
  ditahan di akhir langsung dipindah ke jendela asli dan simpanannya diperbaiki. Posisi tiap
  animasi dicatat di log untuk pemeriksaan.
- Gambar jendela untuk animasi tidak lagi diregangkan: gambar DWM berukuran bagian jendela
  yang terlihat (tanpa bingkai tak terlihat, mis. 510x908 untuk jendela 524x915), dulu
  ditarik ke kotak luar lalu dipotong, jadi isinya bergeser dan memendek. Sekarang diambil
  1:1 di posisi bagian terlihat.
- Tidak ada lagi salinan jendela yang sempat muncul di samping jendela asli tepat di akhir
  buka kembali: kanvas animasi dikosongkan di tempat dulu, baru dipindah keluar layar
  (dulu dipindah/dikecilkan selagi masih berisi gambar jendela).
- Animasi lebih halus: gambar jendela diambil sekali, lalu digambar di satu kanvas tembus
  pandang yang mengikuti refresh layar (DwmFlush). Genie digambar per baris layar di posisi
  pecahan dengan tepi halus, dan bagian yang tergencet memakai salinan gambar yang sudah
  diperkecil, jadi corongnya mulus tanpa tangga atau kedip. Scale juga di posisi pecahan dan
  memudar saat masuk ke ikon. Jendela animasi disiapkan sejak Olympus mulai (tanpa
  kedip di awal). Tepi hitam bingkai tak terlihat Windows 11 dibuang dari gambarnya.

### Diperbaiki (taskbar)
- Ikon aplikasi yang tidak disematkan tidak lagi bertukar tempat setiap kali fokus pindah
  (Windows memberi jendela dalam urutan tumpukan). Urutannya tetap: yang dibuka lebih dulu di
  depan; jendela dalam satu aplikasi dan di pratinjau juga tetap urut.

### Diperbaiki (boot.pyw, hanya instalasi baru)
- Restart karena update tidak lagi dihitung "restart beruntun": boot hanya berhenti kalau
  Olympus berhenti/restart 6 kali berturut-turut dalam waktu singkat (masing-masing < 2 menit).
  Sebelumnya 6 update dalam satu sesi Windows membuat Olympus berhenti dan harus dibuka manual.
  `boot.pyw` tidak diperbarui lewat update: berlaku setelah dipasang ulang lewat Setup atau
  `pasang.ps1` (pengaturan dan pin tetap).

### Diperbaiki (notch besar)
- Animasi buka/tutup notch besar: isinya memudar masuk di 10% terakhir animasi buka dan keluar
  di awal animasi tutup. Sebelumnya isi tampil penuh sejak jendela 60% terbuka, jadi terlihat
  terpotong dan bergeser.

### Diperbaiki (hasil pemeriksaan menyeluruh setelah v1.1.4)
- Program Windows (PowerShell, netsh, explorer) dijalankan dengan path lengkap dari folder
  Windows, bukan nama saja, supaya exe palsu di folder kerja atau folder aplikasi tidak ikut
  terjalankan.
- Nama Wi-Fi dengan huruf non-ASCII (mis. "Café") terbaca benar: keluaran netsh memakai code
  page konsol.
- Ikon tidak masuk kelompok aplikasi yang salah setelah lama menyala: catatan exe per nomor
  proses dibuang saat proses tidak punya jendela lagi (Windows memakai ulang nomor proses).
- Pencarian lirik satu per satu: melewati banyak lagu dengan cepat (atau jaringan kantor yang
  memblokir lrclib.net) tidak lagi menumpuk permintaan yang menunggu batas waktu dan memakai
  thread latar bersama. Jawaban lrclib dibatasi 2 MB.
- Menu Mulai > Terakhir dibuka tidak menampilkan aplikasi yang sudah dihapus, dan aplikasi yang
  gagal dibuka tidak dicatat.
- Volume: pembungkus Core Audio dibuat sekali (sebelumnya tiap 1,5 detik selama Pusat Kontrol
  terbuka).
- Log "minta perhatian" ditulis sekali per kedipan baru, tidak setiap kedip.

## [1.1.4] - 2026-12-27

### Ditambahkan (notch)
- Pilihan **Bentuk** di Pengaturan > Notch: Notch (menempel di tepi atas) atau Dynamic Island
  (mengambang 9 px di bawah tepi, membulat penuh). Fungsi keduanya sama; Mengalah, layar
  penuh, kartu, dan notch besar tetap berlaku.
- **Lirik lagu** di dalam notch: sampul | baris lirik | equalizer. Lebar notch mengikuti
  panjang baris dan beranimasi saat baris berganti; bagian yang sudah dinyanyikan menyala
  putih (karaoke). Jam disembunyikan selama ada baris lirik dan kembali saat jeda/tanpa lirik.
- Kartu lagu (diarahkan/diklik) memuat 3 baris: sebelumnya, sekarang (karaoke), berikutnya.
- Lirik tersinkron dari lrclib.net: hanya judul, artis, album, dan durasi yang dikirim; lirik
  tidak disimpan ke disk. Tidak ketemu atau offline: notch seperti biasa. Bisa dimatikan
  (Pengaturan > Notch > Lirik lagu).

### Diubah (hemat RAM/CPU)
- Taskbar membaca daftar jendela saat Windows memberi tahu (pesan shell: jendela dibuat,
  ditutup, aktif, judul berubah), bukan lagi tiap 600 ms. Pembacaan berkala tinggal cadangan
  tiap 1,5 detik (600 ms kalau pesan shell tidak tersedia).
- Equalizer notch tidak digambar ulang saat notch Mengalah (garis tipis); zona panas Mengalah
  dicek tiap 100 ms (sebelumnya 50 ms).
- Timer halaman Musik dan Timer di notch besar hanya jalan saat halamannya tampil.
- Simpanan ikon dibatasi 160 gambar (~6 MB); yang paling lama tidak dipakai dibuang.
- "Salin info untuk laporan masalah" dan penanda 30 menit di `crash.log` mencatat RAM pribadi
  (sama dengan kolom Memori di Task Manager; peluncur dihitung terpisah) dan rata-rata CPU.

### Ditambahkan (Menu Mulai)
- Beranda Menu Mulai: baris **Disematkan** (pin taskbar) dan **Terakhir dibuka** (6 aplikasi
  terakhir dari Menu Mulai, disimpan di `state/terakhir.json`), lalu tombol huruf A–Z untuk
  melompat di daftar semua aplikasi.
- Hasil pencarian tampil sebagai baris; bagian nama yang cocok ditebalkan dengan warna aksen.

### Ditambahkan (taskbar)
- **Pusat Kontrol** Olympus: klik Wi-Fi / volume / baterai di pulau kanan. Slider volume
  (langsung, Core Audio), slider kecerahan (layar laptop), nama speaker (membuka pengaturan
  suara), ubin Wi-Fi (nama jaringan), VPN, Bluetooth, Mode fokus (membuka halaman Pengaturan
  Windows-nya), baterai, dan jalan ke Pusat Tindakan Windows. Ikut kaca buram dan warna aksen.
- Ikon berdenyut oranye saat aplikasinya minta perhatian (pesan masuk, unduhan selesai; pesan
  shell HSHELL_FLASH), garis bawahnya ikut oranye. Berhenti saat jendelanya dibuka. Tanpa
  animasi Windows: menyala tetap tanpa berdenyut.

### Diperbaiki (ikon minta perhatian)
- Aplikasi yang berkedip lewat jendela tersembunyi (Electron: Claude, Discord, Teams) kini ikut
  berdenyut: kedipan diarahkan ke jendela aplikasi yang sama di taskbar. Sebelumnya kedipan itu
  dibuang. Membuka salah satu jendela aplikasi menghentikan denyutnya.
- Log mencatat "minta perhatian: <aplikasi>" untuk memeriksa aplikasi yang tidak berdenyut.

### Diperbaiki (pratinjau jendela)
- Jendela tidak bisa ditutup dari pratinjau: kini ada tombol × di pojok kanan atas pratinjau
  yang disorot (merah saat diarahkan). Klik tengah tetap menutup.
- Tutup jendela memakai perintah yang sama dengan tombol × jendela (SC_CLOSE). Kalau jendela
  masih terbuka 1,5 detik kemudian, Olympus memberi tahu alasannya: aplikasi yang berjalan
  sebagai administrator tidak bisa ditutup oleh program biasa (aturan keamanan Windows).

## [1.1.3] - 2026-12-25

### Diperbaiki (Menu Mulai)
- Enter tidak membuka aplikasi setelah memilih dengan tombol panah: Enter di daftar kini membuka
  ikon yang disorot. Mengetik saat sorotan di daftar langsung masuk ke kotak cari.

### Tampilan (tahap 3: seret untuk urutkan pin)
- Tahan ikon tersemat lalu seret ke kiri/kanan: ikon terangkat mengikuti kursor, ikon lain
  menyingkir halus, urutan tersimpan saat dilepas. Aplikasi yang tidak disematkan tidak ikut
  diseret; geseran kecil (< 6 px) tetap dihitung klik.

### Tampilan (tahap 2: jendela Pengaturan dan kaca buram)
- Jendela **Pengaturan** (Tray > Pengaturan…): Umum, Notch, Taskbar, Menu Mulai, Tampilan,
  Perangkat ini, Update. Sakelar dan pilihan langsung berlaku. Menu tray kini ringkas
  (Pengaturan, Cek update, Salin info, Keluar); klik kanan pulau kanan tetap punya pilihan
  cepat taskbar plus "Semua pengaturan…".
- Opsi **Kaca buram (acrylic)** di Pengaturan > Tampilan untuk pulau taskbar dan Menu Mulai
  (bawaan mati). Kalau Windows menolak, latar tetap solid.

### Tampilan (tahap 1: lebih mulus dan serasi)
- Warna aksen ikut "Warna aksen" Windows (dicek tiap 5 detik; dicerahkan bila terlalu gelap
  untuk latar gelap): tombol Mulai, penanda aplikasi aktif, notch (timer, equalizer), Menu
  Mulai, menu, dan tombol wizard. Tidak ada lagi dua aksen berbeda (oranye notch, ungu taskbar).
- Menu Mulai naik sambil memudar saat dibuka (200 ms) dan turun lebih cepat saat ditutup
  (140 ms); bisa disela. Pratinjau jendela naik halus.
- Ikon taskbar membesar halus saat di-hover; aplikasi baru tumbuh di tempatnya dan pulau
  bergeser halus, tidak melompat. Penanda aplikasi aktif berupa garis warna aksen.
- Menu klik kanan, menu tray, dan menu Daya gelap dengan sorotan warna aksen; sudut membulat
  di Windows 11.
- Semua animasi mengikuti setelan "Efek animasi" Windows (mati: langsung tanpa animasi).
- Pratinjau jendela tidak lagi menempel di ikon pertama: saat kursor pindah ke ikon lain,
  pratinjau langsung ikut pindah; ditutup saat kursor ke aplikasi tanpa jendela atau keluar
  dari taskbar (kecuali naik ke pratinjau).

### Lain-lain
- Log tidak lagi mencatat "nama aplikasi dari Menu Mulai" tiap 10 menit, hanya saat jumlahnya berubah.

## [1.1.2] - 2026-12-22

### Diperbaiki (taskbar)
- Steam tampil sebagai "steamwebhelper" dan sempat dobel saat dibuka: jendela proses pembantu
  (nama exe berisi "helper") kini dikelompokkan ke aplikasi yang menjalankannya bila aplikasi itu
  ada di folder yang sama atau di atasnya (`Steam\steam.exe` menjalankan `Steam\bin\...\steamwebhelper.exe`).
  Game yang dijalankan Steam tetap ikon sendiri.
- Nama ikon aplikasi yang tidak disematkan diambil dari Menu Mulai ("Steam"), bukan nama file exe.
- Pin lama yang menunjuk exe pembantu dipindah ke exe induknya, juga saat aplikasinya belum
  dibuka (induk dicari di antara aplikasi Menu Mulai lewat folder).

## [1.1.1] - 2026-12-20

### Diperbaiki (layar penuh)
- Pulau taskbar (dan notch) tetap tampil di atas video layar penuh di browser: jendela yang
  sebelumnya dimaksimalkan tetap tercatat "maksimal" saat layar penuh, jadi dikira jendela
  maksimal biasa. Kini layar penuh = menutupi monitor dan (tidak maksimal atau tanpa bilah judul).

### Diperbaiki (notifikasi)
- Notifikasi berjudul "Python": Olympus kini punya identitas aplikasi sendiri
  (AppUserModelID `ProjectTara.Olympus`) dengan nama dan logo yang didaftarkan di registri
  pengguna (HKCU, tanpa admin). Dihapus lagi saat Olympus dihapus.

### Ditambahkan
- Tray > Perangkat ini > **Ikut versi pratinjau**: Cek update juga menawarkan versi pratinjau
  (tetap wajib bertanda tangan). Dilepas: tidak turun versi, menunggu rilis resmi berikutnya.
  Pilihan ini per perangkat (tidak ikut ekspor pengaturan).
- Lisensi MIT (`LICENSE`), syarat tanda tangan kode gratis untuk proyek open source.

### Diubah
- Daftar aplikasi Store dibaca lewat shell Windows (AppsFolder), tanpa PowerShell; Get-StartApps
  hanya cadangan. Di PC kantor yang membatasi PowerShell, ikon dan pin aplikasi Store tetap jalan.
- `release.py` menunggu CI selesai (maks 20 menit) alih-alih langsung berhenti.
- `crash.log` diberi penanda waktu (setiap 30 menit, saat keluar, dan saat peluncur melihat
  aplikasi berhenti tidak normal). Alasan taskbar dinyalakan/disusun ulang/dimatikan dicatat.
- Panggilan Windows yang mengembalikan handle wajib punya restype (dicek tes); FindWindowW/
  FindWindowExW di peluncur dan boot diperbaiki.

### Diperbaiki
- `release.py` tidak lagi berhenti dengan "CI masih in_progress" setelah menandatangani
  pratinjau: push tag tidak menjalankan CI ulang, dan hanya run dari cabang main yang dihitung.

## [1.1.0] - 2026-12-18

Diuji sebagai build pratinjau `v1.1.0-pratinjau.N` di laptop sehari-hari. Termasuk
perbaikan v1.0.2 (tidak dirilis terpisah).

### Diperbaiki
- Olympus (dan keyboard) bisa macet saat Menu Mulai dibuka: ikon diambil dari shell Windows
  di thread GUI, dan hook tombol Win ikut menunggu thread itu sehingga setiap ketikan di
  seluruh Windows tersendat. Ikon kini dimuat di thread latar (huruf tampil dulu), dan hook
  tombol Win berjalan di thread sendiri.
- `scripts/diag_ikon.py`: diagnosa ikon berbintik (mis. ChatGPT) di perangkat pengguna.
- Pin aplikasi Store (mis. Claude) tidak bisa dibuka setelah aplikasinya update: folder
  `WindowsApps\<paket>_<versi>` berganti, path exe di pin basi. Exe aplikasi Store kini dibuka
  lewat `shell:AppsFolder\<AppID>` (selalu versi terpasang), pin diperbarui ke bentuk itu,
  dan aplikasi Store dikenali per keluarga paket sehingga titik "sedang berjalan" tetap cocok.
- Aplikasi Store (mis. Claude, ChatGPT) tampil dengan ikon jendela umum (kotak putih bergaris
  biru): ikon diambil dari exe di WindowsApps, yang tidak diberikan Windows. Kini lewat
  `shell:AppsFolder\<AppID>`, sama dengan Menu Mulai.
- Pin yang gagal dibuka kini memberi pesan (dengan saran Lepas sematan), bukan diam saja.
- Saat PC dimatikan, dimulai ulang, atau keluar akun, Windows menghentikan Olympus sebelum
  taskbar asli dikembalikan. Kini Olympus mengembalikan taskbar asli (dan sembunyi otomatis
  aslinya) begitu Windows memastikan sesi berakhir (`WM_ENDSESSION`, ditangani jendela
  tersembunyi Olympus sendiri sebelum pesan dijawab); kalau mati dibatalkan,
  tidak ada yang berubah. Boot tidak lagi menghitung penghentian oleh Windows sebagai gagal,
  jadi mematikan PC segera setelah Olympus mulai tidak memicu kembali ke versi sebelumnya.
- Sisa pekerjaan lambat dipindah dari thread GUI ke thread latar: tombol Daya (`shutdown.exe`
  bisa menunggu 15 detik), membuka aplikasi dari pulau, Menu Mulai, dan rak file (path
  jaringan), status IP/VPN/baterai di pulau dan strip, serta pembacaan ulang Start Menu.
- Rak file: file di drive jaringan tidak lagi diperiksa atau diambil ikonnya di thread GUI.
- Log tidak lagi menulis "mengimpor N pin" setiap kali Olympus mulai.
- Macet 4,6 detik (laporan 17 Des): status adaptor jaringan (VPN) dibaca psutil sambil
  memegang GIL Python, sehingga thread GUI ikut berhenti walau pembacaannya di thread latar.
  Di Windows kini lewat `GetIfTable2` dengan ctypes (GIL dilepas), lihat `sysinfo/netif.py`.
- Ikon pecah/bergerigi (terutama ikon yang tidak bulat) dan berbintik (garis tipis): ikon
  besar dari Windows kini diperkecil sekali dengan rata-rata area tepat ke ukuran piksel
  layar, bukan diperkecil saat menggambar. Berlaku di pulau taskbar dan Menu Mulai.

### Ditambahkan
- Pengawas macet: kalau tampilan tidak merespons lebih dari 3 detik, posisi kode setiap
  thread dicatat di `olympus.log`. Crash tingkat Windows dicatat di `logs/crash.log`.
- Peluncur menghentikan Olympus yang macet 60 detik: sebelum versi dinyatakan sehat dihitung
  gagal (bisa kembali ke versi sebelumnya), sesudahnya dimulai ulang. Tidur/hibernasi laptop
  tidak dihitung macet.
- Tray > "Salin info untuk laporan masalah": versi, Windows, monitor, pengaturan, jumlah macet,
  dan akhir log, dengan nama pengguna dan nama komputer disamarkan.
- Build pratinjau bernomor (`v1.1.0-pratinjau.N`): bisa dipasang dengan `pasang.ps1`, dan rilis
  resmi v1.1.0 menggantikannya lewat update biasa.
- CI Windows: uji beban (300 pintasan, pintasan jaringan putus, ikon shell asli) dan aplikasi
  asli 45 detik dengan taskbar dan tombol Win aktif; gagal kalau tampilan macet.
- `scripts/release.py` hanya menandatangani commit yang build pratinjaunya sudah diuji tangan
  (versi di tray laptop uji harus cocok) dan daftar cek `docs/UJI-PRATINJAU.md` lolos.
- Taskbar Olympus (tray, atau klik kanan pulau kanan): ukuran Kecil/Sedang/Besar (ruang bawah
  54/64/74 px; celah ke jendela maksimal hanya 2 px), posisi ikon tengah atau kiri, sembunyikan otomatis (muncul saat kursor di tepi
  bawah), jam pakai detik. Berlaku langsung tanpa restart.
- Ganti ikon: klik kanan ikon > Ganti ikon… (file .png/.ico/.exe/.dll atau ikon bawaan Windows),
  Kembalikan ikon asli. Hanya tampilan di Olympus; aplikasi yang dibuka tetap sama. Ikon
  disalin ke `config\ikon\` dan ikut ekspor/impor pengaturan.
- Pratinjau bertanda tangan: `scripts/release.py --pratinjau` menandatangani build pratinjau
  (tag `vX.Y.Z-pratinjau.N`). Instalasi pratinjau lalu cukup Tray > Cek update. Instalasi resmi
  tidak pernah menerima tag pratinjau.

## [1.0.1] - 2026-12-15

### Ditambahkan
- Pasang dengan satu perintah PowerShell (`pasang.ps1`): unduh rilis resmi terbaru, cocokkan
  SHA-256, pasang ke folder pengguna tanpa admin dan tanpa exe, shortcut Start Menu, jalankan.
  Perintah yang sama untuk update manual; Start Menu > Hapus Olympus untuk menghapus.
- Link unduh tetap: `releases/latest/download/Olympus-Setup.exe`, `Olympus-portable.zip`,
  `pasang.ps1`.
- Ekspor/impor pengaturan (tray > Perangkat ini): pengaturan dan pin dalam satu file JSON; pin
  yang aplikasinya tidak ada di perangkat baru dilewati.
- Wizard pertama kali di perangkat baru: notch, taskbar, jalan saat masuk Windows, atau impor
  pengaturan dari perangkat lain.
- Tray > Perangkat ini > Jalankan saat masuk Windows (registry pengguna, tanpa admin).

### Diperbaiki
- Menu Mulai > Daya > Matikan / Mulai ulang / Keluar akun tidak berjalan. Konfirmasi kini tampil
  di dalam panel (bukan dialog terpisah), perintah memakai `shutdown.exe` dengan path lengkap lalu
  `ExitWindowsEx` sebagai cadangan, dan kalau Windows menolak, alasannya ditampilkan di panel.
- Ikon pecah/buram di pulau dan Menu Mulai: ikon kini diambil 96 px dari shell Windows lalu
  diperkecil halus (tajam di layar 125%/150%). Ikon aplikasi Store dengan alfa lurus tidak lagi
  berbintik, dan ikon gelap (mis. logo hitam) diberi pelat terang supaya terlihat di panel gelap.
- Logo Olympus digambar vektor di setiap ukuran (tray, wizard, dialog) dan dipakai juga untuk
  shortcut, Settings > Apps, dan installer (`olympus.ico`), menggantikan ikon Python.
- Menu Mulai: alat admin (Event Viewer, Component Services, dll.) digabung jadi satu entri
  **Alat Windows**; daftar penuh tidak lagi menyorot aplikasi pertama, dan Enter di kotak cari
  kosong tidak membuka apa pun.
- Pemasangan lewat `pasang.ps1` kini terdaftar di Settings > Apps (bisa dihapus dari sana).
- Installer tidak lagi menawarkan shortcut Startup sendiri (diatur wizard/menu tray), dan
  uninstall menghapus nilai "jalan saat masuk Windows".
- Olympus yang dibuka dua kali (autostart + shortcut) menjalankan dua notch/taskbar, dan proses
  kedua memulihkan taskbar asli milik proses pertama. Sekarang boot, peluncur, dan aplikasi
  memakai mutex: proses kedua keluar tanpa menyentuh apa pun.

## [1.0.0] - 2026-12-14

Rilis resmi pertama. Mulai versi ini Olympus memperbarui dirinya sendiri hanya ke tag rilis
yang ditandatangani kunci pemilik (SSH Ed25519), dengan rollback otomatis kalau versi baru
gagal berjalan.

- Notch: kartu media, jam, notch besar bertab (Musik, Rak, Timer, Clip, Sistem), Live Activity,
  per monitor, mode Mengalah / Pesan ruang / Selalu di atas.
- Taskbar pengganti tiga pulau (beta, mati secara bawaan): Menu Mulai Olympus, pin yang
  mengikuti taskbar Windows, pratinjau jendela, tombol `^` untuk ikon tray, semua monitor.
- Update: tag bertanda tangan, manifest SHA-256, versi hanya naik, folder versi baru + ganti
  atomik, rollback; sertifikat HTTPS dari Windows (jaringan kantor).
- Instalasi per pengguna tanpa admin; runtime Python dengan hash paket terkunci.
- Instalasi pratinjau v0.x tidak bisa update otomatis ke versi ini: pasang sekali lewat Setup.

## Riwayat pratinjau (v0.1–v0.5.6, tidak dirilis resmi)

### Ditambahkan (tahap 4: rilis bertanda tangan)
- `scripts/release.py`: rilis dari laptop dengan `git tag -s` (SSH Ed25519, passphrase).
  Memeriksa repo bersih, versi naik, CHANGELOG, kunci tepercaya, CI hijau, manifest, lalu
  memverifikasi tag dengan kode peluncur sebelum push dan memastikan aset rilis bisa diunduh.
  Panduan: `docs/RILIS.md`.
- Workflow **Rilis** (tag `vX.Y.Z`): verifikasi tanda tangan seperti peluncur, lalu installer dan
  zip portable sebagai GitHub Release resmi. Installer pratinjau dan rilis memakai workflow
  bangun yang sama.
- Peluncur memakai sertifikat Windows (truststore) untuk HTTPS: jaringan kantor dengan
  inspeksi TLS tidak lagi membuat cek update gagal. Verifikasi tetap penuh.
- Runtime `py312-r3`: semua paket dipasang dengan hash terkunci (`requirements/runtime.lock`,
  `--require-hashes`), Python embeddable dicocokkan SHA-256 dan MD5 python.org.

### Diperbaiki (v0.5.6)
- Klik `^` kedua (atau hitung mundur habis) tidak menurunkan taskbar asli: selama taskbar
  autohide memegang fokus, Explorer terus menampilkannya. Sekarang panel ikon ditutup (Esc,
  hanya kalau fokus di shell) dan fokus dikembalikan ke jendela sebelumnya (atau desktop),
  lalu taskbar disembunyikan dan dicek ulang 300 ms kemudian.
- Pulau dinaikkan di atas taskbar asli saat `^` aktif, jadi tombol `^` tetap terlihat utuh.

### Diperbaiki (v0.5.5)
- Panel ikon tersembunyi (milik Windows) dipindah ke atas tombol `^`, tidak lagi di pojok kanan.
  Kalau Explorer mengembalikan posisinya, dicoba sekali lagi lalu dibiarkan.
- Status `^` tidak berakhir selama panel ikon masih terbuka, walau taskbar autohide sudah turun.
- Ikon pin tanpa tujuan file (mis. File Explorer) diambil dari shell Windows: tanpa panah
  pintasan.
- Diketahui: kotak fokus putih di ikon pertama panel tetap muncul (panel dibuka dengan
  keyboard: Win+B lalu Enter). Menghilangkannya butuh UI Automation; ditunda.

### Diperbaiki (v0.5.4)
- Tombol `^` tidak lagi membuat jendela dan pulau melompat 48 px: autohide tidak diubah,
  taskbar naik karena fokus Win+B dan menimpa pulau sebentar. Kalau taskbar tidak naik
  (pengaturan/versi Windows tertentu), cadangan lama dipakai otomatis (autohide mati
  sementara). Status `^` ikut selesai kalau taskbar sudah turun sendiri.
- Pemulihan taskbar (aplikasi, peluncur, boot, installer) kini mengembalikan autohide ke nilai
  asli dua arah; dulu pengguna yang memang memakai autohide bisa kehilangan pengaturannya
  kalau Olympus crash saat `^` aktif.
- Menu Mulai: aplikasi Store memakai ikon aslinya (shell Windows), bukan huruf.
- Menu Mulai: daftar langsung tampil, ikon dimuat bertahap (8 per 10 ms) dan disimpan, jadi
  pembukaan pertama tidak membeku walau aplikasinya ratusan.

### Diperbaiki (QA v0.5.3)
- Semua dialog berbahasa Indonesia ("Ya, matikan" / "Batal", "Unduh sekarang" / "Nanti", ...);
  tombol bawaan dialog Daya = Batal. Tes memastikan tidak ada lagi `QMessageBox` standar.
- Tombol `^`: satu status untuk semua monitor (dulu per pulau, bisa tidak sinkron); di monitor
  lain muncul petunjuk bahwa ikon tray dibuka di monitor utama.
- Tombol `^`: hitung mundur 20 detik berhenti selama kursor di taskbar asli, panel ikon
  tersembunyi, atau menu klik kanan ikon tray (dulu panel bisa tertutup saat masih dipakai).
- Tombol `^`: Enter setelah Win+B hanya ditekan kalau fokus benar di taskbar dan Windows
  memang punya tombol ikon tersembunyi.
- Pin yang dilepas dari taskbar Windows ikut dilepas di Olympus.
- Regresi upgrade dari v0.5.0/v0.5.1: pin yang dulu dilepas di Olympus tidak muncul lagi
  (migrasi pins.json format lama).
- Menu Mulai: kalau Windows menolak memberi fokus, panel diaktifkan ulang supaya ketikan masuk.

### Ditambahkan (QA v0.5.3)
- Opsi "Tombol Win membuka Menu Mulai Olympus" (mati secara bawaan): ketukan Win membuka Menu
  Mulai Olympus tanpa memunculkan taskbar asli; kombinasi Win+E, Win+L, dll. tidak berubah.

### Ditambahkan (tahap 3B)
- Menu Mulai Olympus: tombol Mulai/Cari membuka panel sendiri (cari aplikasi, semua aplikasi dari
  Start Menu + aplikasi Store, Pengaturan, Kunci, menu Daya: Keluar akun / Mulai ulang /
  Matikan dengan konfirmasi). Start Windows tetap ada lewat klik kanan tombol Mulai.
- Pin baru di taskbar Windows (mis. Steam) ikut muncul otomatis; pin yang dilepas di Olympus
  tidak diimpor ulang.
- Tooltip penjelasan untuk tombol Mulai, Cari, `^`, status, dan jam.
- Pulau taskbar di semua monitor (bawaan) atau monitor utama saja (menu "Monitor taskbar");
  taskbar asli di monitor lain ikut disembunyikan dan dipulihkan. Ikon pin memakai exe tujuan
  (tanpa panah pintasan).
- Taskbar tiga pulau (beta, mati secara bawaan): Mulai/Cari, aplikasi tersemat + terbuka dengan
  pratinjau DWM dan menu konteks, status + jam yang membuka panel Windows (Win+A / Win+N),
  tombol `^` untuk taskbar asli sementara. Memesan ruang bawah (AppBar).
- Pengaman: status autohide asli dicatat di state/taskbar.json dan dipulihkan oleh aplikasi,
  Ctrl+Alt+Shift+T, peluncur, boot (`--restore-taskbar`), dan installer/uninstaller.

### Diperbaiki
- Klik Mulai memunculkan taskbar asli yang sedang disembunyikan (Start Windows selalu melakukannya).
- Tombol `^` tidak terlihat berbuat apa-apa: sekarang mematikan autohide sementara, menampilkan
  taskbar asli, membuka ikon tersembunyi, dan kembali otomatis setelah 20 detik atau klik kedua.
- Teks tombol tab/Timer terpotong di Windows ("Hitung mundu"): teks tebal saat aktif dihapus.
- Kartu tab Sistem terpotong: 4 kolom, tinggi kartu mengikuti font, nilai panjang diringkas
  (lengkapnya di tooltip). Notch besar sedikit lebih besar (720×320).

### Ditambahkan
- Notch besar bertab: Musik, Rak (seret file masuk/keluar), Timer (hitung mundur/stopwatch,
  tampil di notch kecil), Clip (riwayat teks di memori, isi rahasia dilewati), Sistem (klik untuk
  menyalin, "Salin semua" untuk tiket). Dibuka dengan klik notch atau menyeret file ke notch.
- Live Activity: charger, baterai lemah, internet putus/kembali, VPN aktif/mati, timer selesai.
- Mode "Pesan ruang": strip 32 px (AppBar) yang memesan ruang di atas layar; peluncur melepas
  AppBar yang tertinggal kalau aplikasi crash.
- Menu: Live Activity dan Riwayat clipboard bisa dimatikan.
- Jam di notch (selalu / hanya saat tidak ada media / mati, opsi detik) dan kartu jam + tanggal
  berbahasa Indonesia saat tidak ada media.
- Notch per monitor (monitor utama atau semua monitor), mengikuti monitor yang dicolok/dicabut
  dan perubahan DPI. Layar penuh dideteksi per monitor; jendela dimaksimalkan bukan layar penuh.
- Niat hover: kartu terbuka setelah kursor diam ±0,3 detik; opsi "Hanya saat diklik".
- Klik kanan notch membuka menu pengaturan; petunjuk singkat saat pertama kali berjalan.
- Tombol putar/jeda langsung mengubah tampilan tanpa menunggu SMTC.
- Kartu media tanpa timeline menampilkan "Sedang diputar"/"Dijeda" dan jam, bukan bar kosong.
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

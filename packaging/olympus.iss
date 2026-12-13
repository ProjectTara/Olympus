; Installer Olympus (Inno Setup 6). Dipasang per pengguna, tanpa hak admin.
; Isi diambil dari build\Olympus yang dibuat packaging\build_preview.py.
; Kompilasi: ISCC.exe /DAppVersion=v0.1.0 packaging\olympus.iss

#ifndef AppVersion
  #define AppVersion "v0.0.0"
#endif

[Setup]
AppId={{44404FA4-0C69-4107-B90A-EF27C82A3357}
AppName=Olympus
AppVersion={#AppVersion}
AppVerName=Olympus {#AppVersion} (pratinjau)
AppPublisher=ProjectTara
AppPublisherURL=https://github.com/ProjectTara/Olympus
DefaultDirName={localappdata}\Olympus
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
OutputDir=..\dist
OutputBaseFilename=Olympus-Setup-{#AppVersion}-pratinjau
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=Olympus
UninstallDisplayIcon={app}\runtimes\base\pythonw.exe
CloseApplications=yes

[Messages]
WelcomeLabel2=Ini akan memasang Olympus {#AppVersion} (pratinjau) ke folder pengguna Anda.%n%nTidak butuh hak admin. Isi versi ini masih ikon tray untuk menguji boot dan update.

[Tasks]
Name: "startup"; Description: "Jalankan Olympus saat masuk Windows"; Flags: unchecked
Name: "desktopicon"; Description: "Buat ikon di desktop"; Flags: unchecked

[InstallDelete]
; Runtime lama dihapus dulu supaya tidak ada sisa paket versi sebelumnya.
Type: filesandordirs; Name: "{app}\runtimes\base"

[Files]
Source: "..\build\Olympus\*"; DestDir: "{app}"; Excludes: "state\current,state\pending"; Flags: recursesubdirs createallsubdirs ignoreversion
; "current" hanya untuk instalasi pertama. "pending" selalu ditulis: boot memasangnya
; dan menyimpan versi lama sebagai "previous" untuk rollback.
Source: "..\build\Olympus\state\current"; DestDir: "{app}\state"; Flags: onlyifdoesntexist
Source: "..\build\Olympus\state\pending"; DestDir: "{app}\state"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Olympus"; Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"
Name: "{userdesktop}\Olympus"; Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{userstartup}\Olympus"; Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"; Tasks: startup

[Run]
Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"; Description: "Jalankan Olympus sekarang"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; Pastikan taskbar asli terlihat lagi sebelum file dihapus.
Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: "-c ""import ctypes;u=ctypes.windll.user32;h=u.FindWindowW('Shell_TrayWnd',None);u.ShowWindow(h,5)"""; Flags: runhidden waituntilterminated; RunOnceId: "PulihkanTaskbar"

[UninstallDelete]
; Folder yang dibuat aplikasi setelah instalasi. Pengaturan (config) sengaja disimpan.
Type: filesandordirs; Name: "{app}\versions"
Type: filesandordirs; Name: "{app}\state"
Type: filesandordirs; Name: "{app}\repo"
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\runtimes"

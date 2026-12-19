; Installer Olympus (Inno Setup 6). Dipasang per pengguna, tanpa hak admin.
; Isi diambil dari build\Olympus yang dibuat packaging\build_preview.py.
; Kompilasi: ISCC.exe /DAppVersion=v1.0.0 [/DChannel=pratinjau] packaging\olympus.iss
; Channel kosong = rilis resmi (dari tag bertanda tangan); "pratinjau" = build dari main.

#ifndef AppVersion
  #define AppVersion "v0.0.0"
#endif
#ifndef Channel
  #define Channel ""
#endif
#if Channel == ""
  #define Suffix ""
  #define Label ""
#else
  #define Suffix "-" + Channel
  #define Label " (" + Channel + ")"
#endif

[Setup]
AppId={{44404FA4-0C69-4107-B90A-EF27C82A3357}
AppName=Olympus
AppVersion={#AppVersion}
AppVerName=Olympus {#AppVersion}{#Label}
AppPublisher=ProjectTara
AppPublisherURL=https://github.com/ProjectTara/Olympus
DefaultDirName={localappdata}\Olympus
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
OutputDir=..\dist
OutputBaseFilename=Olympus-Setup-{#AppVersion}{#Suffix}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=Olympus
UninstallDisplayIcon={app}\olympus.ico
SetupIconFile=..\build\Olympus\olympus.ico
; Olympus ditutup oleh [Code] di bawah (quit-request lalu paksa), bukan Restart Manager.
CloseApplications=no

[Messages]
WelcomeLabel2=Ini akan memasang Olympus {#AppVersion}{#Label} ke folder pengguna Anda.%n%nTidak butuh hak admin. Notch dan taskbar pengganti (beta) bisa diatur dari ikon tray.

[Tasks]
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

[Registry]
; Hapus "jalan saat masuk Windows" (diatur aplikasi) saat uninstall; tidak membuat apa pun saat pasang.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "Olympus"; Flags: uninsdeletevalue
; Nama + ikon notifikasi (ditulis aplikasi, identity.py); dihapus saat uninstall.
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\ProjectTara.Olympus"; Flags: uninsdeletekey dontcreatekey

[Icons]
; Jalan saat masuk Windows diatur wizard pertama kali / menu tray (registry pengguna).
Name: "{userprograms}\Olympus"; Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\olympus.ico"; AppUserModelID: "ProjectTara.Olympus"
Name: "{userdesktop}\Olympus"; Filename: "{app}\runtimes\base\pythonw.exe"; Parameters: """{app}\boot.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\olympus.ico"; Tasks: desktopicon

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

[Code]
{ Menutup Olympus sebelum file diganti atau dihapus.
  1. Tulis state\quit-request: versi baru keluar rapi dalam 1 detik, dan boot tidak mengulang.
  2. Tunggu sampai 10 detik.
  3. Masih ada? Hentikan paksa semua proses dari folder Olympus, boot.pyw lebih dulu,
     supaya boot versi lama tidak sempat menjalankan ulang aplikasi. }

function OlympusQuery(): Variant;
var
  Locator, Service: Variant;
  Pattern: String;
begin
  Pattern := ExpandConstant('{app}') + '\%';
  StringChangeEx(Pattern, '\', '\\', True);
  StringChangeEx(Pattern, '''', '\''', True);
  Locator := CreateOleObject('WbemScripting.SWbemLocator');
  Service := Locator.ConnectServer('.', 'root\CIMV2');
  Result := Service.ExecQuery('SELECT ProcessId, CommandLine FROM Win32_Process WHERE ExecutablePath LIKE ''' + Pattern + '''');
end;

procedure TerminatePass(BootOnly: Boolean);
var
  Procs, P: Variant;
  I: Integer;
  Cmd: String;
begin
  Procs := OlympusQuery();
  for I := 0 to Procs.Count - 1 do
  begin
    P := Procs.ItemIndex(I);
    Cmd := '';
    try
      Cmd := P.CommandLine;
    except
    end;
    if (not BootOnly) or (Pos('boot.pyw', Lowercase(Cmd)) > 0) then
    begin
      Log('Menghentikan proses ' + IntToStr(P.ProcessId) + ': ' + Cmd);
      try
        P.Terminate();
      except
        Log('Gagal menghentikan: ' + GetExceptionMessage);
      end;
    end;
  end;
end;

procedure RestoreTaskbar();
var
  Code: Integer;
begin
  { Olympus yang dihentikan paksa tidak sempat mengembalikan taskbar Windows. }
  if FileExists(ExpandConstant('{app}\state\taskbar.json')) and
     FileExists(ExpandConstant('{app}\runtimes\base\pythonw.exe')) then
    Exec(ExpandConstant('{app}\runtimes\base\pythonw.exe'),
         '"' + ExpandConstant('{app}\boot.pyw') + '" --restore-taskbar',
         ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
end;

function StopOlympus(): String;
var
  I: Integer;
begin
  Result := '';
  if not DirExists(ExpandConstant('{app}')) then
    exit;
  try
    if OlympusQuery().Count = 0 then
      exit;
    ForceDirectories(ExpandConstant('{app}\state'));
    SaveStringToFile(ExpandConstant('{app}\state\quit-request'), 'installer', False);
    for I := 1 to 20 do
    begin
      Sleep(500);
      if OlympusQuery().Count = 0 then
        exit;
    end;
    Log('Olympus tidak keluar sendiri; dihentikan paksa');
    TerminatePass(True);
    Sleep(300);
    TerminatePass(False);
    for I := 1 to 10 do
    begin
      Sleep(300);
      if OlympusQuery().Count = 0 then
      begin
        RestoreTaskbar();
        exit;
      end;
    end;
    RestoreTaskbar();
    Result := 'Olympus masih berjalan dan tidak bisa ditutup otomatis.' + #13#10 +
              'Tutup Olympus dari ikon tray (Keluar), lalu jalankan installer lagi.';
  except
    Log('Pengecekan proses lewat WMI gagal: ' + GetExceptionMessage);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := StopOlympus();
end;

function InitializeUninstall(): Boolean;
var
  Msg: String;
begin
  Msg := StopOlympus();
  if Msg <> '' then
    MsgBox(Msg, mbError, MB_OK);
  Result := Msg = '';
end;

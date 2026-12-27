"""Boot Olympus: berkas yang TIDAK PERNAH diperbarui lewat Git.

Tugasnya hanya tiga:
  1. Memasang versi yang menunggu (state/pending) dengan mengganti penunjuk secara atomik.
  2. Menjalankan peluncur dari versions/<current> dengan runtime yang diminta versi itu.
  3. Rollback ke versi sebelumnya kalau versi baru gagal dua kali sebelum dinyatakan sehat.

Hanya memakai pustaka standar, supaya tetap jalan walaupun versi aplikasi
atau dependensinya rusak. Format file status harus sama dengan
launcher/olympus_launcher/state.py.

Pemakaian:
    pythonw.exe boot.pyw                       jalankan Olympus terpasang
    pythonw.exe boot.pyw --restore-taskbar     pulihkan taskbar Windows asli lalu keluar
    python boot.pyw --home DIR [--dev ...]     uji coba (argumen setelah --home diteruskan
                                               ke pemanggilan peluncur oleh aplikasi)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BOOT_VERSION = 2
EXIT_RESTART = 75
_MUTEX = []
_HANDLES = []


def single_instance(home):
    """Satu boot per folder instalasi per sesi Windows (named mutex, dilepas otomatis saat
    proses berakhir). Nama memuat hash folder supaya instalasi lain (dan tes) tidak saling kunci."""
    if sys.platform != "win32":
        return True
    import hashlib
    name = "Local\\Olympus-boot-" + hashlib.sha1(str(home).lower().encode("utf-8")).hexdigest()[:12]
    if name in _MUTEX:                        # sudah dipegang proses ini (main dipanggil lagi)
        return True
    import ctypes
    from ctypes import wintypes as wt
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    create = ctypes.WINFUNCTYPE(wt.HANDLE, ctypes.c_void_p, wt.BOOL, wt.LPCWSTR,
                                use_last_error=True)(("CreateMutexW", k))
    h = create(None, False, name)
    if h and ctypes.get_last_error() == 183:   # ERROR_ALREADY_EXISTS
        return False
    _MUTEX.append(name)
    _HANDLES.append(h)
    return True
MAX_ATTEMPTS = 2   # gagal sebanyak ini sebelum sehat = rollback
# Windows mengakhiri sesi (mati, mulai ulang, keluar akun): proses dihentikan dengan kode ini
# (DBG_TERMINATE_PROCESS). Itu bukan kegagalan versi.
SESSION_END_CODES = (0x40010004,)
SESSION_END_MARK = "session-end"   # ditulis aplikasi saat WM_ENDSESSION
SESSION_END_FRESH_S = 300
MAX_LOOPS = 6      # batas putaran CEPAT beruntun (crash/restart terus-menerus)
# Putaran yang berjalan selama ini (mis. restart untuk update setelah dipakai) tidak dihitung
# beruntun: sebelumnya 6 update dalam satu sesi Windows membuat boot berhenti. BOOT_VERSION 2.
LONG_RUN_S = 120
# Rilis vX.Y.Z atau build pratinjau vX.Y.Z-pratinjau.N (sama dengan versioning.parse_installed).
_TAG_RE = re.compile(r"^v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})"
                     r"(?:-pratinjau\.([1-9][0-9]{0,8}))?$")

# Potongan kode untuk menjalankan modul dengan path tambahan. Python embeddable
# mengabaikan PYTHONPATH (karena file ._pth), jadi path dipasang lewat -c.
_RUN_MODULE = ("import os,sys,runpy;"
               "sys.path[:0]=os.environ['OLYMPUS_PATHS'].split(os.pathsep);"
               "m=sys.argv.pop(1);runpy.run_module(m,run_name='__main__',alter_sys=True)")


def _vkey(tag):
    m = _TAG_RE.fullmatch(tag or "")
    if not m:
        return None
    a, b, c, pre = m.groups()
    return (int(a), int(b), int(c), 0 if pre else 1, int(pre or 0))


class Boot:
    def __init__(self, home, extra_args=()):
        self.home = Path(home)
        self.versions = self.home / "versions"
        self.state = self.home / "state"
        self.runtimes = self.home / "runtimes"
        self.extra_args = list(extra_args)
        self.state.mkdir(parents=True, exist_ok=True)
        (self.home / "logs").mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ util
    def log(self, msg):
        line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n"
        try:
            with open(self.home / "logs" / "boot.log", "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass

    def _write(self, path, text):
        fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + path.name + ".")
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, str(path))

    def ptr(self, name):
        try:
            return (self.state / name).read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            return None

    def set_ptr(self, name, value):
        if value is None:
            try:
                (self.state / name).unlink()
            except FileNotFoundError:
                pass
        else:
            self._write(self.state / name, value + "\n")

    def _json(self, name, default):
        try:
            return json.loads((self.state / name).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return default

    def bad(self):
        return set(self._json("bad.json", {}).get("bad", []))

    def add_bad(self, version):
        self._write(self.state / "bad.json", json.dumps({"bad": sorted(self.bad() | {version})}))

    def health(self):
        return self._json("health.json", {})

    def set_health(self, version, attempts=0, healthy=False):
        self._write(self.state / "health.json",
                    json.dumps({"version": version, "attempts": attempts, "healthy": healthy}))

    def installed(self, version):
        return bool(version) and _vkey(version) is not None and (self.versions / version).is_dir()

    # ------------------------------------------------------------ keputusan
    def current(self):
        cur = self.ptr("current")
        if self.installed(cur):
            return cur
        bad = self.bad()
        cands = sorted((d.name for d in self.versions.iterdir()
                        if self.installed(d.name) and d.name not in bad),
                       key=_vkey) if self.versions.is_dir() else []
        if not cands:
            return None
        self.set_ptr("current", cands[-1])
        return cands[-1]

    def apply_pending(self):
        pending, cur = self.ptr("pending"), self.ptr("current")
        if not pending:
            return
        self.set_ptr("pending", None)
        if pending == cur or pending in self.bad() or not self.installed(pending):
            self.log("pending %s diabaikan" % pending)
            return
        if cur:
            self.set_ptr("previous", cur)
        self.set_ptr("current", pending)
        self.set_health(pending)
        self.log("memasang %s (sebelumnya %s)" % (pending, cur))

    def rollback(self, failed):
        prev = self.ptr("previous")
        if not self.installed(prev) or prev == failed or prev in self.bad():
            self.log("rollback dari %s tidak mungkin: tidak ada versi sebelumnya" % failed)
            return False
        self.add_bad(failed)
        self.set_ptr("current", prev)
        self.set_ptr("previous", None)
        self.set_health(prev)
        self.log("ROLLBACK: %s gagal jalan, kembali ke %s" % (failed, prev))
        return True

    def python_for(self, version):
        """Interpreter untuk versi ini, sesuai runtime di release.json-nya."""
        if not self.runtimes.is_dir():
            return sys.executable  # mode pengembangan: pakai interpreter saat ini
        try:
            rel = json.loads((self.versions / version / "release.json").read_text(encoding="utf-8"))
            wanted = rel["runtime"]
        except (OSError, ValueError, KeyError):
            return None
        for d in sorted(self.runtimes.iterdir()):
            try:
                if (d / "RUNTIME_ID").read_text(encoding="utf-8").strip() == wanted:
                    exe = d / ("pythonw.exe" if sys.platform == "win32" else "bin/python3")
                    return str(exe) if exe.exists() else None
            except OSError:
                continue
        return None

    def run_version(self, version):
        vdir = self.versions / version
        py = self.python_for(version)
        if not py:
            self.log("runtime untuk %s tidak ditemukan" % version)
            return 1
        env = os.environ.copy()
        env.update({
            "OLYMPUS_HOME": str(self.home),
            "OLYMPUS_VERSION": version,
            "OLYMPUS_BOOT_VERSION": str(BOOT_VERSION),
            "OLYMPUS_PATHS": os.pathsep.join([str(vdir / "launcher"), str(vdir / "app")]),
            "OLYMPUS_RUN_MODULE": _RUN_MODULE,
            "OLYMPUS_DEV_ARGS": json.dumps(self.extra_args),
        })
        self.log("menjalankan %s" % version)
        try:
            return subprocess.call([py, "-c", _RUN_MODULE, "olympus_launcher", "run"],
                                   cwd=str(vdir), env=env)
        except OSError as e:
            self.log("gagal menjalankan peluncur: %s" % e)
            return 1

    # ------------------------------------------------------------ loop utama
    def windows_ended_session(self, rc):
        """True kalau aplikasi berhenti karena Windows mengakhiri sesi, bukan karena rusak."""
        if rc is not None and (rc & 0xFFFFFFFF) in SESSION_END_CODES:
            return True
        try:
            age = time.time() - (self.state / SESSION_END_MARK).stat().st_mtime
            if 0 <= age < SESSION_END_FRESH_S:
                return True
        except OSError:
            pass
        if sys.platform == "win32":
            import ctypes
            return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))   # SM_SHUTTINGDOWN
        return False

    def quit_requested(self):
        """Installer/uninstaller meminta Olympus berhenti (state/quit-request)."""
        return (self.state / "quit-request").exists()

    def restore_taskbar(self):
        """Pulihkan taskbar asli kalau taskbar pengganti tidak sempat melakukannya
        (crash, dimatikan paksa, listrik padam). Catatan ada di state/taskbar.json."""
        path = self.state / "taskbar.json"
        try:
            saved = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return False
        self.log("memulihkan taskbar asli (autohide asli: %s)" % saved.get("autohide_original"))
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes as wt

            class APPBARDATA(ctypes.Structure):
                _fields_ = [("cbSize", wt.DWORD), ("hWnd", wt.HWND), ("uCallbackMessage", wt.UINT),
                            ("uEdge", wt.UINT), ("rc", wt.RECT), ("lParam", wt.LPARAM)]

            user32 = ctypes.windll.user32
            user32.FindWindowW.restype = wt.HWND        # handle utuh 64-bit
            user32.FindWindowW.argtypes = [wt.LPCWSTR, wt.LPCWSTR]
            user32.FindWindowExW.restype = wt.HWND
            user32.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
            tray = user32.FindWindowW("Shell_TrayWnd", None)
            if tray:
                user32.ShowWindow(tray, 5)
            other = None
            while True:  # taskbar di monitor lain
                other = user32.FindWindowExW(None, other, "Shell_SecondaryTrayWnd", None)
                if not other:
                    break
                user32.ShowWindow(other, 5)
            original = saved.get("autohide_original")
            if isinstance(original, bool):   # nilai asli, nyala atau mati (lihat watchdog.py)
                fn = ctypes.WINFUNCTYPE(ctypes.c_size_t, wt.DWORD, ctypes.c_void_p)(
                    ("SHAppBarMessage", ctypes.windll.shell32))
                d = APPBARDATA()
                d.cbSize = ctypes.sizeof(d)
                d.hWnd = tray
                d.lParam = 1 if original else 0   # ABS_AUTOHIDE
                fn(10, ctypes.addressof(d))  # ABM_SETSTATE
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return True

    def main(self):
        if not single_instance(self.home):
            # Olympus sudah berjalan (mis. autostart lalu shortcut diklik). Keluar SEBELUM
            # restore_taskbar: memulihkan taskbar di sini akan merusak proses yang berjalan.
            self.log("boot kedua: Olympus sudah berjalan, keluar")
            return 0
        for stale in ("quit-request", SESSION_END_MARK):   # sisa installer / sesi Windows lalu
            try:
                (self.state / stale).unlink()
            except FileNotFoundError:
                pass
        self.restore_taskbar()
        quick = 0
        while quick < MAX_LOOPS:
            quick += 1
            self.apply_pending()
            cur = self.current()
            if not cur:
                self.error("Tidak ada versi Olympus yang terpasang.\nPasang ulang Olympus.")
                return 1
            h = self.health()
            if h.get("version") != cur:
                self.set_health(cur)
            started = time.monotonic()
            rc = self.run_version(cur)
            if time.monotonic() - started >= LONG_RUN_S:
                quick = 0                      # berjalan lama: bukan putaran beruntun
            if rc == 0:
                return 0
            if self.quit_requested():
                self.log("berhenti atas permintaan installer (kode %s)" % rc)
                return rc
            if rc == EXIT_RESTART:
                continue
            if self.windows_ended_session(rc):
                self.log("%s dihentikan karena Windows mati/keluar akun (kode %s); bukan gagal"
                         % (cur, rc))
                return rc
            h = self.health()
            if h.get("version") == cur and h.get("healthy"):
                self.log("%s berhenti dengan kode %s setelah sehat; tidak diulang" % (cur, rc))
                return rc
            attempts = int(h.get("attempts", 0)) + 1
            self.set_health(cur, attempts=attempts)
            self.log("%s gagal sebelum sehat (kode %s, percobaan %d)" % (cur, rc, attempts))
            if attempts >= MAX_ATTEMPTS:
                if not self.rollback(cur):
                    self.error("Olympus %s gagal dijalankan dan tidak ada versi lama "
                               "untuk dipulihkan.\nLihat logs\\boot.log." % cur)
                    return rc
                self.error("Olympus %s gagal dijalankan.\nDikembalikan ke %s."
                           % (cur, self.ptr("current")), block=False)
        self.log("terlalu banyak restart beruntun; berhenti")
        return 1

    def error(self, text, block=True):
        self.log("PESAN: " + text.replace("\n", " "))
        if os.environ.get("OLYMPUS_BOOT_QUIET"):
            return
        if sys.platform == "win32":
            import ctypes
            flags = 0x10 if block else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
            ctypes.windll.user32.MessageBoxW(None, text, "Olympus", flags)
        else:
            print(text, file=sys.stderr)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    home = os.environ.get("OLYMPUS_HOME") or str(Path(__file__).resolve().parent)
    if argv[:1] == ["--home"] and len(argv) >= 2:
        home, argv = argv[1], argv[2:]
    if argv[:1] == ["--restore-taskbar"]:
        Boot(home).restore_taskbar()   # dipakai installer/uninstaller
        return 0
    return Boot(home, extra_args=argv).main()


if __name__ == "__main__":
    sys.exit(main())

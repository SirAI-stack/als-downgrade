"""ALS Downgrade for Windows - silent automatic updates (by Carni).

At every launch, and at every Windows sign-in (HKCU Run key, no admin, no window), the app
asks GitHub for the latest release. If it is newer it downloads ALS-Downgrade-Windows.exe,
checks its SHA-256 against SHA256SUMS.txt from the same release and swaps the .exe in place:
Windows lets a running .exe be renamed, so the old one becomes "<name>.old" and is deleted
on the next start.
"""
import hashlib
import json
import os
import sys
import time
import urllib.request

VERSION = "1.6"
FEED = os.environ.get("ALSD_FEED", "https://api.github.com/repos/SirAI-stack/als-downgrade/releases/latest")
ASSET = "ALS-Downgrade-Windows.exe"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "ALS Downgrade Updater"


def support_dir():
    d = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "ALS Downgrade")
    os.makedirs(d, exist_ok=True)
    return d


def log(msg):
    try:
        with open(os.path.join(support_dir(), "update.log"), "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg))
    except OSError:
        pass


def vtuple(v):
    return tuple(int(x) if x.isdigit() else 0 for x in v.strip().lstrip("vV").split("."))


def newer(a, b):
    x, y = vtuple(a), vtuple(b)
    n = max(len(x), len(y))
    return x + (0,) * (n - len(x)) > y + (0,) * (n - len(y))


def get(url, timeout):
    req = urllib.request.Request(url, headers={"User-Agent": "ALS-Downgrade-Updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def exe_path():
    return os.path.abspath(sys.executable) if getattr(sys, "frozen", False) else None


def cleanup(exe=None):
    exe = exe or exe_path()
    if exe and os.path.exists(exe + ".old"):
        try:
            os.remove(exe + ".old")
        except OSError:
            pass


def update(exe=None, current=VERSION):
    """Returns True if a newer .exe was put in place of `exe`."""
    exe = exe or exe_path()
    if not exe:
        return False
    lock = os.path.join(support_dir(), ".update.lock")
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        if time.time() - os.path.getmtime(lock) < 900:
            return False  # another copy is updating
        os.remove(lock)
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        try:
            rel = json.loads(get(FEED, 15))
        except Exception:
            log("check: offline or no release")
            return False
        latest = str(rel.get("tag_name", "")).lstrip("vV")
        if not latest or not newer(latest, current):
            return False
        urls = {a.get("name"): a.get("browser_download_url") for a in rel.get("assets", [])}
        if ASSET not in urls or "SHA256SUMS.txt" not in urls:
            log("%s: release without %s or SHA256SUMS.txt, skipped" % (latest, ASSET))
            return False
        try:
            sums = get(urls["SHA256SUMS.txt"], 30).decode("utf-8", "replace")
            data = get(urls[ASSET], 600)
        except Exception as ex:
            log("%s: download failed (%s)" % (latest, ex))
            return False
        want = next((l.split()[0].lower() for l in sums.splitlines() if l.strip().endswith(ASSET)), None)
        if hashlib.sha256(data).hexdigest() != want:
            log("%s: checksum mismatch, not installed" % latest)
            return False
        tmp = exe + ".download"
        with open(tmp, "wb") as f:
            f.write(data)
        cleanup(exe)
        try:
            os.replace(exe, exe + ".old")       # allowed while the .exe is running
            try:
                os.replace(tmp, exe)
            except OSError:
                os.replace(exe + ".old", exe)
                raise
        except OSError as ex:
            log("%s: swap failed (%s)" % (latest, ex))
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
        log("updated %s -> %s" % (current, latest))
        return True
    finally:
        os.close(fd)
        try:
            os.remove(lock)
        except OSError:
            pass


def install_autostart(exe=None):
    """Run '<exe> --update-only' at every sign-in (current user, no admin, no window)."""
    exe = exe or exe_path()
    if not exe or not sys.platform.startswith("win"):
        return
    import winreg
    cmd = '"%s" --update-only' % exe
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
        try:
            if winreg.QueryValueEx(k, RUN_NAME)[0] == cmd:
                return
        except OSError:
            pass
        winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)

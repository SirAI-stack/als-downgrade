"""Checks the Windows code paths without Ableton files: a fake Live install with a tiny
schema, and a tiny project whose audio must be relinked with Windows paths."""
import gzip, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import als_downgrade as core

assert core.WINDOWS, "run on Windows"
tmp = tempfile.mkdtemp()
live = os.path.join(tmp, "Ableton", "Live 12 Test")
os.makedirs(os.path.join(live, "Resources", "Schema"))
open(os.path.join(live, "Resources", "Schema", "12.0_12049.txt"), "w").write(
    '<Schema Version="5" ChangeCount="1"><Ableton/></Schema>')
assert core.resources_dir(live).endswith("Resources"), core.resources_dir(live)
assert core.app_version(live).startswith("12.0"), core.app_version(live)
os.environ["ProgramData"] = tmp
apps = core.find_apps()
assert apps and apps[-1][2] == live, apps

proj = os.path.join(tmp, "Song Project")
os.makedirs(os.path.join(proj, "Samples", "Imported"))
open(os.path.join(proj, "Samples", "Imported", "kick.wav"), "wb").write(b"RIFF")
xml = ('<Ableton MinorVersion="12.0_12049"><LiveSet><Tracks/><SampleRef><FileRef>'
       '<RelativePathType Value="3"/><RelativePath Value="Samples/Imported/kick.wav"/>'
       '<Path Value="/Users/someone/Music/kick.wav"/></FileRef></SampleRef></LiveSet></Ableton>')
als = os.path.join(proj, "Song.als")
with gzip.open(als, "wb") as f:
    f.write(xml.encode())
doc = core.load(als)

class Fake: pass
cv = core.Converter.__new__(core.Converter)
cv.doc = doc
cv.fix_samples(proj)
ref = doc.find(".//FileRef")
p, r = ref.find("Path").get("Value"), ref.find("RelativePath").get("Value")
assert "\\" not in p and p.endswith("Song Project/Samples/Imported/kick.wav"), p
assert r == "Samples/Imported/kick.wav", r
core.print_plugins(doc)

# --- updater: fake release on disk (file:// URLs), bad checksum refused, good one swaps
import hashlib, json, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
up_dir = os.path.join(tmp, "upd"); os.makedirs(up_dir)
exe = os.path.join(up_dir, "ALS Downgrade.exe"); open(exe, "wb").write(b"old")
new = os.path.join(up_dir, "ALS-Downgrade-Windows.exe"); open(new, "wb").write(b"new version")
def url(p): return "file:///" + p.replace(os.sep, "/")
def feed(sums):
    open(os.path.join(up_dir, "S.txt"), "w").write(sums)
    json.dump({"tag_name": "v9.9", "assets": [{"name": "ALS-Downgrade-Windows.exe", "browser_download_url": url(new)},
               {"name": "SHA256SUMS.txt", "browser_download_url": url(os.path.join(up_dir, "S.txt"))}]},
              open(os.path.join(up_dir, "feed.json"), "w"))
os.environ["ALSD_FEED"] = url(os.path.join(up_dir, "feed.json"))
import importlib, updater; importlib.reload(updater)
feed("00  ALS-Downgrade-Windows.exe\n")
assert not updater.update(exe, "1.6") and open(exe, "rb").read() == b"old", "bad checksum must be refused"
feed(hashlib.sha256(b"new version").hexdigest() + "  ALS-Downgrade-Windows.exe\n")
assert not updater.update(exe, "9.9"), "same version must not update"
assert updater.update(exe, "1.6") and open(exe, "rb").read() == b"new version", "update must swap"
updater.cleanup(exe); assert not os.path.exists(exe + ".old")
assert updater.newer("1.10", "1.9") and not updater.newer("1.6", "1.6.0")
print("Windows self-test OK")

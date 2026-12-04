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
print("Windows self-test OK")

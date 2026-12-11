"""checks/ios.py detach_clone makes a raw simulator clone independent of its template, on plain folders here: no
simulator, no Atlas. CoreSimulator keeps working on a clone after `simctl clone` returns (it re-created one it found
"in creation state", Dec 3, 11:28:57 AM), so a folder or an entry being emptied can vanish under detach_clone (W16
Words Tap, 11:29:03: data/tmp there for is_dir(), gone for iterdir()); what vanishes from a folder being emptied counts
as emptied."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "checks"))
import ios  # noqa: E402

SRC_UDID = "11111111-1111-4111-8111-111111111111"
DST_UDID = "22222222-2222-4222-8222-222222222222"


def raw_clone(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """A template and its raw clone as simctl leaves them: the clone's tmp and caches hold entries, a plist names the
    template's UDID, and a symlink points into the template's folder."""
    devices, logs = tmp_path / "Devices", tmp_path / "Logs"
    src, dst = devices / SRC_UDID, devices / DST_UDID
    for d in (src / "data" / "tmp", dst / "data" / "tmp", dst / "data" / "Library" / "Caches" / "a", logs / SRC_UDID):
        d.mkdir(parents=True)
    (dst / "data" / "tmp" / "scratch").write_text("x")
    (dst / "data" / "Library" / "Caches" / "b").write_text("x")
    (dst / "data" / "Library" / "Caches" / "c").write_text("x")
    (dst / "device.plist").write_bytes(b"<plist>" + SRC_UDID.encode() + b"</plist>")
    os.symlink(str(src / "data" / "tmp"), dst / "data" / "link-into-template")
    return src, dst, logs / SRC_UDID, logs / DST_UDID


def test_a_clone_is_detached_from_its_template(tmp_path: Path):
    src, dst, src_logs, dst_logs = raw_clone(tmp_path)
    changed = ios.detach_clone(src, dst, src_logs, dst_logs)
    assert changed == 6, changed      # scratch, a, b, c, the plist and the link
    assert not list((dst / "data" / "tmp").iterdir()) and not list((dst / "data" / "Library" / "Caches").iterdir())
    assert DST_UDID.encode() in (dst / "device.plist").read_bytes()
    assert os.readlink(dst / "data" / "link-into-template") == str(dst / "data" / "tmp")


def test_a_folder_and_an_entry_that_vanish_while_the_clone_is_emptied_count_as_emptied(tmp_path: Path, monkeypatch):
    """The exact race of Dec 3, 11:29 AM, made certain: data/tmp is there for is_dir() and gone when iterdir() runs,
    and a cache entry is gone when unlink() runs. detach_clone finishes and the rest of the clone is still detached."""
    src, dst, src_logs, dst_logs = raw_clone(tmp_path)
    tmp, caches = dst / "data" / "tmp", dst / "data" / "Library" / "Caches"
    real_iterdir, real_unlink = Path.iterdir, Path.unlink

    def iterdir_after_coresimulator(self):
        if self == tmp:
            shutil.rmtree(tmp)            # CoreSimulator takes the folder between is_dir() and iterdir()
        return real_iterdir(self)

    def unlink_after_coresimulator(self, *args, **kwargs):
        if self == caches / "c":
            os.remove(caches / "c")       # and an entry between iterdir() and unlink()
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "iterdir", iterdir_after_coresimulator)
    monkeypatch.setattr(Path, "unlink", unlink_after_coresimulator)
    changed = ios.detach_clone(src, dst, src_logs, dst_logs)
    assert changed == 4, changed      # a, b, the plist, the link; tmp's scratch and c were gone before their turn
    assert not list(caches.iterdir())
    assert DST_UDID.encode() in (dst / "device.plist").read_bytes()
    assert os.readlink(dst / "data" / "link-into-template") == str(dst / "data" / "tmp")

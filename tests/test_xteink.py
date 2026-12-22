"""Tests for the Xteink X4 Classic + CrossPoint reader profile."""
import json
import re
import shutil
import subprocess
import sys
import threading
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ATOM = "{http://www.w3.org/2005/Atom}"


def _dry_build(workdir: Path, cfg: dict):
    (workdir / "config.json").write_text(json.dumps(cfg))
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "kobo-digest-build.py"),
         "--dry-build", str(workdir)],
        capture_output=True, text=True, cwd=workdir,
        env={"PATH": "/usr/bin:/bin", "HOME": str(workdir),
             "KOBO_PAPER_CONFIG": str(workdir / "config.json")},
    )


def test_xteink_dry_build_epub_opds_and_frontpage(tmp_path):
    shutil.copytree(ROOT / "fixtures" / "articles", tmp_path / "articles")
    r = _dry_build(tmp_path, {"reader_profile": "xteink_x4_classic",
                              "lead_image_avoid_faces": False})
    assert r.returncode == 0, r.stdout + r.stderr

    with zipfile.ZipFile(tmp_path / "read-later.epub") as z:
        names = z.namelist()
        assert "EPUB/frontpage.xhtml" in names
        assert "EPUB/art_0.xhtml" in names and "EPUB/art_1.xhtml" in names
        front = re.sub(r">\s+<", "><", z.read("EPUB/frontpage.xhtml").decode())
        assert '<a href="art_0.xhtml">Example Article One</a>' in front
        assert '<a href="art_0.xhtml"><img' not in front
        art = z.read("EPUB/art_0.xhtml").decode()
        assert "More in this edition" in art
        # No Kobo 5000-character footnote-popup padding in the Xteink profile.
        assert "All the Reads Worth Your Time" not in art

    with Image.open(tmp_path / "cover.jpg") as im:
        assert im.size == (480, 800)

    # Static OPDS catalog points at the EPUB next to it.
    opds = tmp_path / "opds.xml"
    assert opds.exists()
    feed = ET.parse(opds).getroot()
    assert feed.tag == f"{ATOM}feed"
    entry = feed.find(f"{ATOM}entry")
    assert entry is not None
    assert entry.findtext(f"{ATOM}title") == "Read Later"
    links = {l.get("rel"): l for l in entry.findall(f"{ATOM}link")}
    acq = links["http://opds-spec.org/acquisition/open-access"]
    assert acq.get("href") == "read-later.epub"
    assert acq.get("type") == "application/epub+zip"
    assert (tmp_path / acq.get("href")).exists()


def test_xteink_front_page_embeds_lead_image(tmp_path):
    served = tmp_path / "served"
    served.mkdir()
    Image.new("RGB", (900, 600), (120, 80, 40)).save(served / "lead.jpg", "JPEG")
    handler = partial(SimpleHTTPRequestHandler, directory=str(served))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        articles = tmp_path / "articles"
        shutil.copytree(ROOT / "fixtures" / "articles", articles)
        lead = json.loads((articles / "bf934b210f476f68.json").read_text())
        lead["published"] = "2099-01-02"
        lead["saved"] = "2099-01-02T00:00:00+00:00"
        lead["image"] = f"http://127.0.0.1:{server.server_port}/lead.jpg"
        (articles / "bf934b210f476f68.json").write_text(json.dumps(lead))
        r = _dry_build(tmp_path, {"reader_profile": "xteink_x4_classic",
                                  "lead_image_avoid_faces": False})
        assert r.returncode == 0, r.stdout + r.stderr
    finally:
        server.shutdown()
        server.server_close()

    with zipfile.ZipFile(tmp_path / "read-later.epub") as z:
        assert "EPUB/images/front_lead.jpg" in z.namelist()
        front = re.sub(r">\s+<", "><", z.read("EPUB/frontpage.xhtml").decode())
        assert '<img src="images/front_lead.jpg" style="width:100%"/>' in front
        assert '<a href="art_0.xhtml"><img' not in front

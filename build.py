#!/usr/bin/env python3
"""Reads every .zip in this folder and writes the landing page to _site/. Python 3.9+, no packages needed."""
import html, os, re, shutil, subprocess, zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
import xml.etree.ElementTree as ET

# ---- Texts you can change ----
TITLE = "Kodi Repo's"
SUBLINE = ("Fav's and used by", "eXtreMesh", "https://ramesh.my")
CREDIT = "Full credit to owners of repo's and all their awesome Addons."
SOURCE_NAME = "eXtreMesh"                    # the name people give the source in Kodi
TIME = timezone(timedelta(hours=8))          # Malaysia time, for all dates on the page
# ------------------------------

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
E = lambda s: html.escape(str(s), quote=True)


def warn(msg):
    print(f"::warning::{msg}" if os.environ.get("GITHUB_ACTIONS") else f"warning: {msg}")


def base_url():
    owner, _, repo = os.environ.get("GITHUB_REPOSITORY", "extremesh/kodirepos").partition("/")
    return f"https://{owner.lower()}.github.io/" + ("" if repo.lower() == f"{owner.lower()}.github.io" else f"{repo}/")


def added(path):
    """Date of the last commit that changed the file; a fresh checkout has no useful file dates."""
    r = subprocess.run(["git", "log", "-1", "--format=%ct", "--", path.name], cwd=ROOT, capture_output=True, text=True)
    t = r.stdout.strip()
    return datetime.fromtimestamp(int(t) if t else path.stat().st_mtime, TIME)


def plain(s):
    """Kodi's own markup, such as [CR] and [B], as plain text."""
    s = re.sub(r"\[CR\]", " ", s or "", flags=re.I)
    s = re.sub(r"\[/?(?:B|I|LIGHT|UPPERCASE|LOWERCASE|CAPITALIZE|COLOR|TABS?)(?:[ =][^\]]*)?\]", "", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def text(meta, tag):
    found = [e for e in (meta.findall(tag) if meta is not None else []) if (e.text or "").strip()]
    english = [e for e in found if e.get("lang", "en").lower().startswith("en")]
    return plain((english or found)[0].text) if found else ""


def version_key(v):
    return [(0, "") if p == "~" else (2, int(p)) if p.isdigit() else (1, p) for p in re.findall(r"\d+|~|[a-z]+", v.lower())]


def read(path):
    """Name, version, description and icon out of a zip."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        xmls = [n for n in names if re.fullmatch(r"[^/]+/addon\.xml", n)]
        if len(xmls) != 1 or len({n.split("/")[0] for n in names}) != 1:
            raise ValueError("Kodi needs one folder in the zip, with addon.xml in it")
        folder = xmls[0].split("/")[0]
        if z.getinfo(xmls[0]).file_size > 1_000_000:
            raise ValueError("addon.xml is too large")
        raw = z.read(xmls[0])
        if b"<!ENTITY" in raw or b"<!DOCTYPE" in raw:
            raise ValueError("addon.xml declares its own entities")
        root = ET.fromstring(raw.lstrip())
        if root.tag != "addon" or not root.get("id") or not root.get("version"):
            raise ValueError("addon.xml has no id or version")
        meta = next((x for x in root.findall("extension") if x.get("point") in ("xbmc.addon.metadata", "kodi.addon.metadata")), None)
        lower = {n.lower(): n for n in names}
        wanted = [(meta.findtext("assets/icon") or "").strip()] if meta is not None else []
        icon = None
        for f in wanted + ["icon.png", "icon.jpg", "resources/icon.png"]:
            n = lower.get(f"{folder}/{f}".lower()) if f else None
            if n and re.search(r"\.(png|jpe?g|gif|webp)$", n, re.I) and z.getinfo(n).file_size < 5_000_000:
                icon = (Path(n).suffix.lower(), z.read(n))
                break
        name, short, long = plain(root.get("name")) or root.get("id"), text(meta, "summary"), text(meta, "description")
        # Many repos only repeat their name in the summary; the description says more then.
        if not short or short.lower() == name.lower():
            short = long or short
        return dict(id=root.get("id"), version=root.get("version"), name=name, icon=icon, text=short)


def size(n):
    return f"{n / 1048576:.1f}M" if n >= 1048576 else f"{max(1, round(n / 1024))}K"


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(ROOT / "assets", OUT / "assets")
    (OUT / "icons").mkdir()

    zips = sorted((p for p in ROOT.iterdir() if p.is_file() and p.suffix.lower() == ".zip"), key=lambda p: p.name.lower())
    newest, rows = {}, ""
    for p in zips:
        shutil.copy2(p, OUT / p.name)
        # Kodi reads this table as a folder: one line for each row, href first, link text = file name.
        rows += (f'<tr><td><a href="{E(quote(p.name))}">{E(p.name)}</a></td><td align="right">{added(p):%Y-%m-%d %H:%M} </td>'
                 f'<td align="right">{size(p.stat().st_size)}</td></tr>\n')
        try:
            a = read(p)
        except Exception as e:
            warn(f"{p.name} is only in the download list: {e}")
            continue
        # Two versions of one addon: only the highest gets a place at the top.
        if a["id"] not in newest or version_key(a["version"]) > version_key(newest[a["id"]]["version"]):
            newest[a["id"]] = a

    items = ""
    for a in sorted(newest.values(), key=lambda a: a["name"].lower()):
        pic = '<span class="icon"></span>'
        if a["icon"]:
            f = re.sub(r"[^A-Za-z0-9._-]", "-", f'{a["id"]}-{a["version"]}') + a["icon"][0]
            (OUT / "icons" / f).write_bytes(a["icon"][1])
            pic = f'<img class="icon" src="icons/{E(f)}" alt="" width="56" height="56" loading="lazy">'
        items += f'<article>{pic}<div><h3>{E(a["name"])}</h3><p>{E(a["text"])}</p></div><span class="version">{E(a["version"])}</span></article>\n'

    now = datetime.now(TIME)
    updated = f"{now.day} {now:%b %Y}, {now.hour % 12 or 12}:{now:%M %p}"
    (OUT / "index.html").write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(TITLE)}</title><meta name="description" content="{E(SUBLINE[0])} {E(SUBLINE[1])}"><meta name="theme-color" content="#131a29">
<link rel="icon" href="assets/favicon.svg" type="image/svg+xml"><link rel="stylesheet" href="assets/page.css"></head>
<body><main>
<header><h1>{E(TITLE)}</h1>
<p class="subline">{E(SUBLINE[0])} <a href="{E(SUBLINE[2])}" target="_blank" rel="noopener">{E(SUBLINE[1])}</a></p>
<p class="credit">{E(CREDIT)}</p><div class="bar"></div></header>
<section><h2>All addons</h2>
{items or '<p>Nothing here yet.</p>'}</section>
<section><h2>Add to Kodi</h2><ol>
<li><b>Allow unknown sources</b>Settings, System, Add-ons, then turn on Unknown sources.</li>
<li><b>Add the source</b>Settings, File manager, Add source. Enter <code>{E(base_url())}</code> and name it {E(SOURCE_NAME)}.</li>
<li><b>Install a repo</b>Settings, Add-ons, Install from zip file, {E(SOURCE_NAME)}, then pick a file.</li>
<li><b>Get the addons</b>Install from repository, open the repo, then choose an addon.</li></ol></section>
<section><h2>Direct download links</h2><table>
{rows}</table></section>
<footer>Last updated by GitHub Action at {updated}</footer>
</main></body></html>
""", encoding="utf-8")
    print(f"{len(zips)} zips, {len(newest)} shown with details")


if __name__ == "__main__":
    main()

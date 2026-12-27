#!/usr/bin/env python3
"""
Build the WebG Booking package from src/ (works on Windows, macOS and Linux, no PowerShell needed).

  python tools/build.py            -> dist/pkg_webgbooking-<version>.zip  (+ prints the sha256)
  python tools/build.py --xml      -> also rewrites updates-pkg.xml (version, download URL, sha256)

The children (com_webgbooking, plg_system_webgbooking, plg_task_webgbookingreminders) are zipped into
src/pkg_webgbooking/packages/ (git-ignored) and then wrapped by the package. Zip entry names always use "/".
The package version is read from src/pkg_webgbooking/pkg_webgbooking.xml: bump it there first.
"""
import hashlib
import os
import re
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "src")
CHILDREN = ["com_webgbooking", "plg_system_webgbooking", "plg_task_webgbookingreminders", "plg_webservices_webgbooking"]
FIXED_TIME = (2026, 10, 18, 0, 0, 0)


def zip_dir(src_dir, dest_zip, skip=None):
    """Zip the CONTENT of src_dir (no wrapping folder), sorted, with fixed timestamps (reproducible)."""
    skip = skip or []
    entries = []
    for base, dirs, files in os.walk(src_dir):
        dirs.sort()
        for f in sorted(files):
            full = os.path.join(base, f)
            rel = os.path.relpath(full, src_dir).replace(os.sep, "/")
            if any(re.fullmatch(p, rel) for p in skip):
                continue
            entries.append((rel, full))
    with zipfile.ZipFile(dest_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for rel, full in entries:
            info = zipfile.ZipInfo(rel, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            with open(full, "rb") as fh:
                z.writestr(info, fh.read())


# What belongs to the paid packages (WebG Booking Advance, private repo WebG-it/webgbooking-advance) and must never reach this
# public repo or its package: their plugin folders and files, and their namespace WebG\\Plugin\\Webgbooking\\<Pack>. The test
# plugin of the e2e suite (tools/e2e/mock/probe) is outside src/ and never enters the package.
PAID_DIR = re.compile(r"^plg_webgbooking_")
PAID_NS = re.compile(r"WebG\\+Plugin\\+Webgbooking\\+[A-Z]")
PAID_NAME = re.compile(r"plg_webgbooking_|webgbooking_(studio|clinica|comunicazione|corsi)")

# The licence library travels inside the package (free, GPL). It holds plg_webgbooking_licence, the plugin that answers "is this
# package licensed?": the only name of that group allowed, and only inside this file, that must be exactly the one reviewed.
LICENCE_ZIP = "libs/pkg_webglicense.zip"
LICENCE_SHA = "4bd46f9513f2d672853779c771db950b91090d40a2033cd4a25b069151f08015"  # pkg_webglicense 1.2.3
LICENCE_OK = re.compile(r"^(packages|language)/([^/]+/)*plg_webgbooking_licence\b")


def paid_leftovers(src_root):
    """Names of the files and folders of src/ that belong to a paid package (empty list = clean)."""
    found = []
    for base, dirs, files in os.walk(src_root):
        for d in dirs:
            if PAID_DIR.match(d):
                found.append(os.path.relpath(os.path.join(base, d), src_root).replace(os.sep, "/"))
        for f in files:
            rel = os.path.relpath(os.path.join(base, f), src_root).replace(os.sep, "/")
            if PAID_NAME.search(f):
                found.append(rel)
            elif f.endswith((".php", ".xml", ".ini", ".json")):
                try:
                    if PAID_NS.search(open(os.path.join(base, f), encoding="utf-8").read()):
                        found.append(rel + " (namespace of a paid package)")
                except (UnicodeDecodeError, OSError):
                    pass
    return found


def paid_in_zip(source, nested=False):
    """Same check on the finished package: every entry name, and the zips nested inside it."""
    import io
    found = []
    with zipfile.ZipFile(io.BytesIO(source) if nested else source) as z:
        for n in z.namelist():
            if PAID_NAME.search(n):
                found.append(n)
            elif n.endswith(".zip") and not nested:
                data = z.read(n)
                ok = n == LICENCE_ZIP and hashlib.sha256(data).hexdigest() == LICENCE_SHA
                found += ["%s/%s" % (n, x) for x in paid_in_zip(data, True) if not (ok and LICENCE_OK.match(x))]
    return found


def manifest_version(path):
    m = re.search(r"<version>([^<]+)</version>", open(path, encoding="utf-8").read())
    return m.group(1).strip()


def main():
    pkg_dir = os.path.join(SRC, "pkg_webgbooking")
    packages = os.path.join(pkg_dir, "packages")
    os.makedirs(packages, exist_ok=True)

    for child in CHILDREN:
        zip_dir(os.path.join(SRC, child), os.path.join(packages, child + ".zip"))

    version = manifest_version(os.path.join(pkg_dir, "pkg_webgbooking.xml"))

    # Everything that carries a version must agree, or the build stops (the asset cache-buster stayed on an old
    # number for two releases because nothing checked it).
    plugin = open(os.path.join(SRC, "plg_system_webgbooking", "src", "Extension", "Webgbooking.php"), encoding="utf-8").read()
    asset = re.search(r"const ASSET_VER = '([^']+)'", plugin).group(1)
    wrong = {"ASSET_VER": asset} if asset != version else {}
    for child, manifest in (("com_webgbooking", "com_webgbooking.xml"), ("plg_system_webgbooking", "webgbooking.xml"), ("plg_task_webgbookingreminders", "webgbookingreminders.xml"), ("plg_webservices_webgbooking", "webgbooking.xml")):
        v = manifest_version(os.path.join(SRC, child, manifest))
        if v != version:
            wrong[child] = v
    if re.search(r"\$wgbVer\s*=\s*'[0-9]", open(os.path.join(SRC, "plg_system_webgbooking", "yootheme", "elements", "booking", "templates", "template.php"), encoding="utf-8").read()):
        wrong["template.php wgbVer"] = "hard-coded"
    import json
    jav = json.load(open(os.path.join(SRC, "com_webgbooking", "media", "joomla.asset.json"), encoding="utf-8")).get("version")
    if jav != version:
        wrong["joomla.asset.json"] = jav
    if wrong:
        sys.exit("version mismatch: package is %s but %s" % (version, wrong))
    # language gate: en-GB and it-IT in step, every key used exists, no visible text written in the code
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "lang_check.py"), "--quiet"], capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("language check failed: " + r.stdout + r.stderr)
    bad = paid_leftovers(SRC)
    if bad:
        sys.exit("build stopped: files of a paid package (WebG Booking Advance) in the public core: %s" % bad)
    dist = os.path.join(ROOT, "dist")
    os.makedirs(dist, exist_ok=True)
    out = os.path.join(dist, "pkg_webgbooking-%s.zip" % version)
    part = out + ".part"
    zip_dir(pkg_dir, part)

    bad = paid_in_zip(part)
    if bad:
        os.remove(part)
        sys.exit("build stopped: the package contains files of a paid package (WebG Booking Advance): %s" % bad)
    os.replace(part, out)

    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()
    print("package %s\nfile    %s\nsha256  %s" % (version, out, sha))

    if "--xml" in sys.argv:
        p = os.path.join(ROOT, "updates-pkg.xml")
        x = open(p, encoding="utf-8").read()
        x = re.sub(r"<version>[^<]+</version>", "<version>%s</version>" % version, x, count=1)
        x = re.sub(r"(dist/pkg_webgbooking-)[0-9.]+(\.zip)", r"\g<1>%s\g<2>" % version, x)
        x = re.sub(r"<sha256>[^<]+</sha256>", "<sha256>%s</sha256>" % sha, x)
        x = x.replace("(component + system plugin)", "(component + system plugin + reminders task)")
        # PHP minimum in the update entry (README: Joomla 5 or 6, PHP 8.2+). Added once, never duplicated; the entry
        # already published is not edited by hand, the next release carries it.
        if "<php_minimum>" not in x:
            eol = "\r\n" if "\r\n" in x else "\n"
            x = re.sub(r"(<targetplatform [^>]*/>)", lambda m: m.group(1) + eol + "        <php_minimum>8.2</php_minimum>", x, count=1)
        open(p, "w", encoding="utf-8", newline="").write(x)
        print("updates-pkg.xml updated")


if __name__ == "__main__":
    main()

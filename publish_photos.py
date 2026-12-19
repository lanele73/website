#!/usr/bin/env python3
"""Publish Lightroom exports to the website.

For every JPEG in the export folder this script:
  1. reads the title, GPS location and size from the file's metadata (via exiftool),
  2. strips the metadata except copyright, color profile and orientation, so no GPS goes public,
  3. uploads the stripped copy to Cloudinary,
  4. adds the photo to photos.js (or, for a re-export of a photo already on the site,
     replaces the image and updates its aspect ratio).

Your exported files are only read, never changed or moved.

Usage:
  python3 publish_photos.py            # dry run: shows what would happen, changes nothing
  python3 publish_photos.py --upload   # does it
Then review the photos.js changes, commit and push.

Lightroom setup:
  - Give each photo a Title (Info panel). It becomes the caption. Without one, the title is
    guessed from the file name and you get a warning.
  - Export with metadata "All" and location info included, so the script can place the photo
    on the map. The script removes the GPS before upload.
  - Name the file after the photo (e.g. tam_coc_field.jpg). To replace a photo already on the
    site, export it with the name of its publicId without the 6-character suffix
    (e.g. banff.jpg for banff_xcehev).

Needs exiftool (brew install exiftool) and CLOUDINARY_URL in the ignored .env file for --upload.
"""

import argparse
import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PHOTOS_FILE = ROOT / "photos.js"
DEFAULT_FOLDER = Path.home() / "Pictures/Lightroom Saved Photos/cloudinary"

# Lightroom writes English country names; the site uses each country's own name.
# Add a line here when you publish from a new country.
COUNTRY_NAMES = {
    "brazil": "Brasil",
    "canada": "Canada",
    "costa rica": "Costa Rica",
    "iceland": "Ísland",
    "philippines": "Pilipinas",
    "switzerland": "Schwiiz",
    "taiwan": "臺灣",
    "thailand": "ประเทศไทย",
    "venezuela": "Venezuela",
    "vietnam": "Việt Nam",
    "viet nam": "Việt Nam",
}
# Without a country in the metadata, reuse the location of a photo already on the site within this distance.
NEAREST_PHOTO_KM = 100

ENTRY_PATTERN = re.compile(
    r"^(?P<indent>\s*)(?P<comment>//\s*)?\{\s*publicId:\s*'(?P<id>(?:[^'\\]|\\.)*)'\s*,"
    r"\s*title:\s*'(?P<title>(?:[^'\\]|\\.)*)'\s*,"
    r"\s*location:\s*'(?P<location>(?:[^'\\]|\\.)*)'\s*,"
    r"\s*coordinates:\s*(?P<coords>null|\[[^\]]*\])"
    r"(?:\s*,\s*aspectRatio:\s*(?P<ratio>[\d.]+))?\s*\},?\s*$"
)


class PublishError(Exception):
    pass


def slug(value):
    ascii_value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_value.casefold()).strip("_")


def js_string(value):
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


def js_unescape(value):
    return re.sub(r"\\(.)", r"\1", value)


def base_id(public_id):
    return re.sub(r"_[a-z0-9]{6}$", "", public_id, flags=re.IGNORECASE)


def format_entry(indent, public_id, title, location, coordinates, aspect_ratio):
    coords = "null" if coordinates is None else f"[{coordinates[0]}, {coordinates[1]}]"
    return (f"{indent}{{ publicId: {js_string(public_id)}, title: {js_string(title)}, "
            f"location: {js_string(location)}, coordinates: {coords}, aspectRatio: {aspect_ratio} }},")


# ---------------------------------------------------------------- photos.js

def read_entries():
    entries = []
    for number, line in enumerate(PHOTOS_FILE.read_text(encoding="utf-8").split("\n")):
        match = ENTRY_PATTERN.match(line)
        if not match:
            continue
        coords = None
        if match["coords"] != "null":
            coords = [float(part) for part in match["coords"].strip("[]").split(",")]
        entries.append({
            "line": number,
            "indent": match["indent"],
            "commented": bool(match["comment"]),
            "public_id": unicodedata.normalize("NFC", js_unescape(match["id"])),
            "title": js_unescape(match["title"]),
            "location": js_unescape(match["location"]),
            "coordinates": coords,
            "aspect_ratio": float(match["ratio"]) if match["ratio"] else None,
        })
    if not entries:
        raise PublishError("Could not find any photo entries in photos.js")
    return entries


def append_entry(row):
    lines = PHOTOS_FILE.read_text(encoding="utf-8").split("\n")
    closing = max(i for i, line in enumerate(lines) if line.strip() == "];")
    lines.insert(closing, format_entry("    ", row["public_id"], row["title"], row["location"],
                                       row["coordinates"], row["aspect_ratio"]))
    PHOTOS_FILE.write_text("\n".join(lines), encoding="utf-8")


def update_entry(row):
    entry = row["entry"]
    lines = PHOTOS_FILE.read_text(encoding="utf-8").split("\n")
    match = ENTRY_PATTERN.match(lines[entry["line"]])
    if not match or unicodedata.normalize("NFC", js_unescape(match["id"])) != entry["public_id"]:
        raise PublishError(f"photos.js changed while publishing; check the entry for {entry['public_id']}")
    new_line = format_entry(entry["indent"], entry["public_id"], entry["title"], entry["location"],
                            row["coordinates"], row["aspect_ratio"])
    if entry["commented"]:
        new_line = entry["indent"] + "// " + new_line.lstrip()
    lines[entry["line"]] = new_line
    PHOTOS_FILE.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- metadata

def require_exiftool():
    if not shutil.which("exiftool"):
        raise PublishError("exiftool is not installed. Install it with: brew install exiftool")


def read_metadata(paths):
    command = [
        "exiftool", "-json", "-n", "-charset", "UTF8",
        "-XMP-dc:Title", "-IPTC:ObjectName", "-XMP-photoshop:Country",
        "-IPTC:Country-PrimaryLocationName", "-Composite:GPSLatitude", "-Composite:GPSLongitude",
        "-File:ImageWidth", "-File:ImageHeight", "-EXIF:Orientation",
        *[str(path) for path in paths],
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode not in (0, 1) or not result.stdout.strip():
        raise PublishError(f"exiftool could not read the exports: {result.stderr.strip()}")
    return {Path(item["SourceFile"]).name: item for item in json.loads(result.stdout)}


def strip_metadata(source, destination):
    """Copy the image without metadata, keeping only copyright, color profile and orientation."""
    command = [
        "exiftool", "-q", "-all=", "-tagsFromFile", "@",
        "-EXIF:Copyright", "-ICC_Profile", "-EXIF:Orientation",
        "-o", str(destination), str(source),
    ]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0 or not destination.exists():
        raise PublishError(f"Could not strip metadata from {source.name}: {result.stderr.strip()}")

    check = subprocess.run(["exiftool", "-json", "-GPS:all", "-XMP:all", "-IPTC:all", str(destination)],
                           capture_output=True, text=True)
    leftovers = [key for key in json.loads(check.stdout or "[{}]")[0] if key != "SourceFile"]
    if leftovers:
        raise PublishError(f"Metadata still present after stripping {source.name}: {', '.join(leftovers)}")


def text_value(value):
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value).strip() if value is not None else ""


def distance_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def choose_location(country, coordinates, entries, warnings):
    if country:
        name = COUNTRY_NAMES.get(country.casefold())
        if name:
            return name
        warnings.append(f"country '{country}' is not in COUNTRY_NAMES; using it as written")
        return country
    if coordinates:
        located = [entry for entry in entries if entry["coordinates"] and entry["location"]]
        if located:
            nearest = min(located, key=lambda entry: distance_km(coordinates, entry["coordinates"]))
            if distance_km(coordinates, nearest["coordinates"]) <= NEAREST_PHOTO_KM:
                return nearest["location"]
    warnings.append("no country found; location left empty")
    return ""


# ---------------------------------------------------------------- plan

def build_plan(folder):
    entries = read_entries()
    known_ids = {entry["public_id"] for entry in entries}
    files = sorted(
        path for path in folder.iterdir()
        if path.is_file() and not path.name.startswith(".") and path.suffix.casefold() in {".jpg", ".jpeg"}
    )
    if not files:
        return [], entries
    metadata = read_metadata(files)

    plan = []
    planned_ids = {}
    for path in files:
        info = metadata.get(path.name, {})
        warnings = []
        key = slug(path.stem)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:6]

        width, height = info.get("ImageWidth"), info.get("ImageHeight")
        if not width or not height:
            raise PublishError(f"Could not read the image size of {path.name}")
        if info.get("Orientation") in (5, 6, 7, 8):
            width, height = height, width
        aspect_ratio = round(width / height, 4)

        coordinates = None
        latitude, longitude = info.get("GPSLatitude"), info.get("GPSLongitude")
        if isinstance(latitude, (int, float)) and isinstance(longitude, (int, float)):
            coordinates = [round(latitude, 6), round(longitude, 6)]

        meta_title = text_value(info.get("Title")) or text_value(info.get("ObjectName"))
        country = text_value(info.get("Country")) or text_value(info.get("Country-PrimaryLocationName"))
        row = {"path": path, "aspect_ratio": aspect_ratio, "warnings": warnings}

        matches = [entry for entry in entries if key in {slug(entry["public_id"]), slug(base_id(entry["public_id"]))}]
        if len(matches) > 1:
            names = ", ".join(entry["public_id"] for entry in matches)
            raise PublishError(f"{path.name} matches several photos on the site ({names}); rename it to the full publicId")

        if matches and matches[0]["public_id"].endswith(f"_{digest}"):
            # This exact file was published by this script before.
            row.update(kind="skip", public_id=matches[0]["public_id"])
        elif matches:
            entry = matches[0]
            if meta_title and slug(meta_title) != slug(entry["title"]):
                raise PublishError(
                    f"{path.name} looks like a re-export of '{entry['title']}' ({entry['public_id']}), "
                    f"but its Lightroom title is '{meta_title}'. Rename the file if it is a different photo."
                )
            row.update(kind="replace", entry=entry, public_id=entry["public_id"], title=entry["title"],
                       location=entry["location"], coordinates=entry["coordinates"] or coordinates)
            if entry["coordinates"] and coordinates and distance_km(entry["coordinates"], coordinates) > 1:
                warnings.append("GPS in the file differs from photos.js by more than 1 km; kept photos.js")
            if entry["commented"]:
                warnings.append("this photo is commented out in photos.js, so it stays hidden")
        else:
            title = meta_title
            if not title:
                title = " ".join(word.capitalize() for word in re.split(r"[_\-\s]+", path.stem) if word)
                warnings.append("no Lightroom title; title guessed from the file name")
            if not coordinates:
                warnings.append("no GPS in the file; the photo will not appear on the map")
            public_id = f"{slug(title) or key}_{digest}"
            kind = "skip" if public_id in known_ids else "new"
            row.update(kind=kind, public_id=public_id, title=title, coordinates=coordinates,
                       location=choose_location(country, coordinates, entries, warnings))

        if row["kind"] != "skip":
            if row["public_id"] in planned_ids:
                raise PublishError(f"{path.name} and {planned_ids[row['public_id']]} would both publish as {row['public_id']}")
            planned_ids[row["public_id"]] = path.name
        plan.append(row)
    return plan, entries


def describe(row):
    name = row["path"].name
    if row["kind"] == "skip":
        return f"SKIP     {name}: already on the site as {row['public_id']}"
    place = ", ".join(part for part in [row["location"], str(row["coordinates"]) if row["coordinates"] else "no map pin"] if part)
    if row["kind"] == "replace":
        old_ratio = row["entry"]["aspect_ratio"]
        ratio = f"ratio {old_ratio} -> {row['aspect_ratio']}" if old_ratio != row["aspect_ratio"] else f"ratio {row['aspect_ratio']}"
        return f"REPLACE  {name} -> {row['public_id']}  '{row['title']}'  ({ratio})"
    return f"ADD      {name} -> {row['public_id']}  '{row['title']}'  ({place}; ratio {row['aspect_ratio']})"


# ---------------------------------------------------------------- Cloudinary

def load_credentials():
    values = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for raw_line in env_file.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].lstrip()
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip().strip("\"'")

    parsed = urllib.parse.urlsplit(os.environ.get("CLOUDINARY_URL") or values.get("CLOUDINARY_URL") or "")
    if parsed.scheme != "cloudinary" or not parsed.username or not parsed.password or not parsed.hostname:
        raise PublishError("Set CLOUDINARY_URL in the ignored .env file before uploading")
    return {
        "api_key": urllib.parse.unquote(parsed.username),
        "api_secret": urllib.parse.unquote(parsed.password),
        "cloud_name": parsed.hostname,
    }


def get_resource(public_id, credentials):
    token = base64.b64encode(f"{credentials['api_key']}:{credentials['api_secret']}".encode()).decode()
    quoted = urllib.parse.quote(public_id, safe="")
    url = f"https://api.cloudinary.com/v1_1/{credentials['cloud_name']}/resources/image/upload/{quoted}"
    request = urllib.request.Request(url, headers={"Authorization": f"Basic {token}"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise PublishError(f"Cloudinary lookup failed for {public_id} (HTTP {error.code})") from None
    except urllib.error.URLError:
        raise PublishError("Could not reach Cloudinary") from None


def upload(row, image_bytes, credentials):
    parameters = {
        "timestamp": str(int(time.time())),
        "public_id": row["public_id"],
        "overwrite": "true" if row["kind"] == "replace" else "false",
    }
    if row["kind"] == "replace":
        parameters["invalidate"] = "true"
    signed = "&".join(f"{key}={value}" for key, value in sorted(parameters.items()))
    parameters["signature"] = hashlib.sha1((signed + credentials["api_secret"]).encode("utf-8")).hexdigest()
    parameters["api_key"] = credentials["api_key"]

    boundary = uuid.uuid4().hex
    chunks = []
    for key, value in parameters.items():
        chunks += [f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode()]
    chunks += [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"photo.jpg\"\r\n"
        "Content-Type: image/jpeg\r\n\r\n".encode(),
        image_bytes,
        f"\r\n--{boundary}--\r\n".encode(),
    ]
    endpoint = f"https://api.cloudinary.com/v1_1/{credentials['cloud_name']}/image/upload"
    request = urllib.request.Request(endpoint, data=b"".join(chunks),
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise PublishError(f"Upload failed for {row['path'].name} (HTTP {error.code})") from None
    except urllib.error.URLError:
        raise PublishError(f"Could not upload {row['path'].name}: network error") from None


# ---------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--folder", type=Path, default=DEFAULT_FOLDER, help=f"export folder (default: {DEFAULT_FOLDER})")
    parser.add_argument("--upload", action="store_true", help="upload and update photos.js; without it, only a dry run")
    args = parser.parse_args()

    require_exiftool()
    if not args.folder.is_dir():
        raise PublishError(f"Export folder not found: {args.folder}")

    plan, _ = build_plan(args.folder)
    if not plan:
        print(f"No JPEG exports in {args.folder}")
        return

    for row in plan:
        print(describe(row))
        for warning in row["warnings"]:
            print(f"           ! {warning}")
    work = [row for row in plan if row["kind"] != "skip"]
    print(f"\n{sum(r['kind'] == 'new' for r in work)} to add, {sum(r['kind'] == 'replace' for r in work)} to replace, "
          f"{len(plan) - len(work)} already published.")

    if not args.upload:
        print("Dry run: nothing was uploaded or changed. Run again with --upload to publish.")
        return
    if not work:
        return

    credentials = load_credentials()
    for row in work:
        if row["kind"] == "new" and get_resource(row["public_id"], credentials) is not None:
            raise PublishError(f"{row['public_id']} already exists on Cloudinary but not in photos.js; nothing was uploaded")

    with tempfile.TemporaryDirectory() as temp:
        for number, row in enumerate(work, start=1):
            stripped = Path(temp) / f"{number}.jpg"
            strip_metadata(row["path"], stripped)
            image_bytes = stripped.read_bytes()

            if row["kind"] == "replace":
                current = get_resource(row["public_id"], credentials)
                if current and current.get("etag") == hashlib.md5(image_bytes).hexdigest():
                    print(f"{number}/{len(work)} UNCHANGED {row['path'].name}: Cloudinary already has this exact image")
                    if row["entry"]["aspect_ratio"] != row["aspect_ratio"] or row["entry"]["coordinates"] != row["coordinates"]:
                        update_entry(row)
                    continue

            response = upload(row, image_bytes, credentials)
            if response.get("public_id") != row["public_id"]:
                raise PublishError(f"Cloudinary stored {row['path'].name} as {response.get('public_id')}, expected {row['public_id']}")
            if row["kind"] == "replace":
                update_entry(row)
            else:
                append_entry(row)
            print(f"{number}/{len(work)} {row['kind'].upper()} {row['path'].name} -> {row['public_id']}")

    print("\nDone. Review the photos.js changes (git diff photos.js), then commit and push to publish.")


if __name__ == "__main__":
    try:
        main()
    except PublishError as error:
        sys.exit(f"Error: {error}")

#!/usr/bin/env python3
"""Copy the two public SongHub releases to this repository."""

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

SOURCE = "jpdcs/SongHub-Android"
TAGS = ("Songfile_47998", "1.0.0")
MARKER = "<!-- copied-from-jpdcs-SongHub-Android -->"


def gh(*args):
    return subprocess.run(["gh", *args], check=True, text=True, stdout=subprocess.PIPE).stdout


def api(path, *args):
    return json.loads(gh("api", path, *args))


def list_releases(target):
    pages = api(f"repos/{target}/releases?per_page=100", "--paginate", "--slurp")
    return {release["tag_name"]: release for page in pages for release in page}


def valid_assets(release):
    assets = {}
    for asset in release["assets"]:
        name = asset["name"]
        digest = asset.get("digest") or ""
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name in {".", ".."}:
            raise ValueError(f"Unsafe asset name: {name!r}")
        if name in assets or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise ValueError(f"Missing checksum or duplicate asset: {name}")
        assets[name] = asset
    if not assets:
        raise ValueError("The source release has no assets")
    return assets


def matching(asset, expected):
    return asset["size"] == expected["size"] and asset.get("digest") == expected["digest"]


def copy_release(tag, target, commit, existing):
    source = api(f"repos/{SOURCE}/releases/tags/{tag}")
    expected = valid_assets(source)
    release = existing.get(tag)

    if release:
        uploaded = {asset["name"]: asset for asset in release["assets"]}
        if any(name not in expected or not matching(asset, expected[name])
               for name, asset in uploaded.items()):
            raise ValueError(f"Release {tag} has different assets; refusing to overwrite it")
        if not release["draft"]:
            if uploaded.keys() == expected.keys():
                print(f"Release {tag} already contains all matching assets", flush=True)
                return
            raise ValueError(f"Release {tag} already exists; refusing to change it")
        if MARKER not in (release.get("body") or ""):
            raise ValueError(f"Draft {tag} was not created by this workflow")
    else:
        uploaded = {}
        notes = (source.get("body") or "") + "\n\n" + MARKER + "\n"
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8") as notes_file:
            notes_file.write(notes)
            notes_file.flush()
            gh("release", "create", tag, "--repo", target, "--target", commit,
               "--draft", "--title", source.get("name") or tag,
               "--notes-file", notes_file.name)

    with tempfile.TemporaryDirectory() as directory:
        for name, asset in expected.items():
            if name in uploaded:
                continue
            url = asset["browser_download_url"]
            if url != f"https://github.com/{SOURCE}/releases/download/{tag}/{name}":
                raise ValueError(f"Unexpected download URL for {name}")
            path = Path(directory) / name
            print(f"Downloading {tag}/{name}", flush=True)
            subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error",
                            "--retry", "3", "--retry-all-errors", "--output", str(path),
                            f"{url}?copy={time.time_ns()}"], check=True)
            digest = hashlib.sha256()
            with path.open("rb") as file:
                for chunk in iter(lambda: file.read(1024 * 1024), b""):
                    digest.update(chunk)
            if path.stat().st_size != asset["size"] or f"sha256:{digest.hexdigest()}" != asset["digest"]:
                raise ValueError(f"Downloaded asset failed verification: {name}")
            gh("release", "upload", tag, str(path), "--repo", target)
            path.unlink()

    # The tag endpoint only returns published releases, so look up our draft
    # in the authenticated release listing before verifying its assets.
    result = list_releases(target).get(tag)
    if not result or not result["draft"] or MARKER not in (result.get("body") or ""):
        raise ValueError(f"Workflow draft {tag} was not found")
    actual = {asset["name"]: asset for asset in result["assets"]}
    if actual.keys() != expected.keys() or any(
        not matching(actual[name], asset) for name, asset in expected.items()
    ):
        raise ValueError(f"Uploaded assets for {tag} did not pass verification")
    gh("release", "edit", tag, "--repo", target, "--draft=false")
    print(f"Published {tag}", flush=True)


def main():
    target = os.environ["TARGET_REPOSITORY"]
    if target.lower() != "eddielynganda/vanlynokey-android":
        raise ValueError("Unexpected target repository")
    existing = list_releases(target)
    for tag in TAGS:
        copy_release(tag, target, os.environ["TARGET_COMMIT"], existing)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Keeps Casks/tasque.rb in step with the Mac installer that tasque.club serves.

The site lists its newest installer in /downloads/latest.json (`npm run release` writes it, and it
goes live when the site deploys). This script reads that list:

    update_cask.py check   says whether the cask is behind the site
    update_cask.py write   downloads the installer, checks its size and SHA-256 against the list,
                           and rewrites Casks/tasque.rb for it

In GitHub Actions both print their results as step outputs (changed, version).
TASQUE_SITE points it at another copy of the site, for testing. With TASQUE_SOFT_FAIL=true (the
scheduled runs), `check` only warns when the site can't be reached, and the next run tries again.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

SITE = os.environ.get("TASQUE_SITE", "https://tasque.club").rstrip("/")
CASK = Path(__file__).resolve().parents[2] / "Casks" / "tasque.rb"
APP_ID = "com.tasque.desktop"
# Homebrew's names for macOS versions, for `depends_on macos:`.
MACOS_NAMES = {
    "10.15": "catalina", "11": "big_sur", "12": "monterey", "13": "ventura",
    "14": "sonoma", "15": "sequoia", "26": "tahoe",
}
DEFAULT_MIN_MACOS = "12.0"  # until the site's list says (tauri.conf.json minimumSystemVersion)


class Unreachable(Exception):
    """The site didn't answer: down, mid-deploy, or a network problem between it and GitHub."""


def fetch(url: str, tries: int = 3) -> bytes:
    """The body at url, trying again a couple of times: the site can be in the middle of a deploy."""
    for attempt in range(1, tries + 1):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "kisnaa0709-homebrew-tap", "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # network errors, or 5xx while the site restarts
            if attempt == tries:
                raise Unreachable(f"Couldn't fetch {url}: {e}") from e
            time.sleep(15 * attempt)
    raise AssertionError("unreachable")


def site_build() -> dict:
    """The Mac installer the site serves now, each field checked before it goes into the cask."""
    listing = json.loads(fetch(f"{SITE}/downloads/latest.json?t={int(time.time())}"))
    mac = (listing.get("files") or {}).get("mac")
    if not isinstance(mac, dict):
        sys.exit("The site's latest.json lists no Mac installer.")
    patterns = {
        "file": r"[\w.+-]+\.dmg",
        "version": r"\d+(\.\d+){1,3}([-+][0-9A-Za-z.-]+)?",
        "sha256": r"[0-9a-f]{64}",
        "arch": r"arm64|x64|x86_64|universal",
    }
    for key, pattern in patterns.items():
        if not isinstance(mac.get(key), str) or not re.fullmatch(pattern, mac[key]):
            sys.exit(f"The site's latest.json has an unexpected {key}: {mac.get(key)!r}")
    if not re.fullmatch(r"\d+(\.\d+){0,2}", str(mac.get("minMacos") or DEFAULT_MIN_MACOS)):
        sys.exit(f"The site's latest.json has an unexpected minMacos: {mac.get('minMacos')!r}")
    return mac


def cask_now() -> tuple[str | None, str | None]:
    """(version, sha256) in the cask as it is now."""
    if not CASK.exists():
        return None, None
    text = CASK.read_text()
    version = re.search(r'^\s*version "([^"]+)"', text, re.M)
    sha = re.search(r'^\s*sha256 "([0-9a-f]{64})"', text, re.M)
    return (version.group(1) if version else None), (sha.group(1) if sha else None)


def macos_requirement(min_macos: str) -> str:
    """`depends_on macos: :monterey` (Monterey or later) for "12.0", or nothing when Homebrew has no name for it."""
    parts = min_macos.split(".")
    name = MACOS_NAMES.get(".".join(parts[:2])) if parts[0] == "10" else MACOS_NAMES.get(parts[0])
    return f"  depends_on macos: :{name}\n" if name else ""


def render(mac: dict, site: str = SITE) -> str:
    """The whole cask for one installer."""
    version = mac["version"]
    url_file = mac["file"].replace(version, "#{version}")
    arch = {"arm64": "  depends_on arch: :arm64\n", "x64": "  depends_on arch: :x86_64\n", "x86_64": "  depends_on arch: :x86_64\n"}.get(mac["arch"], "")
    return (
        'cask "tasque" do\n'
        f'  version "{version}"\n'
        f'  sha256 "{mac["sha256"]}"\n'
        "\n"
        f'  url "{site}/downloads/{url_file}"\n'
        '  name "Tasque"\n'
        '  desc "Task switcher that restores your apps, folders and tabs"\n'
        f'  homepage "{site}/"\n'
        "\n"
        "  livecheck do\n"
        f'    url "{site}/downloads/latest.json"\n'
        "    strategy :json do |json|\n"
        '      json["version"]\n'
        "    end\n"
        "  end\n"
        "\n"
        "  auto_updates true\n"
        f"{arch}{macos_requirement(str(mac.get('minMacos') or DEFAULT_MIN_MACOS))}"
        "\n"
        '  app "Tasque.app"\n'
        "\n"
        f'  uninstall quit: "{APP_ID}"\n'
        "\n"
        "  zap trash: [\n"
        f'    "~/Library/Application Support/{APP_ID}",\n'
        f'    "~/Library/Caches/{APP_ID}",\n'
        f'    "~/Library/LaunchAgents/{APP_ID}.plist",\n'
        f'    "~/Library/Preferences/{APP_ID}.plist",\n'
        f'    "~/Library/Saved Application State/{APP_ID}.savedState",\n'
        f'    "~/Library/WebKit/{APP_ID}",\n'
        "  ]\n"
        "end\n"
    )


def output(**values: str) -> None:
    """Prints the results, and hands them to the next workflow steps when run in GitHub Actions."""
    for key, value in values.items():
        print(f"{key}={value}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            for key, value in values.items():
                f.write(f"{key}={value}\n")


def check() -> None:
    try:
        mac = site_build()
    except Unreachable as e:
        if os.environ.get("TASQUE_SOFT_FAIL") != "true":
            raise
        print(f"::warning::{e}. Trying again on the next scheduled run.")
        output(changed="false", version="")
        return
    behind = cask_now() != (mac["version"], mac["sha256"])
    print(f"The site serves Tasque {mac['version']}; the cask has {cask_now()[0] or 'nothing'}.")
    output(changed="true" if behind else "false", version=mac["version"])


def write() -> None:
    mac = site_build()
    url = f"{SITE}/downloads/{mac['file']}"
    print(f"Downloading {url}")
    data = fetch(url)
    if isinstance(mac.get("bytes"), int) and len(data) != mac["bytes"]:
        sys.exit(f"The installer is {len(data)} bytes, but latest.json says {mac['bytes']}. Not updating the cask.")
    sha = hashlib.sha256(data).hexdigest()
    if sha != mac["sha256"]:
        sys.exit(f"The installer's SHA-256 is {sha}, but latest.json says {mac['sha256']}. Not updating the cask.")
    new = render(mac)
    old = CASK.read_text() if CASK.exists() else ""
    CASK.parent.mkdir(parents=True, exist_ok=True)
    CASK.write_text(new)
    print(f"{'Updated' if new != old else 'Checked'} Casks/tasque.rb for Tasque {mac['version']} ({len(data):,} bytes, SHA-256 {sha}).")
    output(changed="true" if new != old else "false", version=mac["version"])


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if command == "check":
            check()
        elif command == "write":
            write()
        else:
            sys.exit("Usage: update_cask.py check|write")
    except Unreachable as e:
        sys.exit(str(e))

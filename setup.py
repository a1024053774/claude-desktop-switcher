"""
py2app build script.

Usage:
    python setup.py py2app

This creates a standalone macOS .app bundle in the dist/ folder.
The .app is fully standalone — no Python install needed on the target machine.
"""

from setuptools import setup

# py2app conflicts with pyproject.toml's install_requires,
# so we keep this file minimal and self-contained.
APP = ["src/claude_switcher/desktop_app.py"]

OPTIONS = {
    "argv_emulation": False,
    # LSUIElement=True = menu bar app only (no Dock icon, no Cmd+Tab entry)
    "plist": {
        "CFBundleName": "Claude Desktop Switcher",
        "CFBundleDisplayName": "Claude Desktop Switcher",
        "CFBundleIdentifier": "io.github.a1024053774.claude-desktop-switcher",
        "CFBundleVersion": "0.5.1",
        "CFBundleShortVersionString": "0.5.1",
        "LSUIElement": True,
        "LSMinimumSystemVersion": "12.0",
    },
    # Include our package + rumps and its dependencies
    "packages": ["claude_switcher", "rumps"],
    "includes": ["objc", "Foundation", "AppKit"],
    "excludes": ["pytest", "_pytest", "pygments", "iniconfig", "pluggy", "setuptools.tests"],
    "resources": ["src/claude_switcher/resources", "LICENSE", "NOTICE"],
}

setup(
    app=APP,
    name="Claude Desktop Switcher",
    options={"py2app": OPTIONS},
)

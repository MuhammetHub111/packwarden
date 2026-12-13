# Changelog

All notable changes to PackWarden will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.16.0] - 2026-12-06

### Added
- Added four existing application screenshots to AppStream metadata.
- The removal confirmation screen now lists the exact install folder of
  each Lutris or GOG (Heroic) game being removed and requires explicitly
  checking it before it will be deleted; any such folder left unchecked is
  kept untouched instead of being removed automatically.
- Epic Games Store titles installed inside a Lutris-managed Wine prefix
  (invisible to Lutris itself, since it only tracks the prefix as a whole)
  are now detected and listed as their own independent entries in the main
  package list, each with its own publisher, version, real installed size
  and icon.
- These Lutris-detected Epic entries can now be removed directly from
  PackWarden, with the same install-path safety checks already used for
  Lutris and GOG (Heroic) games, plus explicit protection for the shared
  Wine prefix and its drive mappings so only the selected game's own files
  are ever deleted.
- Launching a Heroic or a Lutris-detected Epic game now always targets the
  exact installation (or Wine prefix) it actually belongs to, instead of
  relying on an ambiguous system-wide lookup that could silently launch the
  wrong Heroic copy, fail to open the game at all, or launch an unrelated
  application.
- PackWarden can now detect games installed through a native and a
  Flatpak Heroic installation at the same time, instead of only the first
  one it happened to find.
- Heroic Epic game sizes are now calculated from actual disk usage instead
  of an unreliable self-reported value, and a shared installation folder
  is no longer counted more than once toward a single game's size.
- GOG game icons shown through Heroic now use the catalog's dedicated
  square icon image instead of a cropped portrait cover.

### Fixed
- Updated outdated homepage and bug tracker URLs in AppStream metadata.
- Updating the app while a download failed partway through (a real network
  error, not a user cancellation) could leave a leftover `.tar.gz` file in
  `/tmp` indefinitely, since the temporary file was never cleaned up on that
  path.
- The silent auto-update check performed at startup didn't re-verify the
  install type before running. If an `auto_update` preference was somehow
  inherited from a self-install into a different install type sharing the
  same config directory (for example a locally-built Flatpak with broad
  filesystem access), it could silently attempt to create an unrelated
  `~/.local/share/packwarden` directory that had nothing to do with the
  running copy.
- Writing settings to disk used a plain, non-atomic write; an interruption
  partway through could leave `settings.json` corrupted. Settings are now
  written to a temporary file in the same folder and renamed into place only
  once the write is confirmed complete.
- The update downloader's network connection and the self-install backend's
  version-file read weren't always closed after use.
- A Wine program whose registry entry stored its install location, icon
  path, or uninstall command in an unexpected format (seen with some
  third-party installers) could make the Wine scan, or an entire batch
  removal, fail outright and hide every other Wine program along with it.
- `install.sh` only checked for GTK4 and libadwaita before installing; on
  some distributions (seen on Kubuntu) the separate GI-Cairo bridge
  package (`python3-gi-cairo` on Debian/Ubuntu) could be missing even
  though those checks passed, leaving the main package list silently
  blank with no error. The dependency check now also verifies that
  GI-Cairo actually works and names the missing package per distribution
  if it doesn't.
- Re-running install.sh to reinstall or update deleted the current
  installation before checking whether the new download had actually
  succeeded; a failed download, truncated archive, or interrupted
  connection left PackWarden completely uninstalled with no way back.
  install.sh now downloads and verifies the new version in a separate
  location first, and only replaces the current install once it's fully
  ready, automatically restoring the previous version if anything goes
  wrong partway through. It also now stops cleanly when interrupted
  (Ctrl+C) instead of continuing to run after its cleanup step.
- Removing a Lutris or GOG (Heroic) game only checked its install folder
  against a short list of known-critical directories before deleting it; a
  corrupted or tampered local record pointing anywhere else, including a
  different disk, could be deleted without any further check.
- Heroic's icon cache accepted any URL scheme, including `file://`, from
  its own local cache file — a tampered cache entry could make PackWarden
  copy the contents of an arbitrary local file into its icon cache.

### Security
- `host.command_exists()` now passes the command name as a parameter
  instead of interpolating it into a shell string, closing a theoretical
  injection path for any future caller that passes a non-constant name.

### Performance
- Scanning for unused programs re-listed the same few fixed directories
  (`~/.config`, `~/.cache`, `~/.local/share`, `~/.local/state`) once for
  every installed package instead of once per scan. On a system with
  hundreds of packages, this meant hundreds of redundant directory listings
  on every Unused Programs scan. The scan now shares a single directory
  listing across all packages in a batch.

[Unreleased]: https://github.com/MuhammetHub111/packwarden/compare/v0.16.0...HEAD
[0.16.0]: https://github.com/MuhammetHub111/packwarden/compare/v0.15.3...v0.16.0

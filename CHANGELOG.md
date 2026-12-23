# Changelog

All notable changes to PackWarden will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.16.1] - 2026-12-23

### Security
- Removing a critical system package now requires explicitly checking a
  confirmation box — acknowledging that you understand the risk — before
  the removal button becomes active (previously, that button was always
  clickable). The warning itself was also expanded to more clearly
  explain that removing such packages can prevent your computer from
  starting properly, break your graphical desktop environment or
  display, interrupt your network or internet connection, or cause
  serious system instability.
- Packages whose importance depends on your specific setup — such as
  kernel headers and firmware, NVIDIA's Prime GPU-switching tool, or a
  few Arch/CachyOS-specific maintenance packages — now get a separate,
  lighter notice in the removal list instead of either being silently
  ignored or treated as fully critical.
- Critical-package detection, which previously worked reliably mainly on
  Arch-based systems, now also correctly recognizes key system packages
  on Debian, Ubuntu, Fedora, openSUSE, Alpine and Gentoo. It also no
  longer flags a few harmless helper tools (such as NVIDIA's settings
  panel or GRUB's configuration GUI) as critical just because their name
  happens to start with a protected prefix.

### Fixed
- If a single file or folder couldn't be backed up before removal
  (permission denied, vanished mid-scan, etc.), the backup for its
  entire containing directory — not just that one item — silently
  failed, yet the directory was still deleted as if the backup had
  succeeded.
- Opening Properties for a Snap app whose license hadn't been looked up
  yet froze the whole window for up to several seconds while it queried
  the Snap store on the main thread.
- GOG's installed-games record (read by Heroic) is now written more
  safely; an interruption during that specific write can no longer
  corrupt the file.
- A Steam game's install path, shown in the Location column, is now
  checked against the expected Steam library folder.
- Launching some packages could occasionally open the wrong application,
  or nothing at all, when a Flatpak export and a native package shared
  the same name; PackWarden now prefers the package manager's own
  verified file path when one is available.
- The AppStream description and the installed desktop file's wording and
  categories now correctly list all the package managers PackWarden
  supports.
- AppImage files kept in a Desktop or Downloads folder with a
  non-English, non-Turkish name (for example, on a German-language
  system) could go undetected, since only a fixed set of English/Turkish
  folder names was ever checked. PackWarden now also reads your
  system's actual, localized folder paths.
- On Gentoo Prefix installations, or any Portage setup using a custom
  `ROOT`, PackWarden's package list could appear completely empty with
  no explanation, since only the standard `/var/db/pkg` location was
  ever checked. PackWarden now checks the correct location for these
  setups, and prints a clear diagnostic if one still can't be found.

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
- A package with an unexpected or missing name (`None`, a number, etc.) from
  any source could make the entire main package list render empty, even
  though the status bar still showed the correct count — the sort order
  calculation silently failed partway through and never redrew the table.
  The same kind of unexpected value in a Wine program's version or
  publisher field could also crash sorting by those columns.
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

[Unreleased]: https://github.com/MuhammetHub111/packwarden/compare/v0.16.1...HEAD
[0.16.1]: https://github.com/MuhammetHub111/packwarden/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/MuhammetHub111/packwarden/compare/v0.15.3...v0.16.0

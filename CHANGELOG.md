# Changelog

All notable changes to PackWarden will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Added four existing application screenshots to AppStream metadata.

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

### Performance
- Scanning for unused programs re-listed the same few fixed directories
  (`~/.config`, `~/.cache`, `~/.local/share`, `~/.local/state`) once for
  every installed package instead of once per scan. On a system with
  hundreds of packages, this meant hundreds of redundant directory listings
  on every Unused Programs scan. The scan now shares a single directory
  listing across all packages in a batch.

[Unreleased]: https://github.com/MuhammetHub111/packwarden/compare/v0.15.3...HEAD

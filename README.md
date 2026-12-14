# update_starred.py

Automatically update installed programs that originate from your GitHub starred repositories.
> [!IMPORTANT]
> Insert your GitHub username on line 24!

## Overview

This script:
1. Fetches your starred repositories from GitHub (via REST API)
2. Scans your system for installed packages matching those repositories
3. Checks each for available updates via GitHub Releases
4. Optionally downloads and installs updates with a graphical progress bar

Supported installation methods:
- dpkg/apt (.deb packages)
- Git clones (git pull --ff-only)
- Binary executables in PATH (version detection only)
- pip, cargo, flatpak, snap (detection only, auto-update not yet implemented)

## Requirements

- Python 3.8+
- pygame (for GUI progress bar): `pip3 install pygame`
- Git (for git-based updates)
- pkexec or sudo (for package installation)

## Installation

```bash
# Clone or copy the script
cp update_starred.py /home/oleg/update_starred.py
chmod +x /home/oleg/update_starred.py

# Install pygame for GUI
pip3 install pygame

# Optional: add GitHub token for higher API rate limits
export GITHUB_TOKEN=ghp_xxxxxxxxxxxx
```

## Usage

```bash
# Check for updates only (dry run)
python3 /home/oleg/update_starred.py --dry-run --auto-update

# Run with GUI progress bar (default)
python3 /home/oleg/update_starred.py --auto-update

# Run without GUI (for cron, SSH, headless)
python3 /home/oleg/update_starred.py --auto-update --no-gui

# JSON output for scripting
python3 /home/oleg/update_starred.py --auto-update --json

# Check only specific repositories
python3 /home/oleg/update_starred.py --auto-update --only tangency-labs/solidcraft storytold/photocraft

# Exclude repositories
python3 /home/oleg/update_starred.py --auto-update --exclude Artin-cell/TFT-Watch

# Use different GitHub user
python3 /home/oleg/update_starred.py --auto-update --user torvalds
```

### Fish Shell Function

Add to `~/.config/fish/functions/up-prog.fish`:

```fish
function up-prog --description 'Update starred repos with GUI'
    python3 /home/oleg/update_starred.py --auto-update $argv
end
```

Then use:
```fish
up-prog              # with GUI
up-prog --no-gui     # without GUI
up-prog --dry-run    # check only
```

## Command Line Options

| Option | Description |
|--------|-------------|
| `--user USER` | GitHub username to fetch stars from (default: Artin-cell) |
| `--token TOKEN` | GitHub personal access token (or set GITHUB_TOKEN env) |
| `--max-pages N` | Maximum pages of starred repos to fetch (100 per page, default: 5) |
| `--search-dirs DIRS` | Directories to search for git clones (default: ~/projects ~/src ~/git ~/code ~/dev ~/repos ~/) |
| `--auto-update` | Download and install updates when available |
| `--dry-run` | With --auto-update: check and download but do not install |
| `--include-pre` | Include pre-release versions |
| `--no-gui` | Disable pygame GUI, use terminal output only |
| `--json` | Output results as JSON |
| `--only REPO...` | Only process specific repositories (full names) |
| `--exclude REPO...` | Exclude specific repositories |

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | All checked repositories are up to date |
| 1 | Updates available (not all installed) |
| 2 | Error occurred (network, missing asset, install failed) |

## How It Works

### Detection

The script scans these sources for installed packages:

1. **dpkg** - `dpkg-query -W`
2. **pip** - `pip list --format=freeze`
3. **cargo** - `cargo install --list`
4. **flatpak** - `flatpak list --app`
5. **snap** - `snap list`
6. **PATH binaries** - Executables in `$PATH` with `--version` detection
7. **Git clones** - Repositories with `.git` directory in search paths

Matching is done by normalizing names (lowercase, removing `-`, `_`, `.`) and comparing against starred repository names.

### Update Process

For **dpkg** packages:
1. Fetch latest release from GitHub API
2. Find matching `.deb` asset for x86_64 architecture
3. Download with progress bar
4. Verify SHA256 checksum (from SHA256SUMS.txt in release)
5. Install via `pkexec apt install` (falls back to `sudo`)

For **git** repositories:
1. Run `git fetch origin`
2. Run `git merge --ff-only @{u}`

Other methods currently only report available updates.

## Automation

### Systemd Timer (Hourly)

Create `/etc/systemd/system/update-starred.service`:

```ini
[Unit]
Description=Update starred repos
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /home/oleg/update_starred.py --auto-update --no-gui
User=oleg
Environment=DISPLAY=:0
```

Create `/etc/systemd/system/update-starred.timer`:

```ini
[Unit]
Description=Hourly starred repos update

[Timer]
OnCalendar=hourly
Persistent=true

[Install]
WantedBy=timers.target
```

Enable:
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now update-starred.timer
```

### Cron

```bash
# Edit crontab
crontab -e

# Add (runs at minute 0 of every hour)
0 * * * * /usr/bin/python3 /home/oleg/update_starred.py --auto-update --no-gui >> /home/oleg/update_starred.log 2>&1
```

## Configuration

Set GitHub token for higher rate limits (5000/hr vs 60/hr):

```bash
# ~/.bashrc or ~/.config/fish/config.fish
export GITHUB_TOKEN=ghp_xxxxxxxxxxxx
```

## Example Output

```
Fetching starred repos for Artin-cell...
Scanning installed packages...
Found 3 starred repos installed.

=== Summary ===
  tangency-labs/solidcraft (dpkg) UP TO DATE
    Installed: 0.64.0-1 -> Latest: 0.64.0
  storytold/photocraft (dpkg) UPDATE AVAILABLE
    Installed: 0.14.0-1 -> Latest: 0.24.6
  Artin-cell/TFT-Watch (git) UPDATED
    Installed: fff428c -> Latest: 0.3.8

Total: 3 | Updated: 1 | Updates available: 1
```

## JSON Output Format

```json
{
  "user": "Artin-cell",
  "total_starred": 11,
  "installed_count": 3,
  "results": [
    {
      "repo": "tangency-labs/solidcraft",
      "method": "dpkg",
      "installed_version": "0.64.0-1",
      "checked": true,
      "update_available": false,
      "latest_version": "0.64.0",
      "updated": false,
      "error": null
    }
  ]
}
```

## Limitations

- Auto-update only implemented for dpkg (.deb) and git
- Requires x86_64 architecture for .deb downloads
- GUI requires X11/Wayland display (use --no-gui for headless)
- Rate limited by GitHub API (use token for production)

## License

MIT

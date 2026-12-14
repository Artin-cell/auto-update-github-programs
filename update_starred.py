#!/usr/bin/env python3
"""
Find installed programs from GitHub starred repos and update them.
Combines: find_starred_installed.py + check_update.py
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import hashlib
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


GITHUB_API = "https://api.github.com"
usernamegh = "YOUR_GITHUB_USERNAME"


# ============================================================
# Pygame Progress Bar UI (optional)
# ============================================================

class ProgressWindow:
    def __init__(self, title="Starred Repos Update", width=700, height=250):
        try:
            import pygame
            self.pygame = pygame
        except ImportError:
            self.pygame = None
            return
        self.width = width
        self.height = height
        self.running = False
        self.title = title
        self.current_repo = ""
        self.current_phase = ""
        self.progress = 0.0
        self.status_text = ""
        self.detail_text = ""
        self.overall_progress = 0.0
        self.total_repos = 0
        self.done_repos = 0
        self.font = None
        self.font_small = None
        self.screen = None
        self.clock = None
        self._thread = None

    def start(self):
        if not self.pygame:
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        while self.screen is None and self.running:
            time.sleep(0.01)

    def _run_loop(self):
        self.pygame.init()
        self.screen = self.pygame.display.set_mode((self.width, self.height))
        self.pygame.display.set_caption(self.title)
        self.font = self.pygame.font.Font(None, 26)
        self.font_small = self.pygame.font.Font(None, 18)
        self.clock = self.pygame.time.Clock()
        self.running = True

        while self.running:
            for event in self.pygame.event.get():
                if event.type == self.pygame.QUIT:
                    self.running = False
            self._draw()
            self.clock.tick(30)
        self.pygame.quit()

    def _draw(self):
        self.screen.fill((25, 25, 35))

        # Title
        title_surf = self.font.render(self.title, True, (220, 220, 230))
        self.screen.blit(title_surf, (20, 10))

        # Overall progress
        overall_surf = self.font_small.render(
            f"Общий прогресс: {self.done_repos}/{self.total_repos} репо",
            True, (180, 180, 200)
        )
        self.screen.blit(overall_surf, (20, 40))

        # Current repo
        repo_surf = self.font.render(f"▶ {self.current_repo}", True, (255, 200, 100))
        self.screen.blit(repo_surf, (20, 65))

        # Phase
        phase_surf = self.font_small.render(self.current_phase, True, (180, 180, 200))
        self.screen.blit(phase_surf, (20, 95))

        # Progress bar
        bar_x, bar_y, bar_w, bar_h = 20, 120, self.width - 40, 28
        self.pygame.draw.rect(self.screen, (45, 45, 60), (bar_x, bar_y, bar_w, bar_h), border_radius=5)
        fill_w = int(bar_w * self.progress)
        if fill_w > 0:
            color = (70, 180, 90) if self.progress < 1.0 else (100, 220, 120)
            self.pygame.draw.rect(self.screen, color, (bar_x, bar_y, fill_w, bar_h), border_radius=5)

        pct = int(self.progress * 100)
        pct_surf = self.font.render(f"{pct}%", True, (255, 255, 255))
        pct_rect = pct_surf.get_rect(center=(self.width // 2, bar_y + bar_h // 2))
        self.screen.blit(pct_surf, pct_rect)

        # Status
        if self.status_text:
            status_surf = self.font_small.render(self.status_text, True, (200, 200, 210))
            self.screen.blit(status_surf, (20, 160))

        # Detail
        if self.detail_text:
            detail_surf = self.font_small.render(self.detail_text, True, (150, 150, 170))
            self.screen.blit(detail_surf, (20, 185))

        self.pygame.display.flip()

    def update_repo(self, repo_name: str, done: int, total: int):
        self.current_repo = repo_name
        self.done_repos = done
        self.total_repos = total

    def update(self, phase: str, progress: float, status: str = "", detail: str = ""):
        self.current_phase = phase
        self.progress = max(0.0, min(1.0, progress))
        self.status_text = status
        self.detail_text = detail

    def finish_repo(self, success: bool, message: str):
        self.progress = 1.0 if success else self.progress
        self.status_text = message
        time.sleep(0.8)

    def finish_all(self, success: bool, message: str):
        self.current_phase = "Завершено" if success else "Ошибки"
        self.status_text = message
        self.detail_text = "Закройте окно для выхода"
        time.sleep(1.5)
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)

    def close(self):
        self.running = False
        if self._thread:
            self._thread.join(timeout=2)


_progress_window = None


def create_progress_window(title="Starred Repos Update"):
    global _progress_window
    _progress_window = ProgressWindow(title)
    _progress_window.start()
    return _progress_window


def update_progress(phase: str, progress: float, status: str = "", detail: str = ""):
    if _progress_window:
        _progress_window.update(phase, progress, status, detail)


def update_repo_progress(repo: str, done: int, total: int):
    if _progress_window:
        _progress_window.update_repo(repo, done, total)


def finish_repo_progress(success: bool, message: str):
    if _progress_window:
        _progress_window.finish_repo(success, message)


def finish_all_progress(success: bool, message: str):
    if _progress_window:
        _progress_window.finish_all(success, message)


# ============================================================
# Core Logic
# ============================================================

def fetch_starred_repos(username: str, token: str | None = None, max_pages: int = 5) -> list[dict]:
    repos = []
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "starred-updater"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for page in range(1, max_pages + 1):
        url = f"{GITHUB_API}/users/{username}/starred?per_page=100&page={page}"
        try:
            with urlopen(Request(url, headers=headers), timeout=10) as resp:
                page_repos = json.load(resp)
                if not page_repos:
                    break
                repos.extend(page_repos)
        except (HTTPError, URLError) as e:
            print(f"Error fetching page {page}: {e}", file=sys.stderr)
            break
    return repos


def get_installed_dpkg() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${Package}\t${Version}\n"],
            capture_output=True, text=True, timeout=10
        )
        pkgs = {}
        for line in result.stdout.strip().split('\n'):
            if line and '\t' in line:
                name, ver = line.split('\t', 1)
                pkgs[name] = ver
        return pkgs
    except Exception:
        return {}


def get_installed_pip() -> dict[str, str]:
    try:
        result = subprocess.run(
            [sys.executable, "-m", "pip", "list", "--format=freeze"],
            capture_output=True, text=True, timeout=15
        )
        pkgs = {}
        for line in result.stdout.strip().split('\n'):
            if '==' in line:
                name, ver = line.split('==', 1)
                pkgs[name.lower()] = ver
        return pkgs
    except Exception:
        return {}


def get_installed_cargo() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["cargo", "install", "--list"],
            capture_output=True, text=True, timeout=15
        )
        pkgs = {}
        for line in result.stdout.split('\n'):
            m = re.match(r'^([a-zA-Z0-9_-]+)\s+v([\d.]+)', line)
            if m:
                pkgs[m.group(1)] = m.group(2)
        return pkgs
    except Exception:
        return {}


def get_installed_flatpak() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["flatpak", "list", "--app", "--columns=application,version"],
            capture_output=True, text=True, timeout=10
        )
        pkgs = {}
        for line in result.stdout.strip().split('\n')[1:]:
            parts = line.split('\t')
            if len(parts) >= 2:
                pkgs[parts[0]] = parts[1]
        return pkgs
    except Exception:
        return {}


def get_installed_snap() -> dict[str, str]:
    try:
        result = subprocess.run(
            ["snap", "list"],
            capture_output=True, text=True, timeout=10
        )
        pkgs = {}
        for line in result.stdout.strip().split('\n')[1:]:
            parts = line.split()
            if len(parts) >= 2:
                pkgs[parts[0]] = parts[1]
        return pkgs
    except Exception:
        return {}


def get_binaries_in_path() -> dict[str, str]:
    bins = {}
    for path_dir in os.environ.get("PATH", "").split(":"):
        if not path_dir or not os.path.isdir(path_dir):
            continue
        try:
            for entry in os.listdir(path_dir):
                full = os.path.join(path_dir, entry)
                if os.path.isfile(full) and os.access(full, os.X_OK):
                    if entry not in bins:
                        bins[entry] = full
        except Exception:
            pass
    return bins


def get_git_repos_in_dirs(dirs: list[Path]) -> list[dict]:
    found = []
    for base in dirs:
        if not base.exists():
            continue
        try:
            for entry in base.iterdir():
                if entry.is_dir() and (entry / ".git").exists():
                    try:
                        result = subprocess.run(
                            ["git", "-C", str(entry), "remote", "get-url", "origin"],
                            capture_output=True, text=True, timeout=5
                        )
                        if result.returncode == 0:
                            url = result.stdout.strip()
                            m = re.search(r'github\.com[:/]([^/]+)/([^/.]+)', url)
                            if m:
                                full_name = f"{m.group(1)}/{m.group(2)}"
                                commit_result = subprocess.run(
                                    ["git", "-C", str(entry), "log", "--oneline", "-1"],
                                    capture_output=True, text=True, timeout=5
                                )
                                commit = commit_result.stdout.strip() if commit_result.returncode == 0 else "unknown"
                                found.append({
                                    "name": entry.name,
                                    "full_name": full_name,
                                    "path": str(entry),
                                    "commit": commit,
                                    "url": url
                                })
                    except Exception:
                        pass
        except Exception:
            pass
    return found


def normalize_name(name: str) -> str:
    return name.lower().replace('-', '').replace('_', '').replace('.', '')


def parse_deb_version(version: str) -> tuple:
    if '-' in version:
        upstream, debian_rev = version.rsplit('-', 1)
    else:
        upstream, debian_rev = version, "0"
    parts = re.split(r'([.\-+~])', upstream)
    parsed = []
    for part in parts:
        if part in '.-+~':
            parsed.append(part)
        elif part.isdigit():
            parsed.append(int(part))
        else:
            parsed.append(part)
    return tuple(parsed), debian_rev


def version_tuple(version: str) -> tuple:
    v = version.lstrip('v')
    return parse_deb_version(v)[0]


def fetch_latest_release(owner: str, repo: str, token: str | None = None,
                         include_pre: bool = False) -> dict | None:
    url = f"{GITHUB_API}/repos/{owner}/{repo}/releases?per_page=10"
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "starred-updater"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urlopen(Request(url, headers=headers), timeout=10) as resp:
            releases = json.load(resp)
    except (HTTPError, URLError):
        return None
    for r in releases:
        if not include_pre and r.get("prerelease"):
            continue
        return r
    return None


def get_asset_url(release: dict, arch: str = "x86_64", repo_full_name: str = "") -> str | None:
    assets = release.get("assets", [])
    # Extract repo name from full_name (e.g., "storytold/photocraft" -> "photocraft")
    repo_name = repo_full_name.split("/")[-1] if repo_full_name else ""
    version = release["tag_name"].lstrip('v')
    patterns = [
        f"{repo_name}-{version}-linux-{arch}.deb",
        f"{repo_name}-linux-{arch}.deb",
        f"{repo_name}-{version}-linux-{arch}.AppImage",
        f"{repo_name}-linux-{arch}.AppImage",
    ]
    for pattern in patterns:
        for asset in assets:
            if asset["name"] == pattern:
                return asset["browser_download_url"]
    return None


def fetch_checksums(release: dict) -> dict:
    assets = release.get("assets", [])
    for asset in assets:
        if asset["name"] in ("SHA256SUMS.txt", "sha256sums.txt"):
            try:
                with urlopen(asset["browser_download_url"], timeout=10) as resp:
                    content = resp.read().decode()
                sums = {}
                for line in content.splitlines():
                    parts = line.split()
                    if len(parts) >= 2:
                        sums[parts[1]] = parts[0]
                return sums
            except Exception:
                pass
    return {}


def verify_checksum(filepath: str, expected_sha256: str) -> bool:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_sha256.lower()


def download_with_progress(url: str, dest_path: str, phase: str) -> bool:
    try:
        req = Request(url, headers={"User-Agent": "Starred-Updater"})
        with urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length", 0))
            downloaded = 0
            chunk_size = 8192
            start_time = time.time()
            with open(dest_path, "wb") as f:
                while True:
                    chunk = resp.read(chunk_size)
                    if not chunk:
                        break
                    f.write(chunk)
                    downloaded += len(chunk)
                    if total > 0:
                        progress = downloaded / total
                        speed = downloaded / (time.time() - start_time + 0.001)
                        speed_mb = speed / 1024 / 1024
                        update_progress(
                            phase, progress,
                            f"{downloaded / 1024 / 1024:.1f} / {total / 1024 / 1024:.1f} MB",
                            f"Скорость: {speed_mb:.1f} MB/s"
                        )
        return True
    except Exception as e:
        update_progress(phase, 0, f"Ошибка: {e}", "")
        return False


def install_deb_with_progress(deb_path: str, phase: str) -> bool:
    # Try pkexec first (GUI auth), fallback to sudo
    for cmd in [["pkexec", "apt", "install", "-y", deb_path],
                ["sudo", "apt", "install", "-y", deb_path]]:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1
            )
            update_progress(phase, 0.1, "Подготовка...", "Ожидание блокировки apt")
            for line in proc.stdout:
                line = line.strip()
                if "Reading package lists" in line or "Чтение списков пакетов" in line:
                    update_progress(phase, 0.2, "Чтение списков пакетов...", line)
                elif "Building dependency tree" in line or "Построение дерева зависимостей" in line:
                    update_progress(phase, 0.3, "Зависимости...", line)
                elif "Unpacking" in line or "Распаковывается" in line:
                    update_progress(phase, 0.5, "Распаковка...", line)
                elif "Setting up" in line or "Настраивается" in line:
                    update_progress(phase, 0.8, "Настройка...", line)
            proc.wait(timeout=180)
            if proc.returncode == 0:
                return True
        except Exception as e:
            update_progress(phase, 0, f"Ошибка: {e}", "")
            continue
    return False


def update_git_repo(repo_path: str, phase: str) -> bool:
    """Pull latest changes for git repo."""
    try:
        update_progress(phase, 0.2, "Fetching...", "git fetch origin")
        subprocess.run(["git", "-C", repo_path, "fetch", "origin"], check=True, timeout=30)
        update_progress(phase, 0.5, "Merging...", "git merge")
        result = subprocess.run(["git", "-C", repo_path, "merge", "--ff-only", "@{u}"],
                                capture_output=True, text=True, timeout=60)
        if result.returncode == 0:
            update_progress(phase, 1.0, "Updated", result.stdout.strip() or "Fast-forward")
            return True
        else:
            update_progress(phase, 0, "Merge failed", result.stderr.strip() or "Not fast-forward")
            return False
    except subprocess.TimeoutExpired:
        update_progress(phase, 0, "Timeout", "Git operation timed out")
        return False
    except Exception as e:
        update_progress(phase, 0, f"Error: {e}", "")
        return False


def compare_versions(installed: str, latest_tag: str) -> bool:
    """Return True if latest > installed."""
    try:
        inst_up, inst_deb = parse_deb_version(installed)
        lat_up, lat_deb = parse_deb_version(latest_tag)
        if lat_up > inst_up:
            return True
        if lat_up == inst_up:
            try:
                return int(lat_deb) > int(inst_deb)
            except ValueError:
                return lat_deb > inst_deb
        return False
    except Exception:
        return latest_tag != installed


def check_and_update_repo(starred_repo: dict, installed_info: dict,
                          auto_update: bool, dry_run: bool, gui: bool,
                          token: str | None, include_pre: bool) -> dict:
    """Check one repo for updates and optionally update."""
    owner, repo = starred_repo["full_name"].split("/", 1)
    method = installed_info["install_method"]
    installed_ver = installed_info["installed_version"]
    package_name = installed_info.get("package_name", repo)

    result = {
        "repo": starred_repo["full_name"],
        "method": method,
        "installed_version": installed_ver,
        "checked": False,
        "update_available": False,
        "latest_version": None,
        "updated": False,
        "error": None
    }

    if gui:
        update_progress("Проверка релизов", 0.2, f"Проверка {owner}/{repo}...", method)

    # Fetch latest release
    release = fetch_latest_release(owner, repo, token, include_pre)
    if not release:
        result["error"] = "Could not fetch releases"
        if gui:
            finish_repo_progress(False, "Не удалось получить релизы")
        return result

    latest_tag = release.get("tag_name", "").lstrip('v')
    result["latest_version"] = latest_tag
    result["checked"] = True

    has_update = compare_versions(installed_ver, latest_tag)
    result["update_available"] = has_update

    if not has_update:
        if gui:
            finish_repo_progress(True, f"Актуально: {installed_ver}")
        return result

    if gui:
        finish_repo_progress(True, f"Доступно: {latest_tag} (установлено: {installed_ver})")

    if not auto_update:
        return result

    # Perform update based on method
    if gui:
        update_progress("Обновление", 0, f"Обновление {repo}...", method)

    updated = False
    if method == "dpkg":
        # Download and install .deb
        arch = platform.machine()
        if arch not in ("x86_64", "amd64"):
            result["error"] = f"Unsupported arch: {arch}"
        else:
            url = get_asset_url(release, arch, repo_full_name=starred_repo["full_name"])
            if not url:
                result["error"] = "No .deb asset found"
            else:
                checksums = fetch_checksums(release)
                filename = url.split("/")[-1]
                expected_sum = checksums.get(filename)
                with tempfile.NamedTemporaryFile(suffix=".deb", delete=False) as tmp:
                    deb_path = tmp.name
                try:
                    if gui:
                        update_progress("Загрузка", 0, "Скачивание...", filename)
                    if download_with_progress(url, deb_path, "Загрузка"):
                        if expected_sum:
                            update_progress("Проверка", 0.5, "Верификация...", filename)
                            if verify_checksum(deb_path, expected_sum):
                                if not dry_run:
                                    updated = install_deb_with_progress(deb_path, "Установка")
                                else:
                                    updated = True
                            else:
                                result["error"] = "Checksum mismatch"
                        else:
                            if not dry_run:
                                updated = install_deb_with_progress(deb_path, "Установка")
                            else:
                                updated = True
                finally:
                    try:
                        os.unlink(deb_path)
                    except OSError:
                        pass

    elif method == "git":
        path = installed_info.get("path")
        if path:
            if gui:
                update_progress("Git Pull", 0, "Обновление репозитория...", path)
            updated = update_git_repo(path, "Git Pull")
        else:
            result["error"] = "No path for git repo"

    elif method in ("pip", "cargo", "flatpak", "snap"):
        result["error"] = f"Auto-update for {method} not implemented yet"

    else:
        result["error"] = f"Unknown install method: {method}"

    result["updated"] = updated
    if gui:
        finish_repo_progress(updated, "Обновлено" if updated else f"Ошибка: {result['error']}")

    return result


def main():
    parser = argparse.ArgumentParser(description="Update installed programs from GitHub starred repos")
    parser.add_argument("--user", default=usernamegh, help="GitHub username for starred repos")
    parser.add_argument("--token", default=os.getenv("GITHUB_TOKEN"), help="GitHub token")
    parser.add_argument("--max-pages", type=int, default=5, help="Max pages of stars")
    parser.add_argument("--search-dirs", nargs="+", default=[
        "~/projects", "~/src", "~/git", "~/code", "~/dev", "~/repos", "~/"
    ], help="Directories to search for git clones")
    parser.add_argument("--auto-update", action="store_true", help="Auto-update if newer version")
    parser.add_argument("--dry-run", action="store_true", help="With --auto-update: check only")
    parser.add_argument("--include-pre", action="store_true", help="Include pre-releases")
    parser.add_argument("--no-gui", action="store_true", help="Disable pygame GUI")
    parser.add_argument("--json", action="store_true", help="Output JSON")
    parser.add_argument("--only", nargs="+", help="Only update specific repos (full names)")
    parser.add_argument("--exclude", nargs="+", help="Exclude specific repos")
    args = parser.parse_args()

    # Fetch starred repos
    print(f"Fetching starred repos for {args.user}...", file=sys.stderr)
    starred = fetch_starred_repos(args.user, args.token, args.max_pages)
    if not starred:
        print("No starred repos found", file=sys.stderr)
        sys.exit(1)

    starred_by_full = {r["full_name"]: r for r in starred}
    starred_names = {r["name"]: r["full_name"] for r in starred}

    # Filter by --only/--exclude
    if args.only:
        starred_by_full = {k: v for k, v in starred_by_full.items() if k in args.only}
    if args.exclude:
        starred_by_full = {k: v for k, v in starred_by_full.items() if k not in args.exclude}

    # Collect installed packages
    print("Scanning installed packages...", file=sys.stderr)
    dpkg_pkgs = get_installed_dpkg()
    pip_pkgs = get_installed_pip()
    cargo_pkgs = get_installed_cargo()
    flatpak_pkgs = get_installed_flatpak()
    snap_pkgs = get_installed_snap()
    path_bins = get_binaries_in_path()
    search_dirs = [Path(d).expanduser() for d in args.search_dirs]
    git_repos = get_git_repos_in_dirs(search_dirs)

    # Match installed to starred
    installed_map = {}  # full_name -> list of install info

    # dpkg
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for pkg_name, version in dpkg_pkgs.items():
            if normalize_name(pkg_name) == norm or normalize_name(pkg_name).startswith(norm):
                installed_map.setdefault(full_name, []).append({
                    "install_method": "dpkg",
                    "package_name": pkg_name,
                    "installed_version": version,
                    "source": "apt/dpkg"
                })

    # pip
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for pkg_name, version in pip_pkgs.items():
            if normalize_name(pkg_name) == norm or normalize_name(pkg_name).startswith(norm):
                installed_map.setdefault(full_name, []).append({
                    "install_method": "pip",
                    "package_name": pkg_name,
                    "installed_version": version,
                    "source": "pip"
                })

    # cargo
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for pkg_name, version in cargo_pkgs.items():
            if normalize_name(pkg_name) == norm or normalize_name(pkg_name).startswith(norm):
                installed_map.setdefault(full_name, []).append({
                    "install_method": "cargo",
                    "package_name": pkg_name,
                    "installed_version": version,
                    "source": "cargo"
                })

    # flatpak
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for pkg_name, version in flatpak_pkgs.items():
            if normalize_name(pkg_name) == norm or norm in normalize_name(pkg_name):
                installed_map.setdefault(full_name, []).append({
                    "install_method": "flatpak",
                    "package_name": pkg_name,
                    "installed_version": version,
                    "source": "flatpak"
                })

    # snap
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for pkg_name, version in snap_pkgs.items():
            if normalize_name(pkg_name) == norm or norm in normalize_name(pkg_name):
                installed_map.setdefault(full_name, []).append({
                    "install_method": "snap",
                    "package_name": pkg_name,
                    "installed_version": version,
                    "source": "snap"
                })

    # PATH binaries
    for name, full_name in starred_names.items():
        norm = normalize_name(name)
        for bin_name, bin_path in path_bins.items():
            if normalize_name(bin_name) == norm or norm in normalize_name(bin_name):
                version = "unknown"
                try:
                    result = subprocess.run([bin_path, "--version"], capture_output=True, text=True, timeout=3)
                    if result.stdout:
                        version = result.stdout.strip().split('\n')[0]
                except Exception:
                    pass
                installed_map.setdefault(full_name, []).append({
                    "install_method": "binary",
                    "package_name": bin_name,
                    "installed_version": version,
                    "source": "PATH binary",
                    "path": bin_path
                })

    # Git clones
    for repo in git_repos:
        if repo["full_name"] in starred_by_full:
            installed_map.setdefault(repo["full_name"], []).append({
                "install_method": "git",
                "package_name": repo["name"],
                "installed_version": repo["commit"],
                "source": "git clone",
                "path": repo["path"],
                "url": repo["url"]
            })

    # For each starred repo, pick primary install method (prefer dpkg > git > binary > others)
    method_priority = {"dpkg": 0, "git": 1, "binary": 2, "flatpak": 3, "snap": 4, "pip": 5, "cargo": 6}
    primary_installed = {}
    for full_name, installs in installed_map.items():
        installs.sort(key=lambda x: method_priority.get(x["install_method"], 99))
        primary_installed[full_name] = installs[0]

    if not primary_installed:
        print("No starred repos found installed on this system.")
        if args.json:
            print(json.dumps({"user": args.user, "total_starred": len(starred), "installed": 0, "results": []}))
        sys.exit(0)

    print(f"Found {len(primary_installed)} starred repos installed.", file=sys.stderr)

    # Initialize GUI
    if not args.no_gui:
        create_progress_window("Starred Repos Update")

    # Check and update each
    results = []
    total = len(primary_installed)
    for i, (full_name, install_info) in enumerate(primary_installed.items(), 1):
        if not args.no_gui:
            update_repo_progress(full_name, i - 1, total)

        repo_data = starred_by_full[full_name]
        result = check_and_update_repo(
            repo_data, install_info,
            auto_update=args.auto_update,
            dry_run=args.dry_run,
            gui=not args.no_gui,
            token=args.token,
            include_pre=args.include_pre
        )
        results.append(result)

    if not args.no_gui:
        updated_count = sum(1 for r in results if r.get("updated"))
        finish_all_progress(True, f"Готово. Обновлено: {updated_count}/{total}")

    # Output
    if args.json:
        print(json.dumps({
            "user": args.user,
            "total_starred": len(starred),
            "installed_count": len(primary_installed),
            "results": results
        }, ensure_ascii=False, indent=2))
    else:
        print(f"\n=== Summary ===")
        for r in results:
            status = ""
            if r.get("updated"):
                status = " ✅ UPDATED"
            elif r.get("update_available"):
                status = " 🔴 UPDATE AVAILABLE"
            elif r.get("checked"):
                status = " 🟢 UP TO DATE"
            else:
                status = f" ❌ ERROR: {r.get('error', 'unknown')}"

            print(f"  {r['repo']} ({r['method']}){status}")
            if r.get("latest_version") and r["latest_version"] != r["installed_version"]:
                print(f"    Installed: {r['installed_version']} → Latest: {r['latest_version']}")
            elif r.get("error"):
                print(f"    Error: {r['error']}")

        updated = sum(1 for r in results if r.get("updated"))
        available = sum(1 for r in results if r.get("update_available") and not r.get("updated"))
        print(f"\nTotal: {total} | Updated: {updated} | Updates available: {available}")

    # Exit code
    if any(r.get("error") for r in results):
        sys.exit(2)
    elif any(r.get("update_available") for r in results):
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == "__main__":
    main()

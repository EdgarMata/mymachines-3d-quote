#!/usr/bin/env python3
"""Read-only local resource survey and storage budget check for a planned operation."""

import argparse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys


GB = 1_000_000_000
OPERATIONS = ("low", "development", "heavy")
LOCAL_FILESYSTEMS = {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "f2fs"}
MEMORY_FILESYSTEMS = {"tmpfs", "ramfs"}
MOUNT_ESCAPE = re.compile(r"\\([0-7]{3})")


@dataclass(frozen=True)
class Mount:
    device: str
    target: Path
    filesystem: str
    source: str


def detect_profile(release, env):
    if "microsoft" in release.lower() or env.get("WSL_DISTRO_NAME") or env.get("WSL_INTEROP"):
        return "wsl"
    if env.get("CI", "").lower() == "true" or env.get("GITHUB_ACTIONS", "").lower() == "true":
        return "ci"
    return "remote" if env.get("SSH_CONNECTION") else "native"


def system_level(free, floors):
    return sum(free >= floor for floor in floors)


def windows_drive(value):
    if not isinstance(value, str):
        return None
    match = re.match(r"^(?:\\\\\?\\)?([a-zA-Z]):(?:\\|/|$)", value)
    return match.group(1).upper() if match else None


def parse_mounts(lines):
    def unescape(value):
        return MOUNT_ESCAPE.sub(lambda match: chr(int(match.group(1), 8)), value)

    mounts = []
    for line in lines:
        before, after = line.split(" - ", 1)
        fields = before.split()
        filesystem, source, _ = after.split(maxsplit=2)
        mounts.append(Mount(fields[2], Path(unescape(fields[4])), filesystem, unescape(source)))
    return mounts


def mount_for(path, mounts):
    # A bind mount can share a device but still have its own mount options.
    candidates = [m for m in mounts if path.is_relative_to(m.target)]
    return max(reversed(candidates), key=lambda m: len(m.target.parts))


def query_windows(distribution):
    # Use a literal, escaped PowerShell value. Only read fixed-volume capacity
    # and the registration for the current distribution.
    name = "'" + distribution.replace("'", "''") + "'"
    command = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$drives = @{}
[System.IO.DriveInfo]::GetDrives() | Where-Object { $_.IsReady -and $_.DriveType -eq 'Fixed' } |
  ForEach-Object { $drives[$_.Name.Substring(0,1)] = [Math]::Min($_.AvailableFreeSpace,$_.TotalFreeSpace) }
$system = $env:SystemDrive
$temp = $env:TEMP
$distroPath = ''
if ($distribution) {
    $keys = Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
    $distro = $keys | Get-ItemProperty | Where-Object DistributionName -EQ $distribution | Select-Object -First 1
    if ($distro) { $distroPath = [string]$distro.BasePath }
}
@{ system = $system; temp = $temp; distro = $distroPath; free = $drives } | ConvertTo-Json -Compress
"""
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f"$distribution = {name}\n{command}"],
        capture_output=True, encoding="utf-8-sig", check=True, timeout=10,
    )
    return json.loads(result.stdout)


def read_memory():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise ValueError("Linux available memory could not be measured.")


def budget_gb(value):
    try:
        amount = Decimal(value)
        if not amount.is_finite() or not 0 <= amount <= 1_000_000:
            raise ValueError
        return int((amount * GB).to_integral_value(rounding=ROUND_CEILING))
    except (InvalidOperation, ValueError):
        raise argparse.ArgumentTypeError("Use a non-negative decimal GB value.") from None


def drive_letter(value):
    letter = value.removesuffix(":").upper()
    if not re.fullmatch(r"[A-Z]", letter):
        raise argparse.ArgumentTypeError("Use a Windows fixed drive letter, for example D.")
    return letter


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["auto", "wsl", "native", "ci", "remote"], default="auto")
    parser.add_argument("--operation", choices=("inventory", *OPERATIONS), default="inventory")
    parser.add_argument("--peak-gb", type=budget_gb, help="Conservative peak simultaneous bytes, in decimal GB.")
    parser.add_argument("--path", type=Path, action="append", default=[], help="Additional existing write directory.")
    parser.add_argument("--bulk", type=Path, help="Configured existing bulk directory. No fallback is used.")
    parser.add_argument("--windows-drive", type=drive_letter, action="append", default=[],
                        help="Also check a separately verified fixed drive backing an external tool store.")
    parser.add_argument("--system-floors-gb", type=budget_gb, nargs=3, default=(5 * GB, 10 * GB, 20 * GB),
                        metavar=("LOW", "DEVELOPMENT", "HEAVY"))
    parser.add_argument("--bulk-reserve-gb", type=budget_gb, default=20 * GB)
    parser.add_argument("--filesystem-reserve-gb", type=budget_gb, default=0)
    args = parser.parse_args(argv)
    if args.operation != "inventory" and not args.peak_gb:
        parser.error("A write operation requires a positive --peak-gb estimate.")
    if any(value < floor for value, floor in zip(args.system_floors_gb, (5 * GB, 10 * GB, 20 * GB))):
        parser.error("The WSL system floors may be tightened above 5/10/20 GB.")
    if sorted(args.system_floors_gb) != list(args.system_floors_gb):
        parser.error("The WSL system floors must be in ascending order.")
    return args


def filesystem_checks(args, mounts):
    requested = [Path.cwd(), Path(os.environ.get("TMPDIR") or "/tmp"), *args.path]
    if args.bulk is not None:
        requested.append(args.bulk)
    locations = []
    for candidate in requested:
        path = candidate.expanduser().resolve(strict=True)
        if not path.is_dir() or not os.access(path, os.R_OK | os.X_OK):
            raise ValueError(f"Existing accessible directory required: {candidate}")
        if args.operation != "inventory" and not os.access(path, os.W_OK):
            raise ValueError(f"Write access could not be verified: {candidate}")
        mount = mount_for(path, mounts)
        available = shutil.disk_usage(path).free
        print(f"Filesystem {path}: {mount.filesystem}, {available / GB:.3f} GB free")
        locations.append((path, mount, available))
    return locations


def check_wsl(args, mounts, locations):
    info = query_windows(os.environ.get("WSL_DISTRO_NAME", ""))
    if not isinstance(info, dict) or not isinstance(info.get("free"), dict):
        raise ValueError("Windows fixed-volume survey returned invalid data.")
    system = windows_drive(info["system"])
    distro = windows_drive(info["distro"])
    temp = windows_drive(info["temp"])
    if not system or not distro or not temp:
        raise ValueError("Windows system, WSL backing or Windows temporary drive could not be verified.")
    drives = {system, distro, temp, *args.windows_drive}
    root = mount_for(Path("/"), mounts)
    for path, mount, _ in locations:
        drive = windows_drive(mount.source)
        if drive and mount.filesystem in {"9p", "drvfs", "ntfs", "ntfs3"}:
            drives.add(drive)
        elif mount.device != root.device and mount.filesystem not in MEMORY_FILESYSTEMS:
            raise ValueError(f"Physical Windows backing could not be verified for {path}.")

    failures = []
    for drive in sorted(drives):
        free = info["free"].get(drive)
        if type(free) is not int or free < 0:
            raise ValueError(f"Windows fixed drive {drive}: free space could not be verified.")
        if drive == system:
            level = ("critical", *OPERATIONS)[system_level(free, args.system_floors_gb)]
            print(f"Windows {drive}: {free / GB:.3f} GB physical free ({level})")
            if args.operation != "inventory":
                required = OPERATIONS.index(args.operation) + 1
                if system_level(free - args.peak_gb, args.system_floors_gb) < required:
                    failures.append(f"Windows {drive}: projected system space is below the {args.operation} floor.")
        else:
            print(f"Windows {drive}: {free / GB:.3f} GB physical free")
            if args.operation != "inventory" and free - args.peak_gb < args.bulk_reserve_gb:
                failures.append(f"Windows {drive}: projected space is below the bulk reserve.")
    return failures


def main(argv=None):
    args = arguments(argv)
    try:
        if platform.system() != "Linux":
            raise ValueError("Run this utility in the Linux environment that will execute the task.")
        detected = detect_profile(platform.release(), os.environ)
        profile = detected if args.profile == "auto" else args.profile
        if profile != detected and (profile == "wsl" or detected != "native"):
            raise ValueError(f"Requested profile {profile} conflicts with detected {detected}.")
        if args.windows_drive and profile != "wsl":
            raise ValueError("--windows-drive is only supported under WSL.")
        print(f"Profile: {profile}. Available CPUs: {len(os.sched_getaffinity(0))}. "
              f"Available memory: {read_memory() / GB:.3f} GB.")
        mounts = parse_mounts(Path("/proc/self/mountinfo").read_text().splitlines())
        locations = filesystem_checks(args, mounts)
        failures = check_wsl(args, mounts, locations) if profile == "wsl" else []
        if args.operation != "inventory":
            for path, mount, free in locations:
                if profile != "wsl" and mount.filesystem not in LOCAL_FILESYSTEMS | MEMORY_FILESYSTEMS:
                    failures.append(f"Local filesystem backing could not be verified for {path}.")
                if free - args.peak_gb < args.filesystem_reserve_gb:
                    failures.append(f"Projected filesystem space is below the reserve for {path}.")
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        failures = [f"Resource evidence unavailable: {error}"]
    if failures:
        for reason in failures:
            print(f"BLOCKED: {reason}", file=sys.stderr)
        return 2
    print("Resource inventory complete." if args.operation == "inventory"
          else "Declared storage budget passed. Verify workload-specific RAM, I/O and authorization separately.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

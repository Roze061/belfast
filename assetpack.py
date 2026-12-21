import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
import zipfile

from pathlib import Path, PurePosixPath


DEFAULT_FOLDERS = (
    "props,equips,spweapon,squareicon,shipyardicon,"
    "herohrzicon,qicon,iconframe,frame,chatframe,font,"
    "furnitureicon,commandericon,livingareacover,"
    "chargeicon,painting,medal,skillicon,shiprarity,ui"
)

BUNDLE_PREFIX = "assets/AssetBundles/"


class ZipPack:
    def __init__(self, output):
        self.file = zipfile.ZipFile(
            output,
            "w",
            compression=zipfile.ZIP_STORED
        )
        self.seen = set()

    def add(self, md5sum, data):
        if md5sum in self.seen:
            return

        self.seen.add(md5sum)

        info = zipfile.ZipInfo(md5sum)
        info.compress_type = zipfile.ZIP_STORED
        info.create_system = 3
        info.external_attr = 0o644 << 16

        self.file.writestr(info, data)

    def close(self):
        self.file.close()


class DirPack:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def add(self, md5sum, data):
        target = self.directory / md5sum

        if target.is_file():
            if target.stat().st_size == len(data):
                return

        target.write_bytes(data)

    def close(self):
        pass


def open_pack(output, directory):
    if directory:
        return DirPack(directory)

    return ZipPack(output)


def calculate_md5(data):
    return hashlib.md5(data).hexdigest()


def bundle_folder(name):
    if not name.startswith(BUNDLE_PREFIX):
        return None

    rest = name[len(BUNDLE_PREFIX):]

    if "/" not in rest:
        return None

    return rest.split("/", 1)[0]


def parse_folders(value):
    return {
        folder.strip().strip("/")
        for folder in value.split(",")
        if folder.strip().strip("/")
    }


def safe_archive_name(name):
    path = PurePosixPath(name)

    if path.is_absolute():
        return False

    if ".." in path.parts:
        return False

    return True


def add_bundle(pack, name, data, stats):
    if not safe_archive_name(name):
        raise RuntimeError(f"Unsafe archive path: {name}")

    md5sum = calculate_md5(data)

    stats["count"] += 1
    stats["total"] += len(data)

    pack.add(md5sum, data)


def from_obb(obb, wanted, pack, stats):
    print(f"Reading OBB: {obb}")

    with zipfile.ZipFile(obb, "r") as archive:
        for entry in archive.infolist():

            if entry.is_dir():
                continue

            folder = bundle_folder(entry.filename)

            if folder is None or folder not in wanted:
                continue

            if not safe_archive_name(entry.filename):
                print(f"Skipping unsafe path: {entry.filename}")
                continue

            data = archive.read(entry)
            add_bundle(pack, entry.filename, data, stats)


def adb_command(serial, adb_bin, *args):
    command = [
        adb_bin,
        "-s",
        serial,
        *args
    ]

    env = os.environ.copy()
    env["MSYS_NO_PATHCONV"] = "1"

    print("EXEC:", subprocess.list2cmdline(command))

    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            check=False
        )
    except FileNotFoundError:
        raise RuntimeError(
            f"ADB executable not found: {adb_bin}"
        )

    if result.returncode != 0:
        raise RuntimeError(
            f"ADB command failed "
            f"(exit code {result.returncode}):\n"
            f"{result.stdout.strip()}"
        )

    return result.stdout


def adb_shell(serial, adb_bin, command):
    return adb_command(
        serial,
        adb_bin,
        "shell",
        command
    )


def from_device(serial, package, wanted, pack, stats, adb_bin):
    obb_directory = f"/sdcard/Android/obb/{package}"

    listing = adb_shell(
        serial,
        adb_bin,
        f"ls {shlex.quote(obb_directory)}/"
    )

    obb_files = [
        line.strip()
        for line in listing.splitlines()
        if line.strip().startswith("main.")
        and line.strip().endswith(".obb")
    ]

    if not obb_files:
        raise RuntimeError(
            f"No main OBB found in {obb_directory}"
        )

    obb_name = sorted(obb_files)[-1]

    remote_obb = f"{obb_directory}/{obb_name}"

    print(f"Reading device OBB: {remote_obb}")

    remote = (
        "/sdcard/Download/belfast-assetpack-"
        + uuid.uuid4().hex[:12]
    )

    remote_q = shlex.quote(remote)

    try:
        adb_shell(
            serial,
            adb_bin,
            f"mkdir -p {remote_q}"
        )

        patterns = [
            shlex.quote(
                f"{BUNDLE_PREFIX}{folder}/*"
            )
            for folder in sorted(wanted)
        ]

        if not patterns:
            return

        # Extraction is performed on the device.
        unzip_command = (
            f"unzip -o -q "
            f"{shlex.quote(remote_obb)} "
            f"{' '.join(patterns)} "
            f"-d {remote_q}"
        )

        adb_shell(
            serial,
            adb_bin,
            unzip_command
        )

        with tempfile.TemporaryDirectory(
            prefix="belfast-assetpack-"
        ) as local:
            local_path = Path(local)

            print("Pulling bundles from device...")

            adb_command(
                serial,
                adb_bin,
                "pull",
                remote + "/assets",
                str(local_path)
            )

            local_assets = local_path / "assets"

            if not local_assets.is_dir():
                raise RuntimeError(
                    "ADB pull completed but assets "
                    "directory was not found."
                )

            for file in local_assets.rglob("*"):
                if not file.is_file():
                    continue

                relative = file.relative_to(local_assets)

                name = PurePosixPath(
                    "assets",
                    *relative.parts
                ).as_posix()

                data = file.read_bytes()

                add_bundle(pack, name, data, stats)

    finally:
        try:
            adb_shell(
                serial,
                adb_bin,
                f"rm -rf {remote_q}"
            )
        except Exception as exc:
            print(
                f"Warning: remote cleanup failed: {exc}",
                file=sys.stderr
            )


def main():
    parser = argparse.ArgumentParser(
        description="Extract Azur Lane asset bundles."
    )

    source = parser.add_mutually_exclusive_group(
        required=True
    )

    source.add_argument(
        "--obb",
        help="Path to a local game OBB file."
    )

    source.add_argument(
        "--adb",
        help="ADB serial of the device running the game."
    )

    parser.add_argument(
        "--package",
        default="com.YoStarEN.AzurLane",
        help="Game package name."
    )

    parser.add_argument(
        "--folders",
        default=DEFAULT_FOLDERS,
        help="Comma-separated bundle folders."
    )

    parser.add_argument(
        "-o",
        default="assetpack.zip",
        help="Output ZIP file."
    )

    parser.add_argument(
        "--dir",
        help="Output directory instead of ZIP."
    )

    parser.add_argument(
        "--adb-bin",
        default="adb",
        help="ADB executable path."
    )

    args = parser.parse_args()

    wanted = parse_folders(args.folders)

    if args.obb and not Path(args.obb).is_file():
        parser.error(
            f"OBB file does not exist: {args.obb}"
        )

    if args.adb and not args.package.strip():
        parser.error(
            "Package name cannot be empty."
        )

    if not wanted:
        parser.error(
            "No bundle folders specified."
        )

    if args.adb and not args.adb.strip():
        parser.error(
            "ADB serial cannot be empty."
        )

    if args.adb and shutil.which(args.adb_bin) is None:
        parser.error(
            f"ADB executable not found: {args.adb_bin}"
        )

    if args.obb and Path(target).resolve() == Path(args.obb).resolve():
        parser.error("Output cannot overwrite the input OBB.")

    pack = None

    stats = {
        "count": 0,
        "total": 0
    }

    target = args.dir if args.dir else args.o

    try:
        pack = open_pack(args.o, args.dir)

        if args.obb:
            print(f"Source: {args.obb}")

            from_obb(
                args.obb,
                wanted,
                pack,
                stats
            )

        else:
            print(f"Device: {args.adb}")

            from_device(
                args.adb,
                args.package,
                wanted,
                pack,
                stats,
                args.adb_bin
            )

        pack.close()

    except Exception as exc:
        if pack is not None:
            try:
                pack.close()
            except Exception:
                pass

        print(
            f"assetpack: {exc}",
            file=sys.stderr
        )

        return 1

    size_mb = stats["total"] / (1024 * 1024)

    print()
    print("=" * 40)
    print("Extraction completed.")
    print(f"Bundles: {stats['count']}")
    print(f"Total:   {size_mb:.2f} MB")
    print(f"Output:  {target}")
    print("=" * 40)

    return 0


if __name__ == "__main__":
    sys.exit(main())

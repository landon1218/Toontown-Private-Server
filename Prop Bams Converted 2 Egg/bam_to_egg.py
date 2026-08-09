import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path


# Add your Panda3D install paths here if needed.
DEFAULT_BAM2EGG_PATHS = [
    r"B:\Panda3D-1.11.0-x64\bin\bam2egg.exe",
    r"C:\Panda3D-1.11.0-x64\bin\bam2egg.exe",
    r"B:\Panda3D-1.10.0-x64\bin\bam2egg.exe",
    r"C:\Panda3D-1.10.0-x64\bin\bam2egg.exe",
    r"B:\Panda3D-1.9.0-x64\bin\bam2egg.exe",
    r"C:\Panda3D-1.9.0-x64\bin\bam2egg.exe",
]


def pause_if_needed(force=False):
    if force or len(sys.argv) == 1:
        print()
        input("Press Enter to close...")


def find_bam2egg(manual_path=None):
    if manual_path:
        p = Path(manual_path)
        if p.exists():
            return str(p)
        raise FileNotFoundError(f"bam2egg.exe was not found at: {manual_path}")

    from_path = shutil.which("bam2egg") or shutil.which("bam2egg.exe")
    if from_path:
        return from_path

    for candidate in DEFAULT_BAM2EGG_PATHS:
        if Path(candidate).exists():
            return candidate

    raise FileNotFoundError(
        "Could not find bam2egg.exe.\n\n"
        "Fix options:\n"
        "1. Install Panda3D SDK with command-line tools.\n"
        "2. Add Panda3D's bin folder to your PATH.\n"
        "3. Or run this tool with:\n"
        "   python bam_to_egg.py --bam2egg B:\\Panda3D-1.11.0-x64\\bin\\bam2egg.exe\n"
    )


def collect_bam_files(inputs, recursive=False):
    bam_files = []

    for item in inputs:
        path = Path(item)

        if path.is_file() and path.suffix.lower() == ".bam":
            bam_files.append(path)
        elif path.is_dir():
            pattern = "**/*.bam" if recursive else "*.bam"
            bam_files.extend(path.glob(pattern))
        else:
            print(f"[SKIP] Not a BAM file or folder: {path}")

    return sorted(set(p.resolve() for p in bam_files))


def run_command(cmd):
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
    )


def convert_one(bam2egg, bam_path, egg_path, overwrite=True):
    egg_path.parent.mkdir(parents=True, exist_ok=True)

    if egg_path.exists() and not overwrite:
        print(f"[SKIP] Already exists: {egg_path.name}")
        return True, "Already exists."

    # Panda3D versions can differ. Try both common argument orders.
    commands_to_try = [
        [bam2egg, "-o", str(egg_path), str(bam_path)],
        [bam2egg, str(bam_path), str(egg_path)],
    ]

    last_output = ""

    for cmd in commands_to_try:
        print(f"[RUN] {' '.join(cmd)}")
        result = run_command(cmd)

        output = ""
        if result.stdout:
            output += result.stdout
        if result.stderr:
            output += result.stderr

        last_output = output.strip()

        if result.returncode == 0 and egg_path.exists():
            print(f"[OK] {bam_path.name} -> {egg_path.name}")
            return True, last_output

    print(f"[FAIL] {bam_path.name}")
    if last_output:
        print(last_output)
    return False, last_output


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Convert Panda3D .bam files to .egg files using bam2egg.exe."
    )

    parser.add_argument(
        "inputs",
        nargs="*",
        help=(
            "One or more .bam files or folders containing .bam files. "
            "If omitted, this tool converts .bam files in the same folder as this script."
        ),
    )

    parser.add_argument(
        "-o",
        "--out",
        default=None,
        help="Output folder. If omitted, .egg files are written beside each .bam file.",
    )

    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Search folders recursively.",
    )

    parser.add_argument(
        "--bam2egg",
        default=None,
        help="Manual path to bam2egg.exe.",
    )

    parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Skip .egg files that already exist.",
    )

    return parser.parse_args(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = parse_args(argv)

    script_folder = Path(__file__).resolve().parent

    # Double-click friendly behavior:
    # If no input is given, scan the folder this script is sitting in.
    inputs = args.inputs if args.inputs else [str(script_folder)]

    log_path = script_folder / "bam_to_egg_log.txt"
    log_lines = []

    print("============================================================")
    print("Panda3D BAM to EGG Converter")
    print("============================================================")
    print(f"Script folder: {script_folder}")
    print(f"Inputs: {inputs}")
    print()

    try:
        bam2egg = find_bam2egg(args.bam2egg)
        print(f"Using bam2egg: {bam2egg}")
        print()
    except Exception as e:
        print("ERROR:")
        print(e)
        pause_if_needed(force=True)
        return 1

    bam_files = collect_bam_files(inputs, args.recursive)

    if not bam_files:
        print("No .bam files found.")
        print()
        print("Put this script in your hammer folder, or run:")
        print(r'  python bam_to_egg.py B:\open-toontown-develop\anim_work\hammer')
        pause_if_needed(force=True)
        return 1

    print(f"Found {len(bam_files)} BAM file(s).")
    print()

    out_dir = Path(args.out).resolve() if args.out else None

    success_count = 0

    for bam_path in bam_files:
        if out_dir:
            egg_path = out_dir / f"{bam_path.stem}.egg"
        else:
            egg_path = bam_path.with_suffix(".egg")

        ok, output = convert_one(
            bam2egg=bam2egg,
            bam_path=bam_path,
            egg_path=egg_path,
            overwrite=not args.no_overwrite,
        )

        log_lines.append("=" * 80)
        log_lines.append(f"BAM: {bam_path}")
        log_lines.append(f"EGG: {egg_path}")
        log_lines.append(f"OK: {ok}")
        if output:
            log_lines.append(output)

        if ok:
            success_count += 1

        print()

    try:
        log_path.write_text("\n".join(log_lines), encoding="utf-8")
        print(f"Log written to: {log_path}")
    except Exception as e:
        print(f"Could not write log file: {e}")

    print()
    print("============================================================")
    print(f"Converted {success_count} of {len(bam_files)} BAM file(s).")
    print("============================================================")

    pause_if_needed()
    return 0 if success_count == len(bam_files) else 2


if __name__ == "__main__":
    raise SystemExit(main())

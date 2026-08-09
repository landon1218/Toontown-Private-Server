import argparse
import shutil
import subprocess
import sys
from pathlib import Path


# Add your Panda3D install paths here if needed.
DEFAULT_EGG2BAM_PATHS = [
    r"B:\Panda3D-1.11.0-x64\bin\egg2bam.exe",
    r"C:\Panda3D-1.10.0-x64\bin\egg2bam.exe",
    r"B:\Panda3D-1.10.0-x64\bin\egg2bam.exe",
    r"C:\Panda3D-1.9.0-x64\bin\egg2bam.exe",
    r"B:\Panda3D-1.9.0-x64\bin\egg2bam.exe",
]


def pause_if_needed(force=False):
    if force or len(sys.argv) == 1:
        print()
        input("Press Enter to close...")


def find_egg2bam(manual_path=None):
    if manual_path:
        p = Path(manual_path)
        if p.exists():
            return str(p)
        raise FileNotFoundError(f"egg2bam.exe was not found at: {manual_path}")

    from_path = shutil.which("egg2bam") or shutil.which("egg2bam.exe")
    if from_path:
        return from_path

    for candidate in DEFAULT_EGG2BAM_PATHS:
        if Path(candidate).exists():
            return candidate

    raise FileNotFoundError(
        "Could not find egg2bam.exe.\n\n"
        "Fix options:\n"
        "1. Install Panda3D SDK with command-line tools.\n"
        "2. Add Panda3D's bin folder to your PATH.\n"
        "3. Or run this tool with:\n"
        "   python egg_to_bam.py --egg2bam B:\\Panda3D-1.11.0-x64\\bin\\egg2bam.exe\n"
    )


def collect_egg_files(inputs, recursive=False):
    egg_files = []

    for item in inputs:
        path = Path(item)

        if path.is_file() and path.suffix.lower() == ".egg":
            egg_files.append(path)
        elif path.is_dir():
            pattern = "**/*.egg" if recursive else "*.egg"
            egg_files.extend(path.glob(pattern))
        else:
            print(f"[SKIP] Not an EGG file or folder: {path}")

    return sorted(set(p.resolve() for p in egg_files))


def run_command(cmd):
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=False,
    )


def convert_one(egg2bam, egg_path, bam_path, overwrite=True):
    bam_path.parent.mkdir(parents=True, exist_ok=True)

    if bam_path.exists() and not overwrite:
        print(f"[SKIP] Already exists: {bam_path.name}")
        return True, "Already exists."

    # Panda3D versions can differ. Try both common argument orders.
    commands_to_try = [
        [egg2bam, "-o", str(bam_path), str(egg_path)],
        [egg2bam, str(egg_path), str(bam_path)],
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

        if result.returncode == 0 and bam_path.exists():
            print(f"[OK] {egg_path.name} -> {bam_path.name}")
            return True, last_output

    print(f"[FAIL] {egg_path.name}")
    if last_output:
        print(last_output)
    return False, last_output


def parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Convert Panda3D .egg files to .bam files using egg2bam.exe."
    )

    parser.add_argument(
        "inputs",
        nargs="*",
        help=(
            "One or more .egg files or folders containing .egg files. "
            "If omitted, this tool converts .egg files in the same folder as this script."
        ),
    )

    parser.add_argument(
        "-o",
        "--out",
        default=None,
        help="Output folder. If omitted, .bam files are written beside each .egg file.",
    )

    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Search folders recursively.",
    )

    parser.add_argument(
        "--egg2bam",
        default=None,
        help="Manual path to egg2bam.exe.",
    )

    parser.add_argument(
        "--no-overwrite",
        action="store_true",
        help="Skip .bam files that already exist.",
    )

    return parser.parse_args(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    args = parse_args(argv)

    script_folder = Path(__file__).resolve().parent

    # Double-click friendly behavior:
    # If no input is given, scan the folder this script is sitting in.
    inputs = args.inputs if args.inputs else [str(script_folder)]

    log_path = script_folder / "egg_to_bam_log.txt"
    log_lines = []

    print("============================================================")
    print("Panda3D EGG to BAM Converter")
    print("============================================================")
    print(f"Script folder: {script_folder}")
    print(f"Inputs: {inputs}")
    print()

    try:
        egg2bam = find_egg2bam(args.egg2bam)
        print(f"Using egg2bam: {egg2bam}")
        print()
    except Exception as e:
        print("ERROR:")
        print(e)
        pause_if_needed(force=True)
        return 1

    egg_files = collect_egg_files(inputs, args.recursive)

    if not egg_files:
        print("No .egg files found.")
        print()
        print("Put this script in your animation folder, or run:")
        print(r'  python egg_to_bam.py B:\open-toontown-develop\anim_work\hammer')
        pause_if_needed(force=True)
        return 1

    print(f"Found {len(egg_files)} EGG file(s).")
    print()

    out_dir = Path(args.out).resolve() if args.out else None

    success_count = 0

    for egg_path in egg_files:
        if out_dir:
            bam_path = out_dir / f"{egg_path.stem}.bam"
        else:
            bam_path = egg_path.with_suffix(".bam")

        ok, output = convert_one(
            egg2bam=egg2bam,
            egg_path=egg_path,
            bam_path=bam_path,
            overwrite=not args.no_overwrite,
        )

        log_lines.append("=" * 80)
        log_lines.append(f"EGG: {egg_path}")
        log_lines.append(f"BAM: {bam_path}")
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
    print(f"Converted {success_count} of {len(egg_files)} EGG file(s).")
    print("============================================================")

    pause_if_needed()
    return 0 if success_count == len(egg_files) else 2


if __name__ == "__main__":
    raise SystemExit(main())

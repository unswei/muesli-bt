"""Check both commands from the editable first-run example in a fresh directory."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def check_command(cli, example, expected):
    result = subprocess.run(
        [str(cli), example.name], cwd=example.parent, capture_output=True, text=True, timeout=15
    )
    lines = result.stdout.splitlines()
    commands = [line for line in lines if line.startswith("(command ")]
    if result.returncode or "success" not in lines or commands != [f"(command {expected})"]:
        raise RuntimeError(f"Expected success and command {expected}.\n{result.stdout}\n{result.stderr}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path)
    parser.add_argument("--example", type=Path)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    if args.archive and (args.cli or args.example):
        parser.error("Choose either --archive or --cli with --example")
    if not args.archive and not (args.cli and args.example):
        parser.error("An archive or both --cli and --example are required")

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        example = root / "drive-or-hold.lisp"
        if args.archive:
            subprocess.run(["tar", "-xzf", str(args.archive.resolve())], cwd=root, check=True)
            cli = root / "bin" / "muslisp"
        else:
            shutil.copyfile(args.example, example)
            cli = args.cli.resolve()

        check_command(cli, example, 1)
        source = example.read_text(encoding="utf-8")
        observation = "'((obstacle-clear #t))"
        if source.count(observation) != 1:
            raise ValueError("The exercise must have one editable obstacle-clear observation")
        example.write_text(source.replace(observation, "'()"), encoding="utf-8")
        check_command(cli, example, 0)
    print("Drive or hold passed: command 1 with clearance, command 0 after the edit.")


if __name__ == "__main__":
    main()

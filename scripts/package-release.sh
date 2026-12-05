#!/usr/bin/env bash
# Package a CMake install prefix and verify the exercise from an extracted copy.
set -euo pipefail
if [[ $# != 2 ]]; then
  echo "Usage: $0 INSTALL_PREFIX OUTPUT.tar.gz" >&2
  exit 2
fi

stage=$(cd "$1" && pwd)
archive=$2
script_dir=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$(dirname "$archive")"
output_dir=$(cd "$(dirname "$archive")" && pwd)
name=$(basename "$archive")
temporary_dir=$(mktemp -d "$output_dir/.muesli-package.XXXXXX")
trap 'rm -rf "$temporary_dir"' EXIT
# Keep the installed SDK layout and expose the exercise at the archive root.
tar -czf "$temporary_dir/$name" -C "$stage" . -C "$stage/share/muesli_bt/examples" drive-or-hold.lisp
python3 "$script_dir/../tests/check_drive_or_hold.py" --archive "$temporary_dir/$name"
(cd "$temporary_dir" && cmake -E sha256sum "$name" > "$name.sha256")
mv "$temporary_dir/$name" "$temporary_dir/$name.sha256" "$output_dir/"

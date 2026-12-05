from __future__ import annotations

import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RENDER_SCRIPT = ROOT / "scripts" / "render-doc-diagrams.py"


def on_pre_build(config, **kwargs):
    subprocess.run(["python3", str(RENDER_SCRIPT)], check=True)


def on_page_markdown(markdown, page, config, **kwargs):
    marker = "<!-- starter-downloads -->"
    if page.file.src_uri != "getting-started-10min.md" or marker not in markdown:
        return markdown

    downloads = Path(config.docs_dir) / "downloads"
    sections = []
    for platform, label, verify in (
        ("macos-arm64", "macOS 15 or newer · Apple Silicon", "shasum -a 256 -c"),
        ("ubuntu-x86_64", "Ubuntu 24.04 · x86-64", "sha256sum -c"),
    ):
        archive = f"muesli-bt-{platform}.tar.gz"
        checksum = f"{archive}.sha256"
        if (downloads / archive).is_file() and (downloads / checksum).is_file():
            sections.append(f"""??? info "{label}"

    [Download the starter](downloads/{archive}){{: download="{archive}" .fg-download }} · [Download its checksum](downloads/{checksum}){{: download="{checksum}" }}

    Run these commands together in your terminal.

    ```sh
    cd ~/Downloads &&
    {verify} {checksum} &&
    workdir=$(mktemp -d "$HOME/muesli-first-tree.XXXXXX") &&
    tar -xzf {archive} -C "$workdir" &&
    cd "$workdir"
    ```""")
        else:
            sections.append(f"**{label}.** For this documentation build, [build from source](#build-from-source).")

    return markdown.replace(marker, "\n\n".join(sections))

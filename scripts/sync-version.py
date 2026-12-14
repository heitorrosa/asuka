#!/usr/bin/env python3
# Propagate package.json's version into VERSION, src/constants.ts, the plugin
# manifest and the README/INSTALL tags.
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def write_text(path: Path, content: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)


def sync_install_tag(content: str, version: str) -> str:
    content = re.sub(r"`v\d+\.\d+\.\d+`", f"`v{version}`", content)
    content = re.sub(
        r"refs/tags/v\d+\.\d+\.\d+/INSTALL\.md",
        f"refs/tags/v{version}/INSTALL.md",
        content,
    )
    return content


def main() -> int:
    package_json = json.loads(read_text(ROOT / "package.json"))
    version = package_json.get("version")

    if not isinstance(version, str) or len(version) == 0:
        raise SystemExit("package.json version is missing")

    write_text(ROOT / "VERSION", f"{version}\n")

    constants_path = ROOT / "src" / "constants.ts"
    constants = read_text(constants_path)
    write_text(
        constants_path,
        re.sub(r'export const VERSION = "[^"]+";', f'export const VERSION = "{version}";', constants),
    )

    plugin_path = ROOT / ".opencode-plugin" / "plugin.json"
    plugin = json.loads(read_text(plugin_path))
    plugin["version"] = version
    write_text(plugin_path, json.dumps(plugin, indent=2, ensure_ascii=False) + "\n")

    readme_path = ROOT / "README.md"
    readme = read_text(readme_path)
    readme = re.sub(r"version-v\d+\.\d+\.\d+-", f"version-v{version}-", readme)
    readme = re.sub(r'alt="v\d+\.\d+\.\d+"', f'alt="v{version}"', readme)
    readme = re.sub(
        r"refs/tags/v\d+\.\d+\.\d+/INSTALL\.md",
        f"refs/tags/v{version}/INSTALL.md",
        readme,
    )
    readme = re.sub(r"`v\d+\.\d+\.\d+`", f"`v{version}`", readme)
    write_text(readme_path, readme)

    install_path = ROOT / "INSTALL.md"
    install = read_text(install_path)
    write_text(install_path, sync_install_tag(install, version))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

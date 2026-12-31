"""Verify the two InfraDiff distributions before handing them to PyPI."""

from email.parser import BytesParser
from pathlib import Path
import tarfile
import tomllib
import zipfile


def check_metadata(data: bytes, version: str) -> None:
    metadata = BytesParser().parsebytes(data)
    expected = {
        "Name": "infradiff",
        "Version": version,
        "License-Expression": "MIT",
        "Requires-Python": ">=3.11",
        "Description-Content-Type": "text/markdown",
        "Provides-Extra": "low-memory",
    }
    for field, value in expected.items():
        if metadata.get_all(field) != [value]:
            raise SystemExit(f"Unexpected {field} in package metadata")
    if metadata.get_payload(decode=True).strip() != Path("PYPI.md").read_bytes().strip():
        raise SystemExit("Package description differs from PYPI.md")


def main() -> None:
    version = tomllib.loads(Path("pyproject.toml").read_text("utf-8"))["project"]["version"]
    stem = f"infradiff-{version}"
    dist = Path("dist")
    wheel = dist / f"{stem}-py3-none-any.whl"
    source = dist / f"{stem}.tar.gz"
    if set(dist.iterdir()) != {wheel, source}:
        raise SystemExit("Use a clean dist directory with only this version's wheel and sdist")

    license_text = Path("LICENSE").read_bytes()
    with tarfile.open(source) as archive:
        check_metadata(archive.extractfile(f"{stem}/PKG-INFO").read(), version)
        if archive.extractfile(f"{stem}/LICENSE").read() != license_text:
            raise SystemExit("Source license mismatch")

    with zipfile.ZipFile(wheel) as archive:
        info = f"{stem}.dist-info"
        check_metadata(archive.read(f"{info}/METADATA"), version)
        if archive.read(f"{info}/licenses/LICENSE") != license_text:
            raise SystemExit("Wheel license mismatch")
        modules = {p.relative_to("src").as_posix() for p in Path("src/infradiff").rglob("*.py")}
        installed = {name for name in archive.namelist() if not name.startswith(f"{info}/")}
        if installed != modules:
            raise SystemExit("Wheel contents differ from the Python package")


if __name__ == "__main__":
    main()

"""Produce public portable and clean GitHub source ZIPs with reviewed allowlists."""
from pathlib import Path
import argparse
import zipfile

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "发布包"
SOURCE_FILES = ["README.md", "LICENSE", ".gitignore", ".gitattributes", "requirements.txt", "run.py",
                "build.ps1", "download_fonts.py", "package_release.py", "preview.py", "auto_connect.py", "自动连接与诊断.ps1", "自动连接与诊断.cmd", "使用说明.md", "CHANGELOG.md", "THIRD_PARTY.md", "测试记录.md"]


def build_archives(source_only=False, portable=None):
    OUTPUT.mkdir(exist_ok=True)
    portable = Path(portable) if portable else ROOT / "dist" / "浮光歌词"
    generated = []
    if not source_only:
        if not (portable / "浮光歌词.exe").is_file():
            raise RuntimeError("Build the application before packaging, or use --source-only")
        portable_archive = OUTPUT / "FloatingLyrics-Windows-x64.zip"
        with zipfile.ZipFile(portable_archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for path in sorted(portable.rglob("*")):
                relative = path.relative_to(portable)
                if not path.is_file() or any(part in {"用户配置", "ShouJinTi", "字体库", "__pycache__"} for part in relative.parts):
                    continue
                archive.write(path, Path("浮光歌词") / relative)
        generated.append(portable_archive)
    selected = [ROOT / path for path in SOURCE_FILES]
    for directory in [ROOT / "app", ROOT / "tests", ROOT / ".github", ROOT / "docs", ROOT / "templates"]:
        selected.extend(path for path in directory.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
    selected.extend((ROOT / "assets" / "fonts").glob("*/OFL.txt"))
    selected.append(ROOT / "assets" / "app.ico")
    for name in ["01-仅显示歌词.png", "02-悬停控制栏.png", "03-外观与快捷键.png", "08-音量调节.png"]:
        selected.append(ROOT / "预览" / name)
    source_archive = OUTPUT / "FloatingLyrics-GitHub-Source.zip"
    with zipfile.ZipFile(source_archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(set(selected)):
            archive.write(path, Path("FloatingLyrics") / path.relative_to(ROOT))
    generated.append(source_archive)
    for path in generated:
        with zipfile.ZipFile(path) as archive:
            assert archive.testzip() is None
            names = archive.namelist()
            assert not any("用户配置/" in name or "/ShouJinTi/" in name for name in names)
            if "Source" in path.name:
                assert not any("/.venv/" in name or "/dist/" in name or name.endswith((".db", ".krc", ".log")) for name in names)
            print(path.name, round(path.stat().st_size / 1024 / 1024, 2), "MB", len(names), "files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-only", action="store_true", help="Package clean source without requiring a built executable")
    parser.add_argument("--portable-dir", type=Path, help="Package a portable build from an alternate output directory")
    args = parser.parse_args()
    build_archives(source_only=args.source_only, portable=args.portable_dir)

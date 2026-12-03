"""Fetch unmodified upstream fonts and preserve source and license files."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import struct
from pathlib import Path
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).parent / "assets" / "fonts"
FONTS = [
    ("NotoSansSC", "思源黑体 / Noto Sans SC", "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/notosanssc/OFL.txt"),
    ("NotoSerifSC", "思源宋体 / Noto Serif SC", "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifsc/OFL.txt"),
    ("LXGWWenKai", "霞鹜文楷", "https://raw.githubusercontent.com/lxgw/LxgwWenKai/main/fonts/TTF/LXGWWenKai-Regular.ttf", "https://raw.githubusercontent.com/lxgw/LxgwWenKai/main/OFL.txt"),
    ("ZCOOLKuaiLe", "站酷快乐体", "https://raw.githubusercontent.com/google/fonts/main/ofl/zcoolkuaile/ZCOOLKuaiLe-Regular.ttf", "https://raw.githubusercontent.com/google/fonts/main/ofl/zcoolkuaile/OFL.txt"),
]


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "FloatingLyrics-FontDownload/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        data = response.read()
        expected = response.headers.get("Content-Length")
        if expected and len(data) != int(expected):
            raise IOError(f"Incomplete download: {len(data)} of {expected} bytes")
        return data


def validate_font(data):
    if data[:4] not in (b"\0\1\0\0", b"OTTO"):
        raise ValueError("Invalid TrueType/OpenType font")
    count = struct.unpack_from(">H", data, 4)[0]
    for index in range(count):
        _, _, offset, size = struct.unpack_from(">4sIII", data, 12 + index * 16)
        if offset + size > len(data):
            raise ValueError("Truncated font table")


def get_font(item):
    name, label, url, license_url = item
    directory = ROOT / name
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{name}.ttf"
    data = destination.read_bytes() if destination.exists() else download(url)
    # Font signatures: TrueType, OpenType or TrueType collection.
    try:
        validate_font(data)
    except ValueError:
        data = download(url)
        validate_font(data)
    destination.write_bytes(data)
    license_file = directory / "OFL.txt"
    if not license_file.exists():
        license_file.write_bytes(download(license_url))
    record = dict(name=label, filename=str(destination.relative_to(ROOT)), source=url,
                  license="SIL Open Font License 1.1", sha256=hashlib.sha256(data).hexdigest())
    print(name, len(data), "bytes", flush=True)
    return record


def get_shoujin():
    url = "https://codeload.github.com/caicaibuchicai/textFont/zip/refs/heads/master"
    directory = ROOT / "ShouJinTi"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / "ShouJinTi.ttf"
    if not destination.exists():
        archive = zipfile.ZipFile(io.BytesIO(download(url)))
        fonts = [i for i in archive.infolist() if i.filename.lower().endswith(".ttf")]
        if len(fonts) != 1:
            raise ValueError("Upstream thin-gold font layout changed")
        destination.write_bytes(archive.read(fonts[0]))
        license_path = next(i for i in archive.namelist() if i.endswith("/LICENSE"))
        (directory / "UPSTREAM-REPOSITORY-LICENSE.txt").write_bytes(archive.read(license_path))
    notice = """瘦金体来源：https://github.com/caicaibuchicai/textFont
保留上游字体原始文件，未修改字体内容或声明拥有字体版权。
源仓库含 MIT 代码许可，但未提供可明确核实的字体单独授权；代码许可不等于字体许可。
此文件按用户要求下载到其本机供个人试用。商用、发布软件或再次分发前，请向字体权利人取得授权；如无授权，请移除此目录。
其余四款字体分别附带 SIL OFL 1.1 许可，可按对应许可使用与分发。
"""
    (directory / "使用说明.txt").write_text(notice, "utf-8")
    data = destination.read_bytes()
    print("ShouJinTi", len(data), "bytes", flush=True)
    return dict(name="瘦金体（个人试用，授权见随附说明）", filename="ShouJinTi/ShouJinTi.ttf", source=url,
                license="Font-specific redistribution rights not verified; see 使用说明.txt", sha256=hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--personal-shoujin", action="store_true", help="Download the separately licensed thin-gold font for personal local use")
    arguments = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(get_font, FONTS))
    if arguments.personal_shoujin:
        records.append(get_shoujin())
    (ROOT / "字体来源.json").write_text(json.dumps(records, ensure_ascii=False, indent=2), "utf-8")

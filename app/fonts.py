from pathlib import Path
import sys

from PySide6.QtGui import QFontDatabase


BUILTIN_FAMILIES = []


def load_fonts():
    roots = [Path(__file__).resolve().parent.parent / "assets" / "fonts"]
    if getattr(sys, "frozen", False):
        roots.append(Path(sys.executable).parent / "字体库")
    seen = set()
    for root in roots:
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in (".ttf", ".otf") or path.resolve() in seen:
                continue
            seen.add(path.resolve())
            number = QFontDatabase.addApplicationFont(str(path))
            if number >= 0:
                for family in QFontDatabase.applicationFontFamilies(number):
                    if family not in BUILTIN_FAMILIES:
                        BUILTIN_FAMILIES.append(family)
    return BUILTIN_FAMILIES

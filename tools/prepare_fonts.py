"""Rebuild the local Chinese and Latin subsets from the original TTF files.

Run only when updating fonts or extending coverage. See docs/brand/品牌素材.md.
Application builds use the checked-in subsets and never download a font.
"""

from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
INPUTS = {
    "Noto+Serif+SC": "e553aa4a7eb6e45ba39d7a562ef4b51ac5764d21ce9ea12995f264a9b3e63cd7",
    "Noto+Sans+SC": "6cbd3ac22ef454e4e9bcfb67369ea94297002a218e9abebc90852534afee096a",
    "Yuan400": "d14f5a453a221525f0db4887412712cbc03a84d0dc44ce2d22d51d1c136ed9a1",
    "Yuan500": "f2ab724d799497b9eafed501528fbc15ba6987769b767ab450ee28f7b81bb4d8",
    "Yuan700": "f392de4cba941f3c44c7770cfed7ac3c658b46b7e3a4b2546fe155010109d403",
    "Nunito": "f2a6ab02dcefcf4c7481e92ffb49ad0c7bc7a19ccd18eb5d7d9f4e21211998c6",
}


def make_font(folder: Path, name: str, label: str, chars: str, weight=None, pdf=False):
    path = folder / f"{name}.ttf"
    if hashlib.sha256(path.read_bytes()).hexdigest() != INPUTS[name]:
        raise ValueError(f"Unexpected upstream font file for {name}")
    font = TTFont(path, recalcTimestamp=False)
    options = subset.Options()
    options.recalc_timestamp = False
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14, 16, 17]
    options.layout_features = ["kern", "liga", "locl", "tnum", "lnum"]
    selector = subset.Subsetter(options)
    selector.populate(text=chars)
    selector.subset(font)
    if weight is not None:
        instantiateVariableFont(font, {"wght": weight}, inplace=True)
    # Give modified font files distinct names, keeping the copyright and license fields.
    family = "ReelInk " + label.capitalize()
    tag = family.replace(" ", "")
    for item in font["name"].names:
        alias = {1: family, 3: tag, 4: family, 6: tag, 16: family}.get(item.nameID)
        if alias:
            item.string = alias.encode(item.getEncoding())
    if pdf:
        font.save(ROOT / "backend" / f"{label}.ttf")
    out = ROOT / "public" / "reelink" / "fonts" / f"{label}.woff2"
    out.parent.mkdir(parents=True, exist_ok=True)
    font.flavor = "woff2"
    font.save(out)
    print(label, len(font.getBestCmap()), "glyphs,", out.stat().st_size, "bytes", flush=True)


def prepare(folder):
    # GB2312 levels one and two plus all Chinese characters used in the interface.
    gb = b"".join(bytes((x, y)) for x in range(0xB0, 0xF8) for y in range(0xA1, 0xFF)).decode(
        "gb2312", "ignore"
    )
    text = "".join(
        file.read_text(encoding="utf-8")
        for file in [
            *(ROOT / "src").rglob("*.tsx"),
            *(ROOT / "src").rglob("*.ts"),
            *(ROOT / "backend").glob("*.py"),
        ]
        if ".test." not in file.name
    )
    ui = "".join(sorted(set(re.findall(r"[\u3000-\u303f\u3400-\u9fff\uff01-\uff5e]", text))))
    marks = "　、。！？：；（）【】《》〈〉「」“”‘’…·—–，％＋／＆×"
    latin = "".join(chr(n) for n in range(32, 127))
    make_font(folder, "Noto+Serif+SC", "display", ui + marks + latin + gb[:3755], 715, pdf=True)
    make_font(folder, "Noto+Sans+SC", "text", ui + marks + gb)
    make_font(folder, "Nunito", "rounded-latin", latin + "".join(chr(n) for n in range(160, 592)) + "…·—–“”’‘")
    make_font(folder, "Yuan400", "rounded-text", ui + marks + gb)
    make_font(folder, "Yuan500", "rounded-medium", ui + marks + gb)
    make_font(folder, "Yuan700", "rounded-heading", ui + marks + latin + gb[:3755], pdf=True)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))

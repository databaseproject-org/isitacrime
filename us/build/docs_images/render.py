"""Rebuild the repository artwork with Pillow: python us/build/docs_images/render.py."""
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[2] / "docs" / "images"
NIGHT, PAPER, YELLOW = "#141413", "#efefef", "#ffff00"
INK = "#0b0b0b"
DARK = (NIGHT, PAPER, "#c5c5c5", "#50504e", YELLOW, "#93934d")
LIGHT = (PAPER, NIGHT, "#454541", "#a3a39c", "#565600", "#767646")

ACCURACY = (
    ("When the reader called a rule a crime", "85.5", "75.9", "91.7"),
    ("Crimes found in the sample", "91.5", "82.8", "96.1"),
    ("Local entry classified as new conduct", "92.4", "86.8", "95.7"),
    ("Crime class for a first violation", "90", "79.9", "95.3"),
    ("Penalty read without substantive error", "99", "94.6", "99.8"),
    ("Mental state shown on the site", "98.3", "91.1", "99.7"),
    ("Issuing agency named", "100", "94.0", "100"),
)

COUNT = (
    ("", "8,866", "crimes in the U.S. Code"),
    ("+", "372,795", "criminal acts in the CFR"),
    ("+", "1,403", "federal land entries\nestimated new conduct"),
    ("=", "~383,064", "federal crimes"),
)


@lru_cache
def font(size, family="mono", layout_engine=None):
    paths = {
        "display": "libre-franklin-black-italic.ttf",
        "mono": "ibm-plex-mono-regular.ttf",
        "medium": "ibm-plex-mono-medium.ttf",
    }
    return ImageFont.truetype(HERE / "fonts" / paths[family], size, layout_engine=layout_engine)


def wordmark(layout_engine=None):
    base = Image.new("RGBA", (560, 170))
    draw = ImageDraw.Draw(base)
    draw.rectangle((24, 23, 526, 140), fill="#f3f3f3", outline=INK, width=2)
    draw.text((55, 81), "IS IT A", font=font(58, "display", layout_engine), fill=INK, anchor="lm")
    tag = Image.new("RGBA", (252, 88), YELLOW)
    ImageDraw.Draw(tag).text((126, 45), "CRIME?", font=font(58, "display", layout_engine),
                             fill="#111111", anchor="mm")
    base.alpha_composite(tag.rotate(-2.5, Image.Resampling.BICUBIC, expand=True), (262, 33))
    return base.rotate(1.5, Image.Resampling.BICUBIC, expand=True)


def place_wordmark(image, position, size, shadow, layout_engine=None):
    mark = wordmark(layout_engine).resize(size, Image.Resampling.LANCZOS)
    x, y = position
    offset = round(size[0] / 68)
    tint = Image.new("RGBA", mark.size, shadow)
    tint.putalpha(mark.getchannel("A"))
    image.paste(tint, (x + offset, y + offset), tint)
    image.paste(mark, (x, y), mark)


def header(shadow):
    image = Image.new("RGBA", (584, 184))
    place_wordmark(image, (4, 0), (564, 182), shadow)
    return image


def accuracy_chart(palette):
    ground, ink, muted, line, accent, interval = palette
    chart_height = 395 + 72 * (len(ACCURACY) - 3)
    image = Image.new("RGB", (820, chart_height), ground)
    draw = ImageDraw.Draw(image)
    draw.text((35, 30), "Accuracy varied by question", fill=ink, font=font(41, "display"))
    draw.text((37, 93), "Sample result and 95% range", fill=muted, font=font(20))

    start, end = 521, 771
    for value in (0, 50, 100):
        x = start + (end - start) * value / 100
        draw.text((x, 148), f"{value}%", fill=muted, font=font(19), anchor="mm")
        draw.line((x, 170, x, chart_height - 37), fill=line, width=1)

    for index, (label, score, low, high) in enumerate(ACCURACY):
        y = 193 + 72 * index
        draw.text((37, y - 15), label, fill=ink, font=font(20, "medium"))
        draw.text((37, y + 13), f"{score}% · {low}% to {high}%", fill=muted, font=font(20))
        draw.line((start, y + 7, end, y + 7), fill=line, width=2)
        a, b, dot = (start + (end - start) * float(value) / 100 for value in (low, high, score))
        draw.rectangle((a, y - 3, b, y + 17), outline=interval, width=2)
        draw.ellipse((dot - 6, y + 1, dot + 6, y + 13), fill=accent)
    return image


def count_chart(palette):
    ground, ink, muted, line, accent, _ = palette
    image = Image.new("RGB", (820, 398), ground)
    draw = ImageDraw.Draw(image)
    draw.text((35, 27), "The First Known Tally", fill=ink, font=font(44, "display"))

    for index, (operator, value, label) in enumerate(COUNT):
        y = 109 + index * 60
        if operator == "=":
            draw.line((37, y - 15, 781, y - 15), fill=line, width=2)
        color = accent if operator == "=" else ink
        draw.text((39, y + 21), operator, fill=accent, font=font(32, "medium"), anchor="lm")
        draw.text((351, y + 20), value, fill=color, font=font(47, "display"), anchor="rm")
        primary, _, secondary = label.partition("\n")
        if secondary:
            draw.text((387, y + 10), primary, fill=color, font=font(24, "medium"), anchor="lm")
            draw.text((387, y + 34), secondary, fill=muted, font=font(19), anchor="lm")
        else:
            draw.text((387, y + 24), primary, fill=color, font=font(24, "medium"), anchor="lm")
    draw.text((38, 353), "A rough count. Federal law only.", fill=muted, font=font(20))
    return image


def social_preview():
    image = Image.new("RGB", (1280, 640), NIGHT)
    layout_engine = ImageFont.Layout.BASIC
    place_wordmark(image, (65, 49), (405, 130), YELLOW, layout_engine)
    draw = ImageDraw.Draw(image)
    headline = font(88, "display", layout_engine)
    draw.text((96, 228), "The First Known Tally", fill=YELLOW, font=headline)
    draw.text((98, 342), "of Federal Crimes", fill=PAPER, font=headline)
    draw.text((103, 497), "Open data and code. Federal law only.", fill="#c5c5c5",
              font=font(29, layout_engine=layout_engine))
    return image


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for theme, palette, shadow in (("dark", DARK, YELLOW), ("light", LIGHT, INK)):
        header(shadow).save(OUTPUT / f"wordmark-{theme}.png", optimize=True)
        accuracy_chart(palette).save(OUTPUT / f"accuracy-{theme}.png", optimize=True)
        count_chart(palette).save(OUTPUT / f"federal-count-{theme}.png", optimize=True)
    social_preview().save(OUTPUT / "social-preview.png", optimize=True)


if __name__ == "__main__":
    main()

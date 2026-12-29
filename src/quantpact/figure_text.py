"""Simplified Chinese type and line breaking shared by the two PNG renderers."""

import re

from PIL import ImageFont


# Use installed Simplified Chinese faces only. A Latin fallback would silently
# replace most of an exported article with missing-glyph boxes.
_FONTS = (
    ("/System/Library/Fonts/STHeiti Medium.ttc", 1),
    ("/System/Library/Fonts/STHeiti Light.ttc", 1),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 2),
    ("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc", 0),
    ("C:/Windows/Fonts/msyh.ttc", 0),
)


def font(size, faces=_FONTS):
    for path, index in faces:
        try:
            return ImageFont.truetype(path, size, index=index)
        except OSError:
            continue
    raise ValueError("找不到中文字体，请安装黑体、Noto Sans CJK 或微软雅黑后重试")


def lines(text, font, width):
    """Keep punctuation with the preceding word and preserve every character."""
    lines, line = [], ""
    # Do not split a date or a signed decimal across lines.
    for token in re.findall(r"[a-zA-Z0-9.+%≤＜−–-]+|.", " ".join(text.split())):
        chunks = token if font.getlength(token) > width else (token,)
        for chunk in chunks:
            if line and font.getlength(line + chunk) > width:
                split = len(line) - int(chunk in "。，、；！？：）】")
                lines.append(line[:split])
                line = line[split:]
            line += chunk
    if line:
        lines.append(line)
    return lines

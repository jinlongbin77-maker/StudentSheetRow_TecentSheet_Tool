# -*- coding: utf-8 -*-
"""生成 GitHub 仓库的 social preview（分享卡片图，推荐 1280x640）。"""
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))


def font(size, bold=False):
    names = ["msyhbd.ttc", "msyh.ttc"] if bold else ["msyh.ttc", "msyhbd.ttc"]
    for n in names:
        p = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", n)
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def make():
    W, H = 1280, 640
    img = Image.new("RGB", (W, H), "#F5F7FA")
    d = ImageDraw.Draw(img)
    # 左侧蓝色块
    d.rounded_rectangle((0, 0, 430, H), radius=0, fill="#2563EB")
    for i in range(6):
        d.rounded_rectangle((70 + i * 56, 470, 105 + i * 56, 480),
                            radius=5, fill="#93C5FD")

    icon = Image.open(os.path.join(HERE, "app_icon_512.png")).convert("RGBA")
    icon = icon.resize((260, 260), Image.LANCZOS)
    img.paste(icon, (85, 120), icon)

    d.text((500, 168), "学员表格逐行截图工具", font=font(52, True), fill="#1F2937")
    d.text((500, 250), "腾讯文档在线表格  →  表头 + 每位学员行", font=font(28), fill="#4B5563")
    d.text((500, 302), "一键批量生成独立图片", font=font(28), fill="#4B5563")

    d.rounded_rectangle((500, 390, 800, 452), radius=12, fill="#2563EB")
    d.text((532, 405), "Windows  ·  v1.0.0", font=font(26, True), fill="#FFFFFF")
    d.rounded_rectangle((818, 390, 1030, 452), radius=12, fill="#E5E7EB")
    d.text((850, 405), "MIT License", font=font(26), fill="#374151")

    d.text((500, 520), "图形界面  ·  表头工作流  ·  独立 exe",
           font=font(24), fill="#6B7280")
    return img


if __name__ == "__main__":
    out = os.path.join(HERE, "social_preview.png")
    make().save(out)
    print("已生成", out)

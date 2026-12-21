# -*- coding: utf-8 -*-
"""生成「腾讯文档 · 学员截图工具」应用图标。

设计理念：蓝色圆角方块（软件主色 #2563EB）＋ 一张白色表格，
表格顶部是表头带，中间一行被高亮并带截图取景框角标 —— 直观表达
「从表格里截取一行（表头 + 学员行）」这个核心功能。

输出：
  app_icon.svg     矢量源文件
  app_icon_512.png 预览大图
  app_icon.png     256px 通用图
  app_icon.ico     Windows 多尺寸图标
"""
import os
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024                      # 超采样画布，最后缩小保证抗锯齿
BG_TOP = (79, 140, 248)       # #4F8CF8
BG_BOTTOM = (29, 78, 216)     # #1D4ED8
SHEET = (255, 255, 255)
HEADER = (191, 219, 254)      # #BFDBFE
ROW = (226, 232, 240)         # #E2E8F0
HILITE = (219, 234, 254)      # #DBEAFE
BLUE = (37, 99, 235)          # #2563EB
BLUE_DARK = (29, 78, 216)


def rounded_mask(size, radius):
    m = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(m)
    d.rounded_rectangle((0, 0, S - 1, S - 1), radius=radius, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / (size - 1)
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line((0, y, size, y), fill=c)
    return img


def make():
    # ---- 背景：蓝色渐变圆角方块 ----
    base = gradient(S, BG_TOP, BG_BOTTOM).convert("RGBA")
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, S - 1, S - 1),
                                           radius=232, fill=255)
    base.putalpha(mask)

    # ---- 白色表格卡片（带柔和阴影）----
    sx0, sy0, sx1, sy1 = 214, 176, 810, 848
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        (sx0 + 10, sy0 + 18, sx1 + 10, sy1 + 18), radius=46,
        fill=(8, 30, 90, 90))
    shadow = shadow.filter(ImageFilter.GaussianBlur(28))
    base = Image.alpha_composite(base, shadow)

    d = ImageDraw.Draw(base)
    d.rounded_rectangle((sx0, sy0, sx1, sy1), radius=46, fill=SHEET)

    # 卡片内边距
    x0, x1 = sx0 + 56, sx1 - 56
    # 表头带（浅蓝）+ 三列表头小块
    hy0, hy1 = sy0 + 52, sy0 + 176
    d.rounded_rectangle((x0, hy0, x1, hy1), radius=16, fill=HEADER)
    col_w = (x1 - x0 - 2 * 18) // 3
    for i in range(3):
        cx0 = x0 + 18 + i * (col_w + 18)
        d.rounded_rectangle((cx0, hy0 + 30, cx0 + col_w, hy0 + 94),
                            radius=10, fill=SHEET)

    # 普通数据行（灰色细条）
    row_ys = [sy0 + 234, sy0 + 320, sy0 + 530, sy0 + 616]
    for ry in row_ys:
        d.rounded_rectangle((x0, ry, x1 - 40, ry + 22), radius=11, fill=ROW)

    # ---- 被截取的学员行：高亮 + 蓝色取景框角标 ----
    ry0, ry1 = sy0 + 400, sy0 + 510
    d.rounded_rectangle((x0 - 12, ry0 - 8, x1 + 12, ry1 + 8),
                        radius=16, fill=HILITE)
    d.rounded_rectangle((x0 + 12, ry0 + 26, x1 - 96, ry0 + 64),
                        radius=9, fill=SHEET)
    d.rounded_rectangle((x0 + 12, ry0 + 74, x0 + 210, ry0 + 108),
                        radius=9, fill=SHEET)

    # 取景框四个角（截图语义）
    c = 30
    t = 9
    corners = [
        (x0 - 12, ry0 - 8, 1, 1),
        (x1 + 12, ry1 + 8, -1, 1),
        (x1 + 12, ry0 - 8, -1, -1),
        (x0 - 12, ry1 + 8, 1, -1),
    ]
    for cx, cy, dx, dy in corners:
        d.line((cx, cy, cx + dx * c, cy), fill=BLUE, width=t)
        d.line((cx, cy, cx, cy + dy * c), fill=BLUE, width=t)

    return base


def export(base):
    # 512 预览
    base.resize((512, 512), Image.LANCZOS).save(
        os.path.join(HERE, "app_icon_512.png"))
    # 256 通用
    base.resize((256, 256), Image.LANCZOS).save(
        os.path.join(HERE, "app_icon.png"))
    # Windows ICO 多尺寸
    sizes = [16, 24, 32, 48, 64, 128, 256]
    imgs = [base.resize((s, s), Image.LANCZOS) for s in sizes]
    imgs[0].save(os.path.join(HERE, "app_icon.ico"),
                 format="ICO", sizes=[(s, s) for s in sizes])
    print("图标已导出：app_icon.svg / app_icon_512.png / app_icon.png / app_icon.ico")


if __name__ == "__main__":
    export(make())

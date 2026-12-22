#!/usr/bin/env python3
"""앱 아이콘 변환기 — 원본 JPG(흰 바탕 둥근 사각형)에서 외곽 흰 여백을 투명으로 지우고
저장소의 모든 아이콘 파일을 한 번에 갱신한다.

  python3 desktop/make_icon.py --source path/to/icon.jpg

만드는 것
  desktop/app_icon.png           512×512 RGBA (투명 배경)
  desktop/app.ico               16/24/32/48/64/128/256 멀티사이즈 ICO
  docs/favicon.ico               desktop/app.ico 와 같음
  docs/assets/app_icon.png       512×512 (PWA·웹 앱 아이콘)
  docs/assets/ubc_favicon.png    64×64 (브라우저 탭 파비콘)
  docs/icon.svg                  새 아이콘을 품은 SVG(데이터 URI)
  android/app/src/main/res/mipmap-*/ic_launcher.png  (48/72/96/144/192)
"""
from __future__ import annotations

import argparse
import base64
import io
import os
import shutil

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)

# ICO 크기 — NSIS·Windows 바로가기·작업 표시줄 공용
ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
ANDROID_SIZES = {
    "mipmap-mdpi": 48,
    "mipmap-hdpi": 72,
    "mipmap-xhdpi": 96,
    "mipmap-xxhdpi": 144,
    "mipmap-xxxhdpi": 192,
}
MASTER = 1024          # 내부 작업용 고해상도 마스터
DARK = 18.0            # 둥근 사각형 테두리(진한 남색)의 최소 채널값 기준


def _resize_premul(rgba: np.ndarray, size: tuple[int, int]) -> Image.Image:
    """알파 프리멀티플라이(미리 곱하기) 후 LANCZOS 리샘플 — 흰/검은 테두리 번짐 방지."""
    arr = rgba.astype("float32")
    a = arr[..., 3:4] / 255.0
    pm = arr[..., :3] * a
    w, h = size
    chans = []
    for c in range(3):
        im = Image.fromarray(pm[..., c], "F").resize((w, h), Image.Resampling.LANCZOS)
        chans.append(np.asarray(im, dtype="float32"))
    aim = Image.fromarray(a[..., 0], "F").resize((w, h), Image.Resampling.LANCZOS)
    alpha = np.clip(np.asarray(aim, dtype="float32"), 0.0, 1.0)
    safe = np.where(alpha > 1e-4, alpha, 1.0)
    rgb = np.zeros((h, w, 3), dtype="float32")
    for c in range(3):
        rgb[..., c] = np.clip(chans[c] / safe, 0.0, 255.0)
    out_a = np.clip(alpha * 255.0, 0.0, 255.0)
    out_a[out_a < 3] = 0.0
    out = np.dstack([rgb, out_a]).round().astype("uint8")
    return Image.fromarray(out, "RGBA")


def cutout_transparent(source: str):
    """원본을 읽어 외곽(모서리 바깥) 흰 여백을 알파 0 으로 지우고 타이트하게 크롭한다."""
    im = Image.open(source).convert("RGB")
    rgb = np.asarray(im, dtype="int16")
    h, w, _ = rgb.shape
    mn = rgb.min(axis=2)

    # 1) 테두리에서 연결된 '거의 흰색' 영역만 바깥 여백으로 판정(아이콘 안 흰 글자는 안 들어오게)
    near_white = (mn >= 244)
    mask_arr = np.dstack([near_white.astype("uint8") * 255] * 3)
    mask_img = Image.fromarray(mask_arr, "RGB")   # PIL floodfill 은 RGB 에서 동작(L 모드에선 무시됨)
    ImageDraw.floodfill(mask_img, (0, 0), (128, 128, 128), thresh=0)
    outer = np.asarray(mask_img)[..., 0] == 128

    # 2) 바깥 여백과 맞닿은 3px 테두리는 흰색과 섞인 안티에일리어싱 → 알파를 계산해 부드럽게
    outer_img = Image.fromarray((outer * 255).astype("uint8"), "L")
    dil = np.asarray(outer_img.filter(ImageFilter.MaxFilter(7))) > 0
    ring = dil & ~outer

    alpha = np.ones((h, w), dtype="float32")
    alpha[outer] = 0.0
    rgb_f = rgb.astype("float32").copy()

    a_ring = np.clip((255.0 - mn[ring].astype("float32")) / (255.0 - DARK), 0.0, 1.0)
    ys, xs = np.nonzero(ring)
    src_px = rgb_f[ys, xs]
    a_col = a_ring[:, None]
    with np.errstate(divide="ignore", invalid="ignore"):
        unmixed = np.clip((src_px - (1.0 - a_col) * 255.0) / np.maximum(a_col, 1e-3), 0.0, 255.0)
    rgb_f[ys, xs] = np.where(a_col > 0.02, unmixed, 0.0)
    alpha[ys, xs] = np.where(a_ring > 0.985, 1.0, np.where(a_ring < 0.02, 0.0, a_ring))

    # 3) 완전 투명 픽셀의 RGB 는 테두리 색(진한 남색)으로 채워 리샘플 때 흰 번짐 방지
    solid_edge = rgb_f[(alpha > 0.5) & dil & ~outer]
    edge_color = np.median(solid_edge, axis=0) if len(solid_edge) else np.array([20.0, 46.0, 86.0])
    rgb_f[alpha <= 0.0] = edge_color

    rgba = np.dstack([rgb_f, alpha * 255.0]).round().clip(0, 255).astype("uint8")

    # 4) 알파가 있는 부분만 타이트하게 잘라 정사각형 캔버스에 꽉 채운다
    solid_y, solid_x = np.nonzero(alpha > 0.02)
    y0, y1 = int(solid_y.min()), int(solid_y.max()) + 1
    x0, x1 = int(solid_x.min()), int(solid_x.max()) + 1
    crop = rgba[y0:y1, x0:x1]
    ch, cw = crop.shape[:2]
    side = max(ch, cw)
    canvas = np.zeros((side, side, 4), dtype="uint8")
    canvas[..., :3] = edge_color.astype("uint8")
    oy, ox = (side - ch) // 2, (side - cw) // 2
    canvas[oy:oy + ch, ox:ox + cw] = crop
    return canvas, (x0, y0, x1, y1), side


def build_ico(master: np.ndarray, path: str) -> None:
    frames = [_resize_premul(master, (s, s)) for s in ICO_SIZES]
    frames.sort(key=lambda im: im.size[0])
    frames[-1].save(path, format="ICO", sizes=[im.size for im in frames], append_images=frames[:-1])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="뉴스 데스크 앱 아이콘 변환")
    ap.add_argument("--source", required=True, help="원본 이미지(흰 바탕 둥근 사각형 JPG/PNG)")
    args = ap.parse_args(argv)

    canvas, bbox, side = cutout_transparent(args.source)
    master_im = _resize_premul(canvas, (MASTER, MASTER))
    master = np.asarray(master_im)
    print(f"[icon] 원본 영역 {bbox} ({side}px) → 마스터 {MASTER}px")

    # 1) desktop/app_icon.png (512)
    app_icon = _resize_premul(master, (512, 512))
    app_icon.save(os.path.join(BASE, "app_icon.png"), optimize=True)

    # 2) desktop/app.ico (멀티사이즈)
    ico_path = os.path.join(BASE, "app.ico")
    build_ico(master, ico_path)

    # 3) docs/favicon.ico (같은 파일), docs/assets/*
    docs = os.path.join(ROOT, "docs")
    shutil.copyfile(ico_path, os.path.join(docs, "favicon.ico"))
    assets = os.path.join(docs, "assets")
    os.makedirs(assets, exist_ok=True)
    app_icon.save(os.path.join(assets, "app_icon.png"), optimize=True)
    _resize_premul(master, (64, 64)).save(os.path.join(assets, "ubc_favicon.png"), optimize=True)

    # 4) docs/icon.svg — 새 아이콘을 데이터 URI 로 품은 self-contained SVG
    buf = io.BytesIO()
    app_icon.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" '
           'aria-label="UBC 보도정보시스템">\n'
           f'  <image width="512" height="512" href="data:image/png;base64,{b64}"/>\n'
           '</svg>\n')
    with open(os.path.join(docs, "icon.svg"), "w", encoding="utf-8") as f:
        f.write(svg)

    # 5) Android 런처 아이콘 mipmap-*
    res = os.path.join(ROOT, "android", "app", "src", "main", "res")
    for folder, size in ANDROID_SIZES.items():
        target = os.path.join(res, folder, "ic_launcher.png")
        if not os.path.isdir(os.path.dirname(target)):
            continue
        _resize_premul(master, (size, size)).save(target, optimize=True)

    print("[icon] 완료 — desktop/app_icon.png, desktop/app.ico, docs/favicon.ico, docs/assets/*, docs/icon.svg, android mipmap-*")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

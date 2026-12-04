# -*- coding: utf-8 -*-
"""下载自托管 DEM 地形瓦片（terrarium webp），供国内部署用。

为什么需要：
  前端 `tiles/ready` 存在即表示"已自托管瓦片"，会走 `tiles/terrarium/{z}/{x}/{y}.webp`；
  但瓦片目录是 .gitignore 的，没跟仓库走。线上只放 `tiles/ready` 而没有瓦片，
  用户开 3D 地形后每一片瓦片都会 404 —— 既坏功能又刷 404 日志。
  没有自托管时才会回退 s3.amazonaws.com，国内跨境极慢甚至不可达。

用法：python deploy/fetch_dem_tiles.py
产出：crawled/gaokao-iframe/tiles/terrarium/{z}/{x}/{y}.webp
"""
import concurrent.futures
import math
import ssl
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "crawled" / "gaokao-iframe" / "tiles" / "terrarium"
BASE = "https://agentsfeed.org/app-demo/gaokao/tiles/terrarium"

# 与前端 DEM_BOUNDS 一致：bounds = [73,17,135,54]
W, S, E, N = 73.0, 17.0, 135.0, 54.0
MAX_ZOOM = 7
MIN_ZOOM = 2  # 原站也没有 z0/z1：地形图层 minzoom 4.8，低层级本来不会请求
WORKERS = 12


def deg2tile(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return max(0, min(n - 1, x)), max(0, min(n - 1, y))


def tasks():
    out = []
    for z in range(MIN_ZOOM, MAX_ZOOM + 1):
        x0, y0 = deg2tile(N, W, z)
        x1, y1 = deg2tile(S, E, z)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                out.append((z, x, y))
    return out


def grab(t):
    z, x, y = t
    target = OUT / str(z) / str(x) / f"{y}.webp"
    if target.exists() and target.stat().st_size > 1024:
        return ("skip", t, target.stat().st_size)
    target.parent.mkdir(parents=True, exist_ok=True)
    url = f"{BASE}/{z}/{x}/{y}.webp"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=40, context=ssl.create_default_context()) as r:
                body = r.read()
            if len(body) < 1024:
                raise ValueError(f"too small: {len(body)}")
            target.write_bytes(body)
            return ("ok", t, len(body))
        except Exception as exc:
            if attempt == 2:
                return ("err", t, repr(exc)[:80])
    return ("err", t, "unreachable")


def main():
    todo = tasks()
    print(f"[dem] 需要 {len(todo)} 片 (z{MIN_ZOOM}-z{MAX_ZOOM}, bounds {W},{S},{E},{N})")
    ok = fail = skip = err = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for i, (kind, t, extra) in enumerate(pool.map(grab, todo), 1):
            if kind == "ok":
                ok += 1
            elif kind == "skip":
                skip += 1
            elif kind == "fail":
                fail += 1
            else:
                err += 1
                print(f"  [ERR] {t}: {extra}", flush=True)
            if i % 50 == 0 or i == len(todo):
                print(f"[dem] {i}/{len(todo)} ok={ok} skip={skip} fail={fail} err={err}", flush=True)
    total = sum(f.stat().st_size for f in OUT.rglob("*.webp"))
    print(f"[dem] DONE ok={ok} skip={skip} fail={fail} err={err}  共 {total/1048576:.1f} MB")
    if err:
        sys.exit(1)


if __name__ == "__main__":
    main()

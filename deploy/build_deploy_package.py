# -*- coding: utf-8 -*-
"""构建高考志愿填报模拟器的部署包（静态包 + 后端包）。

产出（都写到官网工作区根目录，跟其它部署包放一起）：
  1. gaokao-deploy-YYYYMMDD.zip   浏览器静态资源 -> /www/wwwroot/codebn.cn/gaokao/
  2. gaokao-app-YYYYMMDD.zip     后端代码       -> /www/wwwroot/gaokao-app/

关键约定：
  * 应用入口是 crawled/gaokao-iframe/iframe-anon.html（新版，带预算/同分去向/5年走势/
    专业前景），仓库里的 index.html 是 init 时的旧快照（还带着已下线的登录流程），
    打包时**不**用它，入口统一由 iframe-anon.html 转成 index.html。
  * 打包后逐字节校验：包内 index.html 必须与源 iframe-anon.html 完全一致。
  * .env / gaokao.db 不进包（凭据与运行时数据由服务器自己生成）。
  * 自托管 DEM 地形瓦片（tiles/terrarium/）如果已下载就一起打进去；
    没有的话会在报告里明确标红 —— 因为只放 tiles/ready 而没有瓦片会让 3D 地形全程 404。
"""
import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "crawled" / "gaokao-iframe"
DEPLOY = REPO / "deploy"
OUT_DIR = Path(r"C:\kaifa_teacher\leqixiang-website")
STAGE = Path(r"C:\kaifa_teacher\leqixiang-website\_gaokao_stage")
DATE = "20261204"

ENTRY_SRC = SRC / "iframe-anon.html"
STALE = SRC / "index.html"   # init 时的旧快照，不进包

EXCLUDE_NAMES = {"__pycache__", ".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIX = (".bak", ".tmp", ".log", ".pyc")

# 校徽 Rename 表（必须与 iframe-anon.html 里的 UNI_LOGOS 保持一致）。
# 原因：部分 Linux 服务器 locale 不是 UTF-8，unzip 会把中文文件名解成乱码，
# 浏览器按原名请求必然 404。打包时统一改成 ASCII 文件名。
LOGO_MAP = {
    "北京大学": "pk", "清华大学": "thu", "复旦大学": "fudan", "上海交通大学": "sjtu",
    "浙江大学": "zju", "南京大学": "nju", "中国科学技术大学": "ustc", "武汉大学": "whu",
    "华中科技大学": "hust", "中山大学": "sysu", "四川大学": "scu", "西安交通大学": "xjtu",
    "哈尔滨工业大学": "hit", "南开大学": "nankai", "中国人民大学": "ruc",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def collect(src: Path):
    out = []
    for p in sorted(src.rglob("*")):
        if p.is_dir():
            if p.name in EXCLUDE_NAMES:
                continue
            continue
        if p.name in EXCLUDE_NAMES:
            continue
        if p.suffix.lower() in EXCLUDE_SUFFIX:
            continue
        out.append(p)
    return out


def build_static():
    stage = STAGE / "gaokao"
    if STAGE.exists():
        shutil.rmtree(STAGE)
    stage.mkdir(parents=True)

    for src_file in collect(SRC):
        rel = src_file.relative_to(SRC)
        if rel.as_posix() in ("index.html", "iframe-anon.html"):
            # index.html 是 init 时的旧快照（还带着已下线的登录流程），跳过；
            # iframe-anon.html 是真正的入口，下面转名成 index.html。
            continue
        # 校徽：中文名 -> ASCII 名（见 LOGO_MAP）
        if rel.parts[:2] == ("assets", "logos") and rel.suffix.lower() == ".webp":
            slug = LOGO_MAP.get(rel.stem)
            if not slug:
                print(f"  [WARN] 校徽没有 ASCII 映射，跳过: {rel.as_posix()}")
                continue
            dst = stage / "assets" / "logos" / (slug + ".webp")
        else:
            dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst)

    # 入口：iframe-anon.html -> index.html
    shutil.copy2(ENTRY_SRC, stage / "index.html")

    # 逐字节校验：包内入口必须与源文件一致
    if sha256(stage / "index.html") != sha256(ENTRY_SRC):
        raise SystemExit("打包失败：包内 index.html 与源 iframe-anon.html 不一致")
    if (stage / "iframe-anon.html").exists():
        raise SystemExit("打包失败：stage 里不该同时存在 iframe-anon.html")

    files = sorted(p for p in stage.rglob("*") if p.is_file())
    out_zip = OUT_DIR / f"gaokao-deploy-{DATE}.zip"
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            zf.write(p, p.relative_to(stage).as_posix())
    return stage, files, out_zip


def build_app():
    stage = STAGE / "app"
    stage.mkdir(parents=True, exist_ok=True)
    for name in ("backend.py", "llm.py"):
        shutil.copy2(REPO / "crawled" / name, stage / name)
    for name in ("gaokao.service", "nginx-gaokao.conf", ".env.example",
                 "install-gaokao.sh", "verify_live_gaokao.py"):
        shutil.copy2(DEPLOY / name, stage / name)

    files = sorted(p for p in stage.rglob("*") if p.is_file())
    out_zip = OUT_DIR / f"gaokao-app-{DATE}.zip"
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in files:
            zf.write(p, p.relative_to(stage).as_posix())
    return files, out_zip


def report(stage, static_files, static_zip, app_files, app_zip):
    total = sum(p.stat().st_size for p in static_files)
    tiles = [p for p in static_files if "tiles/terrarium" in p.relative_to(stage).as_posix()]
    tile_mb = sum(p.stat().st_size for p in tiles) / 1048576

    print("=" * 66)
    print("  高考志愿填报模拟器 · 部署包")
    print("=" * 66)
    print(f"静态包 {static_zip.name}")
    print(f"  文件数 {len(static_files)}   原始 {total/1048576:.1f} MB   "
          f"zip {static_zip.stat().st_size/1048576:.1f} MB")
    print(f"  SHA256 {sha256(static_zip)}")
    print(f"后端包 {app_zip.name}")
    print(f"  文件数 {len(app_files)}   zip {app_zip.stat().st_size/1048576:.2f} MB")
    print(f"  SHA256 {sha256(app_zip)}")
    print("-" * 66)
    print(f"  入口 index.html = 源 iframe-anon.html (SHA256 一致: "
          f"{sha256(stage / 'index.html')[:16]}...)")
    print(f"  自托管 DEM 瓦片 {len(tiles)} 片 / {tile_mb:.1f} MB")
    if not tiles:
        print("  [!] 没有 DEM 瓦片：线上开 3D 地形会全部 404。"
              "先跑 python deploy/fetch_dem_tiles.py")
    else:
        print("  [OK] DEM 瓦片已随包，3D 地形走本站自托管，不依赖境外 s3")
    secrets = [p for p in static_files + app_files if p.name in (".env", "gaokao.db")]
    print(f"  凭据/运行时数据误入包: {len(secrets)} 个（应为 0）")
    print("=" * 66)


if __name__ == "__main__":
    if not ENTRY_SRC.exists():
        raise SystemExit(f"找不到入口源文件: {ENTRY_SRC}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stage, static_files, static_zip = build_static()
    app_files, app_zip = build_app()
    report(stage, static_files, static_zip, app_files, app_zip)

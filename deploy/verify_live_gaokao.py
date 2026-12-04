# -*- coding: utf-8 -*-
"""线上验收：https://codebn.cn/gaokao/ 是否真的按预期上线并对齐。

部署后跑一次：python deploy/verify_live_gaokao.py
全部通过退出码 0；有失败退出码 1。只用标准库，本机和服务器都能直接跑。
"""
import http.client
import json
import ssl
import sys
import urllib.error
import urllib.request

HOST = "codebn.cn"
BASE = "https://" + HOST
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) codebn-deploy-check"}

fails = []


def check(ok, label, extra=None):
    print(("[PASS] " if ok else "[FAIL] ") + label + (" -> " + repr(extra) if extra is not None else ""))
    if not ok:
        fails.append(label)


def get(path, method="GET", timeout=40):
    req = urllib.request.Request(BASE + path, headers=UA, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()
    except Exception as e:
        return None, {}, str(e).encode()


def main():
    print("=" * 62)
    print("  线上验收 https://" + HOST + "/gaokao/")
    print("=" * 62)

    st, hd, body = get("/gaokao/")
    check(st == 200, "入口 /gaokao/ 返回 200", st)
    html = body.decode("utf-8", "replace") if isinstance(body, bytes) else ""
    check("高考志愿填报模拟器" in html, "入口页标题正确")
    check("no-cache" in (hd.get("Cache-Control") or ""), "HTML 为 no-cache（发版即生效）", hd.get("Cache-Control"))
    check("agentsfeed.org" not in html, "无残留 agentsfeed.org 引用")
    check("cloudflareinsights" not in html, "无残留第三方 Cloudflare 埋点")

    st, _, _ = get("/gaokao/unis.json")
    check(st == 200, "院校数据 unis.json 200", st)
    st, hd, _ = get("/gaokao/vendor/maplibre-gl.js", "HEAD")
    check(st == 200, "地图库 maplibre-gl.js 200", st)
    cc = hd.get("Cache-Control") or ""
    check("max-age=2592000" in cc, "静态资源 30 天缓存", cc)
    st, _, _ = get("/gaokao/tiles/terrarium/6/52/27.webp", "HEAD")
    check(st == 200, "自托管 DEM 地形瓦片 200（不再 404）", st)
    # 校徽已改为 ASCII 文件名（中文名在非 UTF-8 locale 的服务器上会被解成乱码）
    logo_bad = []
    for slug in ("whu", "pk", "thu", "fudan"):
        s, _, _ = get("/gaokao/assets/logos/" + slug + ".webp", "HEAD")
        if s != 200:
            logo_bad.append((slug, s))
    check(not logo_bad, "校徽资源 200（ASCII 文件名）", logo_bad)
    check('"武汉大学":"whu"' in html, "入口页使用 ASCII 校徽映射")

    st, _, body = get("/gaokao/api/health")
    try:
        h = json.loads(body.decode("utf-8"))
        ok = st == 200 and h.get("ok") is True and int(h.get("unis", 0)) > 1500
    except Exception:
        h = body[:120]
        ok = False
    check(ok, "/api/health 正常且院校数 >1500", h)

    st, _, body = get("/gaokao/api/meta")
    try:
        provinces = len(json.loads(body.decode("utf-8")).get("provinces") or [])
    except Exception:
        provinces = -1
    check(st == 200 and provinces >= 25, "/api/meta 返回省份数据", {"status": st, "provinces": provinces})

    st, _, body = get("/gaokao/api/stats?type=province")
    try:
        data = json.loads(body.decode("utf-8")).get("data") or []
        top = data[0]["label"] if data else None
    except Exception:
        data, top = [], None
    check(st == 200 and len(data) >= 25, "/api/stats?type=province 有数据（本轮新实装）",
          {"n": len(data), "top": top})

    st, _, body = get("/gaokao/api/recommend?prov=%E6%B9%96%E5%8C%97&subj=%E7%89%A9%E7%90%86&score=620")
    try:
        bands = json.loads(body.decode("utf-8")).get("bands")
    except Exception:
        bands = None
    check(st == 200 and bool(bands), "/api/recommend 返回冲稳保结果", {"status": st, "hasBands": bool(bands)})

    secure = samesite = None
    try:
        conn = http.client.HTTPSConnection(HOST, 443, timeout=30, context=ssl.create_default_context())
        conn.request("PUT", "/gaokao/api/profile",
                     body=json.dumps({"_verify": "live-check"}).encode(),
                     headers={"Content-Type": "application/json", "User-Agent": UA["User-Agent"]})
        resp = conn.getresponse()
        cookie = resp.getheader("Set-Cookie") or ""
        resp.read()
        conn.close()
        secure = "Secure" in cookie
        samesite = "Lax" in cookie
    except Exception as e:
        print("[WARN] cookie 探测异常:", e)
    check(secure is True, "档案 cookie 带 Secure")
    check(samesite is True, "档案 cookie 为 SameSite=Lax（不是会被拒收的 None）")

    for page in ["/", "/students.html", "/singularity.html", "/yanxue.html"]:
        st, _, body = get(page)
        txt = body.decode("utf-8", "replace") if isinstance(body, bytes) else ""
        check(st == 200 and 'href="https://codebn.cn/gaokao/"' in txt,
              page + " 有「高考志愿」入口", st)
        check("styles.css?v=20261204-02" in txt, page + " 样式版本已升到 20261204-02")

    st, _, _ = get("/_site/homepage/styles.css?v=20261204-02", "HEAD")
    check(st == 200, "新样式文件可访问", st)

    print("\n" + "=" * 62)
    if fails:
        print("结果: %d 项未通过" % len(fails))
        for f in fails:
            print("  FAIL " + f)
        print("\n提示: 大面积 404 通常表示还没部署，先按 DEPLOY_20261204.md 第 4 节操作。")
    else:
        print("结果: 全部通过 —— 线上已对齐")
    print("=" * 62)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())

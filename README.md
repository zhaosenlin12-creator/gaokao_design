# 高考志愿填报模拟器 · gaokao_design

> 把全国 1500+ 所大学落在真实山河之上,按分数 / 位次 / 兴趣给冲稳保。

## 项目结构

```
.
├── index.html              # Vite 入口
├── package.json            # 依赖
├── vite.config.js          # Vite 配置
├── src/                    # React 19 + Vite 前端
│   ├── App.jsx             # 路由(landing / auth / app-demo)
│   ├── components/
│   │   ├── AuthPage.jsx
│   │   ├── GaokaoMapPage.jsx
│   │   └── SiteShell.jsx
│   ├── lib/auth.js
│   ├── main.jsx
│   ├── styles.css
│   └── test/
└── crawled/                # 爬取下来的原始前端 + 本地后端
    ├── backend.py          # Python HTTP API (:8787)
    ├── serve.py            # 静态文件服务 (:8765)
    ├── README.md
    └── gaokao-iframe/
        ├── iframe-anon.html    # 主页面(嵌 MapLibre GL + 1596 所大学数据)
        ├── unis.json           # 学校数据
        ├── geo/                # 中国边界 / 省份
        ├── assets/             # 校徽 / 装饰 / 背景音乐
        └── vendor/             # maplibre-gl.js
```

## 怎么跑(本地完整版)

需要 Python 3.10+。

### 1. 安装前端依赖
```bash
npm install
```

### 2. 启动后端 API(端口 8787)
```bash
python crawled/backend.py
```

### 3. 启动静态服务(端口 8765)
```bash
python crawled/serve.py
```

### 4. 打开页面
http://127.0.0.1:8765/iframe-anon.html

### 5. (可选)Vite 开发模式
```bash
npm run dev
```

## 数据来源

- 静态数据:`crawled/gaokao-iframe/unis.json`(1596 所学校)
- 地图瓦片:本地 `crawled/gaokao-iframe/tiles/`(可选,否则用 cartocdn 在线)
- 风格:古风 MapLibre GL 主题

## 部署上线（codebn.cn /gaokao/）

这个应用不是纯静态站——它有 13 个活接口（LLM 推荐 / RIASEC 测评 / 位次换算 /
院校画像 / 家庭预算 / 志愿档案），所以**挂在官网子路径、不挂 OSS**。

```
浏览器 ── https://codebn.cn/gaokao/        Nginx 直出静态
       └─ https://codebn.cn/gaokao/api/*   Nginx 反代 → 127.0.0.1:8787
```

`deploy/` 里是完整的部署工具链：

| 文件 | 作用 |
|---|---|
| `build_deploy_package.py` | 打静态包 + 后端包（入口用 `iframe-anon.html` 转 `index.html`，逐字节校验） |
| `fetch_dem_tiles.py` | 下载自托管 3D 地形瓦片（**必须在打包前跑一次**，否则开 3D 地形会全 404） |
| `nginx-gaokao.conf` | 需要粘进宝塔 Nginx 的 location 片段 |
| `gaokao.service` | systemd 单元（`127.0.0.1:8787`，只经 Nginx 反代） |
| `install-gaokao.sh` | 服务器一键安装 + 探活 |
| `local_prod_server.cjs` | 本地模拟生产拓扑（静态 + `/gaokao/api/` 反代） |
| `audit-gaokao.cjs` | 上线前真实浏览器验收（桌面 + 移动） |

完整步骤、验收数据和回滚办法见官网仓库的 `DEPLOY_20261204.md`。

### 后端生产环境变量

| 变量 | 本地默认 | 线上 |
|---|---|---|
| `GAOKAO_ROOT` | `crawled/gaokao-iframe` | `/www/wwwroot/codebn.cn/gaokao` |
| `GAOKAO_DB` | `crawled/gaokao.db` | `/www/wwwroot/gaokao-app/gaokao.db` |
| `GAOKAO_HOST` | `0.0.0.0` | `127.0.0.1` |
| `GAOKAO_PORT` | `8787` | `8787` |

LLM 密钥放服务器 `/www/wwwroot/gaokao-app/.env`（600），不进 git、不进部署包；
模板见 `deploy/.env.example`。


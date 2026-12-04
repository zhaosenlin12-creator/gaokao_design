#!/bin/bash
# 高考志愿填报模拟器 - 服务器一键安装（codebn.cn /gaokao/）
#
# 用法：
#   scp gaokao-deploy-YYYYMMDD.zip gaokao-app-YYYYMMDD.zip root@server:/tmp/
#   ssh root@server 'bash /tmp/install-gaokao.sh'
#
# 做四件事：
#   1. 静态资源 -> /www/wwwroot/codebn.cn/gaokao/   （Nginx 直出）
#   2. 后端代码 -> /www/wwwroot/gaokao-app/         （webroot 之外，不对外）
#   3. systemd 单元 gaokao.service，监听 127.0.0.1:8787
#   4. 探活 + 打印 Nginx 需要粘的那一段
#
# 不碰 Nginx 配置（那段由人工粘贴，或用 nginx_auto_patch.py 自动插入并先 nginx -t 校验）。

set -euo pipefail

WEBROOT=/www/wwwroot/codebn.cn
APPDIR=/www/wwwroot/gaokao-app
STATIC_ZIP=${1:-}
APP_ZIP=${2:-}
BACKUP=/www/backup
TS=$(date +%Y%m%d-%H%M%S)

log() { printf '\033[1;36m[gaokao]\033[0m %s\n' "$*"; }
die() { printf '\033[1;31m[gaokao] %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "需要 root 权限，请用 sudo 或 root 运行"
[ -n "$STATIC_ZIP" ] || die "用法: bash install-gaokao.sh <static.zip> <app.zip>"
[ -n "$APP_ZIP" ] || die "用法: bash install-gaokao.sh <static.zip> <app.zip>"
[ -f "$STATIC_ZIP" ] || die "找不到 $STATIC_ZIP"
[ -f "$APP_ZIP" ] || die "找不到 $APP_ZIP"
[ -d "$WEBROOT" ] || die "站点目录不存在: $WEBROOT（这是 codebn.cn 的站点根目录吗？）"

log "1/5 备份现有部署"
mkdir -p "$BACKUP"
if [ -d "$WEBROOT/gaokao" ]; then
  tar -czf "$BACKUP/gaokao-static-$TS.tar.gz" -C "$WEBROOT" gaokao
  log "    静态已备份 -> $BACKUP/gaokao-static-$TS.tar.gz"
fi
if [ -d "$APPDIR" ]; then
  tar -czf "$BACKUP/gaokao-app-$TS.tar.gz" -C "$(dirname "$APPDIR")" "$(basename "$APPDIR")"
  log "    后端已备份 -> $BACKUP/gaokao-app-$TS.tar.gz"
fi

log "2/5 解压静态资源 -> $WEBROOT/gaokao"
mkdir -p "$WEBROOT/gaokao"
unzip -oq "$STATIC_ZIP" -d "$WEBROOT/gaokao"
chown -R www:www "$WEBROOT/gaokao"
find "$WEBROOT/gaokao" -type d -exec chmod 755 {} +
find "$WEBROOT/gaokao" -type f -exec chmod 644 {} +
log "    文件数 $(find "$WEBROOT/gaokao" -type f | wc -l)，体积 $(du -sh "$WEBROOT/gaokao" | cut -f1)"

log "3/5 解压后端 -> $APPDIR"
mkdir -p "$APPDIR"
unzip -oq "$APP_ZIP" -d "$APPDIR"
chown -R www:www "$APPDIR"
find "$APPDIR" -type f -exec chmod 640 {} +

if [ ! -f "$APPDIR/.env" ]; then
  if [ -f "$APPDIR/.env.example" ]; then
    cp "$APPDIR/.env.example" "$APPDIR/.env"
    log "    已生成 .env 模板 -> 填入 key 后执行：chown www:www $APPDIR/.env && chmod 600 $APPDIR/.env"
  fi
else
  log "    .env 已存在，保留原样（key 不会被部署包覆盖）"
fi
if [ -f "$APPDIR/.env" ]; then
  chown www:www "$APPDIR/.env"
  chmod 600 "$APPDIR/.env"
fi

log "4/5 安装 systemd 单元 gaokao.service"
cp "$APPDIR/gaokao.service" /etc/systemd/system/gaokao.service
systemctl daemon-reload
systemctl enable gaokao.service >/dev/null
systemctl restart gaokao.service
sleep 2

if ! systemctl is-active --quiet gaokao.service; then
  log "    服务没起来，日志如下："
  journalctl -u gaokao.service -n 30 --no-pager || true
  die "gaokao.service 启动失败"
fi
log "    gaokao.service 已运行"

log "5/5 探活"
for i in $(seq 1 15); do
  if curl -fsS http://127.0.0.1:8787/api/health >/tmp/gaokao-health.json 2>/dev/null; then
    log "    /api/health OK: $(cat /tmp/gaokao-health.json)"
    break
  fi
  sleep 1
  if [ "$i" = 15 ]; then die "探活超时，检查 journalctl -u gaokao.service"; fi
done

log "完成。Nginx 需要粘的那一段（三段全要）："
echo "------------------------------------------------------------"
sed -n '/^    # API 反代/,/^    }$/p'        "$APPDIR/nginx-gaokao.conf"
sed -n '/^    # 应用静态资源/,/^    }$/p'   "$APPDIR/nginx-gaokao.conf"
sed -n '/^    # 入口短链/,/^    }$/p'      "$APPDIR/nginx-gaokao.conf"
echo "------------------------------------------------------------"
echo "粘贴位置：codebn.cn 的 nginx 配置里，现有 'location / {' 之前。"
echo "粘完执行：nginx -t && nginx -s reload"
echo "官网导航：在「教学」下拉加一条 高考志愿 -> https://codebn.cn/gaokao/（见 DEPLOY 文档）"

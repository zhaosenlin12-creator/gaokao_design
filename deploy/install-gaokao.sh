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

STATIC_BAK="$BACKUP/gaokao-static-$TS.tar.gz"
APP_BAK="$BACKUP/gaokao-app-$TS.tar.gz"
RESTORE_NEEDED=0

rollback() {
  [ "$RESTORE_NEEDED" = "1" ] || return 0
  printf '\033[1;33m[gaokao] 部署失败，自动回滚到部署前状态...\033[0m\n'
  systemctl stop gaokao.service >/dev/null 2>&1 || true
  if [ -f "$STATIC_BAK" ]; then
    rm -rf "$WEBROOT/gaokao"
    tar -xzf "$STATIC_BAK" -C "$WEBROOT" && printf '  静态已还原\n'
  fi
  if [ -f "$APP_BAK" ]; then
    rm -rf "$APPDIR"
    tar -xzf "$APP_BAK" -C "$(dirname "$APPDIR")" && printf '  后端已还原\n'
  fi
  systemctl start gaokao.service >/dev/null 2>&1 || true
}
trap 'rc=$?; if [ "$rc" -ne 0 ]; then rollback; fi' EXIT

[ "$(id -u)" -eq 0 ] || die "需要 root 权限，请用 sudo 或 root 运行"
[ -n "$STATIC_ZIP" ] || die "用法: bash install-gaokao.sh <static.zip> <app.zip>"
[ -n "$APP_ZIP" ] || die "用法: bash install-gaokao.sh <static.zip> <app.zip>"
[ -f "$STATIC_ZIP" ] || die "找不到 $STATIC_ZIP"
[ -f "$APP_ZIP" ] || die "找不到 $APP_ZIP"
[ -d "$WEBROOT" ] || die "站点目录不存在: $WEBROOT（这是 codebn.cn 的站点根目录吗？）"

log "0/5 校验部署包"
for z in "$STATIC_ZIP" "$APP_ZIP"; do
  printf '    %s  %s\n' "$(sha256sum "$z" | cut -d' ' -f1)" "$(basename "$z")"
done
unzip -l "$STATIC_ZIP" | grep -q " index.html\$" || die "静态包里没有 index.html，包不对"
unzip -l "$APP_ZIP" | grep -q " backend.py\$" || die "后端包里没有 backend.py，包不对"
# 服务器上常同时有 3.6（/usr/bin/python3）和 3.10（宝塔 Python 管理器）。
# 自动挑一个 >=3.6 且版本最高的，并把绝对路径写进 systemd 单元。
find_best_python() {
  local c v best="" bestv=0
  local cands="/usr/local/bin/python3.13 /usr/local/bin/python3.12 /usr/local/bin/python3.11
    /usr/local/bin/python3.10 /usr/local/bin/python3.9 /usr/local/bin/python3.8 /usr/local/bin/python3.7
    /usr/bin/python3.13 /usr/bin/python3.12 /usr/bin/python3.11 /usr/bin/python3.10
    /usr/bin/python3.9 /usr/bin/python3.8 /usr/bin/python3.7 /usr/bin/python3
    /www/server/panel/pyenv/bin/python3
    $(ls -1d /www/server/python_manager/versions/*/bin/python3 2>/dev/null || true)"
  for c in $cands; do
    [ -x "$c" ] || continue
    v=$("$c" -c 'import sys;print("%d%02d%02d"%sys.version_info[:3])' 2>/dev/null) || continue
    [ -n "$v" ] || continue
    if [ "$v" -ge 30600 ] && [ "$v" -gt "$bestv" ]; then best="$c"; bestv="$v"; fi
  done
  echo "$best"
}

PYTHON=${PYTHON:-$(find_best_python)}
[ -n "$PYTHON" ] || die "没找到 Python 3.6+（可用 PYTHON=/path/to/python3.x 手动指定）"
PYV=$("$PYTHON" -c 'import sys;print("%d.%d.%d"%sys.version_info[:3])' 2>/dev/null || echo "?")
log "    python 解释器 $PYTHON ($PYV)"

log "1/5 备份现有部署"
mkdir -p "$BACKUP"
if [ -d "$WEBROOT/gaokao" ]; then
  tar -czf "$STATIC_BAK" -C "$WEBROOT" gaokao
  log "    静态已备份 -> $STATIC_BAK"
fi
if [ -d "$APPDIR" ]; then
  tar -czf "$APP_BAK" -C "$(dirname "$APPDIR")" "$(basename "$APPDIR")"
  log "    后端已备份 -> $APP_BAK"
fi

log "2/5 解压静态资源 -> $WEBROOT/gaokao"
RESTORE_NEEDED=1
[ -n "$WEBROOT" ] && [ "$WEBROOT" != "/" ] || die "WEBROOT 异常，拒绝操作"
rm -rf "$WEBROOT/gaokao"          # 整体替换，升级时不留上一版孤儿文件；失败由 trap 回滚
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

# 把要用的解释器绝对路径写进单元文件（模板里默认是 /usr/bin/python3）
sed -i "s#^ExecStart=.*#ExecStart=$PYTHON /www/wwwroot/gaokao-app/backend.py#" "$APPDIR/gaokao.service"
grep -q "^ExecStart=$PYTHON /www/wwwroot/gaokao-app/backend.py$" "$APPDIR/gaokao.service" \
  || die "写入 systemd 单元失败"
log "    systemd 将使用 $PYTHON"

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
RESTORE_NEEDED=0   # 探活通过，取消自动回滚

log "完成。Nginx 需要粘的那一段（三段全要）："
echo "------------------------------------------------------------"
NGX="$APPDIR/nginx-gaokao.conf"
if [ -f "$NGX" ]; then
  sed -n '/^    # API 反代/,/^    }$/p'        "$NGX"
  sed -n '/^    # 应用静态资源/,/^    }$/p'   "$NGX"
  sed -n '/^    # 入口短链/,/^    }$/p'      "$NGX"
else
  echo "（未找到 $NGX，请从部署包里的 nginx-gaokao.conf 取）"
fi
echo "------------------------------------------------------------"
echo "粘贴位置：codebn.cn 的 nginx 配置里，现有 'location / {' 之前。"
echo "粘完执行：nginx -t && nginx -s reload"
echo "官网导航：在「教学」下拉加一条 高考志愿 -> https://codebn.cn/gaokao/（见 DEPLOY 文档）"

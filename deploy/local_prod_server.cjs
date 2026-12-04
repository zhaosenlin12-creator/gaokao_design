// 本地「生产拓扑」模拟器：按线上 nginx 的规则跑，用于发版前验收。
//
//   /gaokao/            静态直出（*.html no-cache；静态资源 30 天 immutable）
//   /gaokao/api/*       反代到 127.0.0.1:8787，并补 X-Forwarded-Proto: https
//
// 与真实 nginx 的差异只有一处：这里强制带 https 的 X-Forwarded-Proto，
// 用来验证后端在 HTTPS 下发的 cookie 带 Secure（线上真实情况）。

const http = require('http');
const fs = require('fs');
const path = require('path');

const ROOT = process.argv[2] || 'C:/kaifa_teacher/leqixiang-website/_gaokao_stage/gaokao';
const PORT = parseInt(process.argv[3] || '8799', 10);
const BACKEND = { host: '127.0.0.1', port: 8787 };

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.geojson': 'application/json; charset=utf-8',
  '.webp': 'image/webp',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.mp3': 'audio/mpeg',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
};
const IMMUTABLE = /\.(css|mjs|png|jpg|jpeg|gif|webp|avif|svg|ico|woff|woff2|ttf|mp4|webm|mp3)$/i;

function proxy(req, res) {
  const targetPath = req.url.replace(/^\/gaokao\/api/, '/api');
  const opts = {
    host: BACKEND.host,
    port: BACKEND.port,
    path: targetPath,
    method: req.method,
    headers: Object.assign({}, req.headers, {
      'x-forwarded-proto': 'https',
      'x-forwarded-host': req.headers.host,
    }),
  };
  const p = http.request(opts, (up) => {
    res.writeHead(up.statusCode, up.headers);
    up.pipe(res);
  });
  p.on('error', (e) => {
    res.writeHead(502, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ error: 'backend unreachable: ' + e.message }));
  });
  req.pipe(p);
}

const server = http.createServer((req, res) => {
  if (req.url.startsWith('/gaokao/api/')) return proxy(req, res);

  let rel = decodeURIComponent(req.url.split('?')[0]);
  if (rel === '/gaokao') {
    res.writeHead(301, { Location: '/gaokao/' });
    return res.end();
  }
  if (!rel.startsWith('/gaokao/')) {
    res.writeHead(404);
    return res.end('outside /gaokao/');
  }
  rel = rel.slice('/gaokao/'.length);
  if (rel === '') rel = 'index.html';

  const file = path.resolve(ROOT, rel);
  if (!file.startsWith(path.resolve(ROOT))) {
    res.writeHead(403);
    return res.end('forbidden');
  }
  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) {
      res.writeHead(404, { 'Content-Type': 'text/plain' });
      return res.end('not found: ' + rel);
    }
    const ext = path.extname(file).toLowerCase();
    const headers = {
      'Content-Type': MIME[ext] || 'application/octet-stream',
      'Content-Length': st.size,
    };
    if (ext === '.html') {
      headers['Cache-Control'] = 'no-cache, max-age=0, must-revalidate';
    } else if (IMMUTABLE.test(file)) {
      headers['Cache-Control'] = 'public, max-age=2592000, immutable';
    }
    res.writeHead(200, headers);
    fs.createReadStream(file).pipe(res);
  });
});

server.listen(PORT, '127.0.0.1', () => {
  console.log('[prod-sim] http://127.0.0.1:' + PORT + '/gaokao/  root=' + ROOT);
});

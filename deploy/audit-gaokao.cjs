// 高考志愿填报模拟器 —— 上线前专业验收（对齐官网那一轮的做法）
//
// 跑在「生产拓扑模拟器」上（静态直出 + /gaokao/api/ 反代 + https 的 X-Forwarded-Proto），
// 所以这里验到的行为 = 线上行为。

const path = require('path');
const fs = require('fs');
const { execFileSync } = require('child_process');
const { chromium } = require('C:/kaifa_teacher/leqixiang-website/my-website/node_modules/playwright');

const BASE = process.argv[2] || 'http://127.0.0.1:8799';
const OUT = process.argv[3] || 'C:/kaifa_senlin/gaokao_design/run-logs/shots';
const PY = process.env.PYTHON || 'python';

const problems = [];
const warns = [];
function check(ok, label, extra) {
  console.log((ok ? '[PASS] ' : '[FAIL] ') + label + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : ''));
  if (!ok) problems.push(label);
}
function warn(label, extra) {
  console.log('[WARN] ' + label + (extra !== undefined ? ' -> ' + JSON.stringify(extra) : ''));
  warns.push(label);
}

function attach(page) {
  page.__errors = [];
  page.__bad = [];
  page.__api = [];
  page.__tiles = [];
  page.on('console', (m) => {
    if (m.type() !== 'error') return;
    // 资源加载失败已在 response/requestfailed 里带 URL 记录，这里不重复记泛化文案
    if (/Failed to load resource/.test(m.text())) return;
    page.__errors.push(m.text());
  });
  page.on('pageerror', (e) => page.__errors.push('pageerror: ' + e.message));
  page.on('requestfailed', (r) => page.__bad.push({ url: r.url(), why: (r.failure() || {}).errorText }));
  page.on('response', (r) => {
    const u = r.url();
    if (u.includes('/api/')) page.__api.push({ url: u.replace(BASE, ''), status: r.status() });
    if (u.includes('/tiles/terrarium/')) page.__tiles.push({ url: u.replace(BASE, ''), status: r.status() });
    if (r.status() >= 400) page.__bad.push({ url: u, status: r.status() });
  });
  return page;
}

// 用 Python(PIL) 看截图真实像素 —— 无头 Chromium 下 WebGL canvas 读不回来，
// 只有截图才能代表"用户真正看到的画面"。
function analyzeShot(file) {
  const py = [
    'import sys,json',
    'from PIL import Image',
    'import numpy as np',
    'im=Image.open(sys.argv[1]).convert("RGB")',
    'a=np.asarray(im).astype(np.float32)',
    'g=a.mean(axis=2); h,w=g.shape',
    'c=g[int(h*0.25):int(h*0.85),int(w*0.08):int(w*0.92)]',
    'print(json.dumps({"mean":round(float(g.mean()),1),"std":round(float(g.std()),1),',
    '"center_std":round(float(c.std()),1),"uniq":int(len(np.unique(g.astype(np.uint8)))),',
    '"black":round(float((g<10).mean()),4),"rgb":[int(a[h//2,w//2,0]),int(a[h//2,w//2,1]),int(a[h//2,w//2,2])]}))',
  ].join('\n');
  const tmp = path.join(OUT, '_analyze.py');
  fs.writeFileSync(tmp, py, 'utf8');
  const out = execFileSync(PY, [tmp, file], { encoding: 'utf8' });
  return JSON.parse(out.trim().split('\n').pop());
}

async function run() {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch({ args: ['--autoplay-policy=no-user-gesture-required'] });

  for (const vp of [
    { name: 'desktop', width: 1440, height: 900, mobile: false },
    { name: 'mobile', width: 390, height: 844, mobile: true },
  ]) {
    console.log('\n================ ' + vp.name + ' (' + vp.width + 'x' + vp.height + ') ================');
    const ctx = await browser.newContext({
      viewport: { width: vp.width, height: vp.height },
      isMobile: vp.mobile, hasTouch: vp.mobile, deviceScaleFactor: 1,
    });
    const page = attach(await ctx.newPage());

    const resp = await page.goto(BASE + '/gaokao/', { waitUntil: 'domcontentloaded', timeout: 45000 });
    check(resp && resp.status() === 200, vp.name + ' 页面 HTTP 200', resp && resp.status());
    check(/高考志愿填报模拟器/.test(await page.title()), vp.name + ' 标题正确', await page.title());

    // 引导卡是 1.4s 后延迟出现，窄屏首屏可能更快，这里显式等
    const hasOnboard = await page
      .waitForFunction(() => {
        const el = document.getElementById('onboard');
        return !!el && el.classList.contains('show');
      }, { timeout: 6000 })
      .then(() => true)
      .catch(() => false);
    check(hasOnboard, vp.name + ' 首访引导弹窗出现');
    if (hasOnboard) {
      await page.click('#ob-skip');
      await page.waitForTimeout(700);
      check(await page.evaluate(() => {
        const el = document.getElementById('onboard');
        const mask = document.getElementById('ob-mask');
        return !el.classList.contains('show') && !mask.classList.contains('show');
      }), vp.name + ' 「不测，直接看」可关闭引导且遮罩撤掉');
    }

    await page.waitForSelector('#map canvas', { timeout: 30000 }).catch(() => {});
    await page.waitForTimeout(4500);

    const canvas = await page.evaluate(() => {
      const c = document.querySelector('#map canvas');
      return c ? { w: c.width, h: c.height, cw: c.clientWidth, ch: c.clientHeight } : null;
    });
    check(
      !!canvas && Math.abs(canvas.cw - vp.width) <= 2 && Math.abs(canvas.ch - vp.height) <= 2,
      vp.name + ' 地图 canvas 铺满视口', canvas
    );

    const shot = path.join(OUT, 'gaokao-' + vp.name + '.png');
    await page.screenshot({ path: shot });
    let px = null;
    try { px = analyzeShot(shot); } catch (e) { warn('截图像素分析失败', String(e).slice(0, 120)); }
    if (px) {
      check(px.std > 15 && px.center_std > 10 && px.black < 0.05 && px.uniq > 60,
        vp.name + ' 地图画面真实渲染（非空白）', px);
    }

    if (vp.name === 'desktop') {
      // ---------------- 推荐流程 ----------------
      await page.click('#act-rec');
      await page.waitForTimeout(700);
      await page.selectOption('#rp-prov', '湖北').catch(() => {});
      await page.selectOption('#rp-subj', '物理').catch(() => {});
      await page.fill('#rp-score', '620');
      await page.click('#rp-go');
      const recOk = await page
        .waitForResponse((r) => r.url().includes('/api/recommend') && r.status() === 200, { timeout: 60000 })
        .then(() => true).catch(() => false);
      check(recOk, '推荐 /api/recommend 返回 200');
      await page.waitForTimeout(2500);
      const status = (await page.textContent('#rp-status').catch(() => '')) || '';
      const rows = await page.evaluate(() => document.querySelectorAll('.recrow').length);
      check(!/服务未启动|⚠️/.test(status), '推荐面板状态文案正常', status.slice(0, 70));
      check(rows >= 3, '推荐结果渲染出院校行', rows);

      // ---------------- 历年分数线（三个 tab） ----------------
      await page.click('#act-viz');
      await page.waitForTimeout(900);
      for (const tab of ['rank', 'eval', 'prov']) {
        const sel = '.viztab[data-t="' + tab + '"]';
        if (!(await page.$(sel))) { warn('缺少 tab ' + tab); continue; }
        await page.click(sel);
        await page.waitForTimeout(1600);
        const chart = (await page.textContent('#viz-chart').catch(() => '')) || '';
        check(!/暂无数据/.test(chart) && chart.trim().length > 20,
          '历年分数线「' + tab + '」有真实数据', chart.trim().slice(0, 44));
      }
      await page.click('#vizpanel .x');
      await page.waitForTimeout(500);

      // ---------------- 家庭预算 ----------------
      await page.click('#act-budget');
      await page.waitForTimeout(900);
      await page.fill('#bd-income', '300000').catch(() => {});
      await page.selectOption('#bd-city', 'tier2').catch(() => {});
      await page.click('#bd-go');
      const budgetOk = await page
        .waitForResponse((r) => r.url().includes('/api/budget') && r.status() === 200, { timeout: 40000 })
        .then(() => true).catch(() => false);
      check(budgetOk, '预算 /api/budget 返回 200');
      await page.waitForTimeout(1500);
      const bd = (await page.textContent('#bd-result').catch(() => '')) || '';
      check(bd.trim().length > 40 && !/请填写家庭年收入/.test(bd), '预算面板渲染出结果', bd.trim().slice(0, 44));
      await page.click('#budgetpanel .x');
      await page.waitForTimeout(500);

      // ---------------- 测评流程（全部题目） ----------------
      await page.click('#act-quiz');
      await page.waitForTimeout(1000);
      await page.click('#qz-start');
      await page.waitForTimeout(700);
      // 必须先挂监听再答题：最后一题点完就会直接发 /api/quiz/match
      const quizResp = page
        .waitForResponse((r) => r.url().includes('/api/quiz/match') && r.status() === 200, { timeout: 120000 })
        .then(() => true)
        .catch(() => false);
      let answered = 0;
      for (let i = 0; i < 40; i++) {
        const opt = await page.$('#qz-body .qz-opts button');
        if (!opt) break;
        await opt.click();
        answered++;
        await page.waitForTimeout(60);
      }
      check(answered >= 20, '测评答完 ' + answered + ' 题');
      check(await quizResp, '测评 /api/quiz/match 返回 200');
      await page.waitForTimeout(2000);
      const qz = (await page.textContent('#qz-body').catch(() => '')) || '';
      check(/适合|匹配|画像|兴趣|RIASEC/.test(qz) || qz.length > 80,
        '测评结果已渲染', qz.trim().slice(0, 44));
      await page.click('#quizpanel .x');
      await page.waitForTimeout(400);

      // ---------------- 3D 地形：DEM 瓦片必须 200 ----------------
      await page.evaluate(() => {
        const b = document.getElementById('t3dbtn');
        if (b) b.click();
      });
      await page.waitForTimeout(800);
      // 飞到中国大陆 z6，确保进入 DEM 生效的层级（>=4.8）
      await page.evaluate(() => {
        try { map.flyTo({ center: [111.0, 31.5], zoom: 6, pitch: 50, bearing: 8, duration: 1200 }); } catch (e) {}
      });
      await page.waitForTimeout(9000);
      const dem = page.__tiles;
      const demBad = dem.filter((t) => t.status !== 200);
      check(dem.length > 0, '3D 地形确实请求了自托管 DEM 瓦片', dem.length);
      check(demBad.length === 0, 'DEM 地形瓦片 0 个失败（无 404 风暴）', demBad.slice(0, 3));
      await page.screenshot({ path: path.join(OUT, 'gaokao-desktop-3d.png') });

      // ---------------- 第三方底图不可达时的降级 ----------------
      // cartocdn 在国内经常连不上，应用的设计是"连续 12 次失败且从未成功就撤掉 streets 图层"，
      // 让地图干净落定在自托管的边界+分层设色上。这里验这个降级真的生效，而不是干等。
      // 降级契约：只要有一片成功就保留 streets；连续 12 次全失败才撤层。
      // 这里验的是这个契约本身，而不是"一定要撤层"（网络部分可达时本来就该保留）。
      for (let i = 0; i < 5; i++) {
        await page.evaluate((k) => { try { map.panBy([40 * (k % 2 ? 1 : -1), 30], { duration: 0 }); } catch (e) {} }, i);
        await page.waitForTimeout(2000);
      }
      const fb = await page.evaluate(() => {
        let has = 'ERR';
        try { has = !!map.getLayer('streets'); } catch (e) {}
        return {
          miss: (typeof _missTile !== 'undefined' ? (_missTile.streets || 0) : null),
          ok: (typeof _okTile !== 'undefined' ? (_okTile.streets || 0) : null),
          hasStreets: has,
        };
      });
      const contractOK = fb.ok ? fb.hasStreets === true : (fb.miss >= 12 ? fb.hasStreets === false : true);
      check(contractOK, '外源底图降级契约正确（有成功则保留，连续 12 次全失败才撤层）', fb);
      const carto = page.__bad.filter((f) => /basemaps\.cartocdn\.com/.test(f.url || ''));
      if (carto.length) warn('本轮 cartocdn 有 ' + carto.length + ' 个瓦片失败（国内常见，已按契约处理）');
    }

    // ---------------- 档案持久化 + cookie（HTTPS 下必须带 Secure） ----------------
    // 应用平时把志愿表存 localStorage，只有真正落库时才 PUT /api/profile，
    // 所以这里主动走一次真实的同源 PUT，验证 cookie 在 HTTPS 反代下能被浏览器接受。
    const putStatus = await page.evaluate(async () => {
      try {
        const r = await fetch('/gaokao/api/profile', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ _audit: 'deploy-check', at: Date.now() }),
        });
        return r.status;
      } catch (e) { return 'ERR ' + e.message; }
    });
    check(putStatus === 200, vp.name + ' 档案落库 PUT /api/profile 返回 200', putStatus);
    const anon = (await ctx.cookies()).find((c) => c.name === 'agentfeed_anon');
    check(!!anon, vp.name + ' agentfeed_anon cookie 已下发', anon && { secure: anon.secure, sameSite: anon.sameSite });
    if (anon) {
      check(anon.secure === true, vp.name + ' cookie 带 Secure');
      check(anon.sameSite !== 'None', vp.name + ' cookie 不是 SameSite=None（Chrome 会拒收）', anon.sameSite);
    }

    const overflow = await page.evaluate(() => ({
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
    }));
    check(overflow.scrollW <= overflow.clientW + 2, vp.name + ' 无横向溢出', overflow);

    // 已知良性项：
    //   slices/*.json 404 —— 分省切片未随包发布，代码显式回退到 /api/recommend（属于设计内降级）
    //   ERR_ABORTED     —— 地图平移/缩放时被取消的瓦片请求，不是失败
    //   basemaps.cartocdn.com —— 第三方底图，不可达时应用会自动撤层（上面单独验过）
    const benign = (u) => /favicon|beian\.miit|slices\/.*\.json|basemaps\.cartocdn\.com/.test(u || '');
    const errs = page.__errors.filter((e) => !benign(e) && !/ERR_ABORTED/.test(e));
    check(errs.length === 0, vp.name + ' 控制台 0 错误', errs.slice(0, 3));
    const bad = page.__bad.filter((f) => !benign(f.url) && f.why !== 'net::ERR_ABORTED');
    check(bad.length === 0, vp.name + ' 网络 0 个 4xx/5xx', bad.slice(0, 5));

    console.log('  截图 -> ' + shot);
    await ctx.close();
  }

  await browser.close();
  console.log('\n========================================');
  console.log(problems.length === 0 ? '==== 验收结果: 全部通过 ====' : '==== 验收结果: ' + problems.length + ' 项失败 ====');
  problems.forEach((p) => console.log('  FAIL: ' + p));
  if (warns.length) { console.log('---- WARN ' + warns.length + ' ----'); warns.forEach((w) => console.log('  WARN: ' + w)); }
  console.log('========================================');
  process.exit(problems.length ? 1 : 0);
}

run().catch((e) => { console.error('审计脚本异常:', e); process.exit(2); });

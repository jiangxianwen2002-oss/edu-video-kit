// Capture a deterministic web page to MP4, frame by frame.
// The page must set window.READY = true when loaded and expose window.seek(t) (may return a Promise).
// usage: node capture.mjs PROJECT_DIR [--page index.html] [--fps 30] [--dur 12] [--size 1920x1080]
//                         [--out out/video.mp4] [--start 0] [--frames N] [--selector canvas] [--jpeg]
// Uses Playwright if installed, otherwise Puppeteer. Needs ffmpeg on PATH.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawn } from 'node:child_process';

const argv = process.argv.slice(2);
const dir = path.resolve(argv[0] || '.');
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i < 0 ? d : (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true); };
const page_ = opt('page', 'index.html'), fps = +opt('fps', 30), [W, H] = String(opt('size', '1920x1080')).split('x').map(Number);
const out = path.resolve(dir, opt('out', 'out/video.mp4')), sel = opt('selector', null), jpeg = !!opt('jpeg', false);

const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.svg': 'image/svg+xml',
  '.ttf': 'font/ttf', '.otf': 'font/otf', '.woff': 'font/woff', '.woff2': 'font/woff2', '.wasm': 'application/wasm' };
// 任务目录里没有的 fonts/<文件>，从本 skill 的 assets/fonts/ 拿：字体不用复制进每条片
const FONTS = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../assets/fonts');
const server = http.createServer((req, res) => {
  const rel = decodeURIComponent(req.url.split('?')[0]);
  let p = path.join(dir, rel);
  if (!fs.existsSync(p) && /^\/fonts\/[^/]+$/.test(rel)) p = path.join(FONTS, path.basename(rel));
  if (!(p.startsWith(dir) || p.startsWith(FONTS)) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': types[path.extname(p).toLowerCase()] || 'application/octet-stream' });
  fs.createReadStream(p).pipe(res);
});
// 配音的时间表交给页面：window.TIMELINE（原样）、window.LINE.<句id>（start/end/show）、window.DUR。动画按句取时间，不用写死秒数，重配音后自动对上
const tlFile = path.join(dir, 'build/timeline.json');
const TL_INIT = fs.existsSync(tlFile) ? `(() => { const t = ${fs.readFileSync(tlFile, 'utf8')}; window.TIMELINE = t; window.LINE = Object.fromEntries(t.lines.map(l => [l.id, l])); window.DUR = t.dur; })();` : '';
await new Promise(r => server.listen(0, '127.0.0.1', r));
const url = `http://127.0.0.1:${server.address().port}/${page_}`;

// Import from the project folder first, so a local node_modules is found.
const { createRequire } = await import('node:module');
const req = createRequire(path.join(dir, 'package.json'));
const load = async name => { try { return req(name); } catch { return import(name); } };
// 本项目改动：优先用真显卡（macOS Metal / Windows D3D11 / Linux 系统默认），比软件模拟快约 5 倍；
// 启动失败或页面里显卡不可用时，退回官方原设置（SwiftShader 软件模拟）。
const softArgs = ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'];
const gpuArgs = { darwin: ['--use-gl=angle', '--use-angle=metal', '--ignore-gpu-blocklist'],
  win32: ['--use-gl=angle', '--use-angle=d3d11', '--ignore-gpu-blocklist'] }[process.platform] || ['--ignore-gpu-blocklist'];
// 先用 playwright 自带的 Chromium；没装就用电脑上已有的 Chrome、Edge（不用另外下载浏览器）
async function launchBrowser(chromium, opts = {}) {
  let err;
  for (const channel of [undefined, 'chrome', 'msedge']) {
    try { return await chromium.launch({ ...opts, ...(channel && { channel }) }); } catch (e) { err = err || e; }
  }
  throw err;
}
// 页面脚本一出错，再给 3 秒，还没就绪就立刻停下报错（不白等到超时）；要在打开页面之前装上
function failFast(page) {
  let quit, done = false; const broke = new Promise((_, rej) => { quit = rej; }); broke.catch(() => {});
  page.on('pageerror', (e) => setTimeout(() => { if (!done) quit(new Error('页面脚本出错，没能就绪（window.READY）：' + e)); }, 3000));
  return { broke, ready() { done = true; } };
}
async function waitReady(page, timeout, ff) {
  try { await Promise.race([page.waitForFunction(() => window.READY === true && typeof window.seek === 'function', null, { timeout }), ff.broke]); }
  finally { ff.ready(); }
}
let browser, page, lib;
try { lib = await load('playwright'); } catch { lib = null; }
async function open(args) {
  if (lib) {
    browser = await launchBrowser(lib.chromium, { args });   // launch errors (missing system libs) surface here
    page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
  } else {
    const puppeteer = (await load('puppeteer')).default;      // throws if neither is installed
    browser = await puppeteer.launch({ args });
    page = await browser.newPage(); await page.setViewport({ width: W, height: H, deviceScaleFactor: 1 });
  }
  return page.evaluate(() => { const g = document.createElement('canvas').getContext('webgl'); return !!g; });
}
let gpuOk = false;
try { gpuOk = await open(gpuArgs); } catch { gpuOk = false; }
if (!gpuOk) { try { await browser?.close(); } catch {} await open(softArgs); console.error('显卡不可用，改用软件渲染（较慢）'); }
const errors = [];
page.on('pageerror', e => errors.push(String(e)));
const watch = failFast(page);
page.on('console', m => { if (m.type() === 'error' && !(m.text().startsWith('Failed to load resource') && (m.location().url || '').endsWith('/favicon.ico'))) errors.push(m.text()); });   // 系统 Chrome 会自己去要网页图标，404 不算页面出错
if (TL_INIT) await (page.addInitScript ? page.addInitScript({ content: TL_INIT }) : page.evaluateOnNewDocument(TL_INIT));
await page.goto(url);
await waitReady(page, 120000, watch);
const dur = +opt('dur', 0) || await page.evaluate(() => window.DUR || 0);
if (!dur) throw new Error('give --dur or set window.DUR');
const start = +opt('start', 0), total = +opt('frames', 0) || Math.round(dur * fps) - start;

fs.mkdirSync(path.dirname(out), { recursive: true });
const ff = spawn('ffmpeg', ['-v', 'error', '-y', '-f', 'image2pipe', '-framerate', String(fps), '-i', '-',
  '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '18', '-preset', 'medium', '-movflags', '+faststart', '-an', out],
  { stdio: ['pipe', 'inherit', 'inherit'] });
const target = sel ? await page.$(sel) : page;
const t0 = Date.now();
for (let i = start; i < start + total; i++) {
  await page.evaluate(async t => { await window.seek(t); }, i / fps);
  const buf = await target.screenshot(jpeg ? { type: 'jpeg', quality: 95 } : { type: 'png' });
  if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
  if (errors.length) { console.error('page error at frame', i, errors); break; }
  if ((i - start) % fps === 0) process.stdout.write(`\rframe ${i - start + 1}/${total}  ${((Date.now() - t0) / (i - start + 1)).toFixed(0)} ms/frame`);
}
ff.stdin.end();
await new Promise(r => ff.on('close', r));
await browser.close(); server.close();
console.log(`\nwrote ${out}`);
if (errors.length) process.exit(1);

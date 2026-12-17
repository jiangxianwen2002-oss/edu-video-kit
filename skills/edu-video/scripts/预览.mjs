// 在指定秒数截预览图：打开任务目录里的页面，等 window.READY，调用 window.seek(t)，存 PNG。
// 用法：node 预览.mjs <任务目录> --size 1080x1920 --at 2,9.5,21 [--page index.html] [--outdir preview]
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const argv = process.argv.slice(2);
const dir = path.resolve(argv[0] || '.');
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i < 0 ? d : argv[i + 1]; };
const [W, H] = String(opt('size', '1920x1080')).split('x').map(Number);
const times = String(opt('at', '1')).split(',').map(Number);
const outdir = path.resolve(dir, opt('outdir', 'preview')), pageFile = opt('page', 'index.html');
fs.mkdirSync(outdir, { recursive: true });

const types = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml', '.ttf': 'font/ttf', '.otf': 'font/otf', '.woff2': 'font/woff2' };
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
await new Promise((r) => server.listen(0, '127.0.0.1', r));
const { chromium } = await import('playwright');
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
const browser = await launchBrowser(chromium);
const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: 1 });
const errors = [];
page.on('pageerror', (e) => errors.push(String(e)));
const watch = failFast(page);
if (TL_INIT) await page.addInitScript({ content: TL_INIT });
await page.goto(`http://127.0.0.1:${server.address().port}/${pageFile}`);
await waitReady(page, 60000, watch);
for (const t of times) {
  await page.evaluate(async (x) => { await window.seek(x); }, t);
  const f = path.join(outdir, `t${t.toFixed(2)}s.png`);
  await page.screenshot({ path: f });
  console.log(f);
}
if (errors.length) console.log('页面报错：\n' + errors.join('\n'));
await browser.close(); server.close();

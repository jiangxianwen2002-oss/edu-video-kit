// 把整片分成几段同时用 capture.mjs 渲染（jpeg 截帧），再无损拼接成一个 MP4。
// 用法：node 渲染.mjs <任务目录> --size 1080x1920 --fps 30 --dur 40 --out out/picture.mp4 [--parts 4]
// 每段由一个独立浏览器渲染，全部渲完才返回。
import fs from 'node:fs';
import path from 'node:path';
import { spawn, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const argv = process.argv.slice(2);
const dir = path.resolve(argv[0] || '.');
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i < 0 ? d : argv[i + 1]; };
const size = opt('size', '1920x1080'), fps = +opt('fps', 30), parts = +opt('parts', 4);
const out = path.resolve(dir, opt('out', 'out/picture.mp4'));
const cap = path.join(path.dirname(fileURLToPath(import.meta.url)), 'capture.mjs');

const dur = +opt('dur', 0);
if (!dur) throw new Error('请给 --dur 总时长（秒）');
const total = Math.round(dur * fps), per = Math.ceil(total / parts);
const tmp = path.join(path.dirname(out), '.分段'); fs.mkdirSync(tmp, { recursive: true });

const t0 = Date.now();
const jobs = [];
for (let i = 0; i * per < total; i++) {
  const n = Math.min(per, total - i * per), f = path.join(tmp, `段${i}.mp4`);
  jobs.push(new Promise((ok, bad) => {
    const p = spawn('node', [cap, dir, '--size', size, '--fps', String(fps), '--dur', String(dur), '--start', String(i * per), '--frames', String(n), '--jpeg', '--out', f], { stdio: ['ignore', 'ignore', 'pipe'] });
    let err = ''; p.stderr.on('data', (d) => (err += d));
    p.on('close', (c) => (c === 0 ? ok(f) : bad(new Error(`第 ${i} 段失败：${err.slice(-500)}`))));
  }));
}
const files = await Promise.all(jobs);
fs.writeFileSync(path.join(tmp, '列表.txt'), files.map((f) => `file '${f}'`).join('\n'));
const r = spawnSync('ffmpeg', ['-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', path.join(tmp, '列表.txt'), '-c', 'copy', out]);
if (r.status) throw new Error('拼接失败：' + r.stderr);
fs.rmSync(tmp, { recursive: true, force: true });
fs.writeFileSync(out + '.json', JSON.stringify({ 由: 'edu-video/渲染.mjs', 帧: total, 段: files.length }));   // 交付前的检查靠它认出是本 skill 渲染的
console.log(`wrote ${out}（${total} 帧，${files.length} 段，${((Date.now() - t0) / 1000).toFixed(1)} 秒）`);

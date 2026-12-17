// 按外观设定画导师的 8 张底图：嘴 4 种（闭、半张、张开、圆）× 眼睛 2 种（睁、闭），用 DiceBear 的 Micah 画风（作者 Micah Lanier，CC BY 4.0，要署名）。
// 用法：node 形象.mjs <外观.json> <输出目录> <边长px>   → 输出 m0_e0.png … m3_e1.png
// Micah 自带的嘴里能说话的只有闭（smile）、张开（laughing）、圆（surprised），半张借用张开那张。
import { createAvatar } from '@dicebear/core';
import * as micah from '@dicebear/micah';
import { chromium } from 'playwright';
import { readFileSync } from 'fs';
import path from 'path';
const [lookFile, out, size] = process.argv.slice(2);
const L = JSON.parse(readFileSync(lookFile, 'utf8'));
const hex = v => String(v).replace('#', '');
const P = micah.schema.properties;
const base = { seed: 'teacher', size: +size, backgroundColor: [hex(L['背景'] || 'ffe7a3')], hairColor: ['2c1b18'], baseColor: ['f9c9b6'], shirt: ['collared'], shirtColor: ['5199e4'],
  eyebrows: ['up'], nose: ['curve'], ears: ['attached'], glassesColor: ['262e33'], earringsProbability: 0, facialHairProbability: 0, glassesProbability: 0, hair: ['fonze'] };
const ok = (k, v) => { const it = P[k]?.items; return !it || (it.enum ? it.enum.includes(v) : new RegExp(it.pattern).test(v)); };
for (const k of ['hair', 'hairColor', 'glasses', 'glassesColor', 'shirt', 'shirtColor', 'baseColor', 'facialHair', 'facialHairColor', 'eyebrows', 'earrings']) if (L[k]) {
  const v = k.endsWith('Color') ? hex(L[k]) : L[k];
  if (ok(k, v)) { base[k] = [v]; if (k === 'glasses') base.glassesProbability = 100; if (k === 'facialHair') base.facialHairProbability = 100; if (k === 'earrings') base.earringsProbability = 100; }
  else { const it = P[k].items; console.log(`提醒：外观「${k}」写的「${L[k]}」不是可选值，没用上；${it.enum ? '可选：' + it.enum.join('、') : '要 6 位十六进制颜色，如 c2410c'}`); }
}
// 先用 playwright 自带的 Chromium；没装就用电脑上已有的 Chrome、Edge（不用另外下载浏览器）
async function launchBrowser(chromium, opts = {}) {
  let err;
  for (const channel of [undefined, 'chrome', 'msedge']) {
    try { return await chromium.launch({ ...opts, ...(channel && { channel }) }); } catch (e) { err = err || e; }
  }
  throw err;
}
const browser = await launchBrowser(chromium);
const page = await browser.newPage({ viewport: { width: +size, height: +size } });
for (const [i, mouth] of ['smile', 'laughing', 'laughing', 'surprised'].entries())
  for (const [j, eyes] of ['eyes', 'smiling'].entries()) {
    await page.setContent(`<body style="margin:0"><img src="${createAvatar(micah, { ...base, mouth: [mouth], eyes: [eyes] }).toDataUri()}"></body>`);
    await page.waitForFunction(() => document.images[0].complete);
    await page.screenshot({ path: path.join(out, `m${i}_e${j}.png`) });
  }
await browser.close();

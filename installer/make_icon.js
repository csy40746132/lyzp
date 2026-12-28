const path = require('path');
const fs = require('fs');
const { chromium } = require('../_build/node_modules/playwright-core');
const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="256" height="256">
  <defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#4a2412"/><stop offset=".55" stop-color="#9a4a24"/><stop offset="1" stop-color="#c26a34"/>
  </linearGradient></defs>
  <rect x="1.5" y="1.5" width="37" height="37" rx="3" fill="url(#bg)"/>
  <rect x="4.5" y="4.5" width="31" height="31" rx="1.6" fill="none" stroke="#e8c9a8" stroke-width="1" opacity=".82"/>
  <path d="M20 10v13" stroke="#fff6e8" stroke-width="1.5"/>
  <path d="M20 14.5L12.5 10.8M20 18L27.5 12.8" stroke="#fff3df" stroke-width="1.2"/>
  <circle cx="20" cy="9.2" r="1.8" fill="#fffaf0"/>
  <circle cx="12.2" cy="10.7" r="1.5" fill="#f8dcb8"/>
  <circle cx="27.8" cy="12.5" r="1.5" fill="#f8dcb8"/>
  <path d="M10.5 24.5q4.5 3.2 9.5 3.2t9.5-3.2M10.5 24.5v4.6q4.5 2.9 9.5 2.9t9.5-2.9v-4.6" fill="none" stroke="#fff6e8" stroke-width="1.3"/>
  <path d="M20 27.7v3.8" stroke="#f8dcb8" stroke-width="1.1"/>
  <path d="M8.5 7.2q3.6-2.4 7.2-.8M27.5 33q3.2-1.7 5.2.2" stroke="#e3a86a" stroke-width="1.1" fill="none" opacity=".9"/>
</svg>`;
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: EDGE });
  const page = await browser.newPage({ viewport: { width: 256, height: 256 }, deviceScaleFactor: 1 });
  await page.setContent('<html><body style="margin:0;background:transparent">' + svg + '</body></html>');
  await page.screenshot({ path: path.join(__dirname, 'app-256.png'), omitBackground: true });
  await browser.close();
  const png = fs.readFileSync(path.join(__dirname, 'app-256.png'));
  const header = Buffer.alloc(22);
  header.writeUInt16LE(0, 0); header.writeUInt16LE(1, 2); header.writeUInt16LE(1, 4);
  header.writeUInt8(0, 6); header.writeUInt8(0, 7); header.writeUInt8(0, 8); header.writeUInt8(0, 9);
  header.writeUInt16LE(1, 10); header.writeUInt16LE(32, 12);
  header.writeUInt32LE(png.length, 14); header.writeUInt32LE(22, 18);
  fs.writeFileSync(path.join(__dirname, '流云族谱.ico'), Buffer.concat([header, png]));
  console.log('icon png', png.length, 'ico', png.length + 22);
})();

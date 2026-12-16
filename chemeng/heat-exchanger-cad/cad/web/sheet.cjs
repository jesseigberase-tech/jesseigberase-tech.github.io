const { chromium } = require('playwright'); const fs = require('fs'); const path = require('path');
(async () => {
  const [svg, png, pdf] = process.argv.slice(2);
  const html = path.join(path.dirname(svg), '_sheet.html');
  fs.writeFileSync(html, `<html><head><style>@page{size:594mm 420mm;margin:0}body{margin:0}img{width:594mm;height:420mm;display:block}</style></head><body><img src="${path.basename(svg)}"></body></html>`);
  const b = await chromium.launch();
  const pg = await b.newPage({ viewport: { width: 2245, height: 1587 }, deviceScaleFactor: 1.5 });
  await pg.goto('file://' + html); await pg.waitForTimeout(500);
  await pg.screenshot({ path: png });
  if (pdf) await pg.pdf({ path: pdf, width: '594mm', height: '420mm', printBackground: true });
  await b.close(); fs.unlinkSync(html);
})();

import { createRequire } from 'module'; const { chromium } = createRequire(import.meta.url)('playwright');
import http from 'http'; import fs from 'fs'; import path from 'path';
const root = path.resolve('dist');
const types = {'.html':'text/html','.js':'text/javascript','.glb':'model/gltf-binary'};
const srv = http.createServer((q,r)=>{const p=path.join(root,decodeURIComponent(q.url.split('?')[0]));
  if(!fs.existsSync(p)){r.writeHead(404);return r.end();} r.writeHead(200,{'Content-Type':types[path.extname(p)]||'application/octet-stream'}); fs.createReadStream(p).pipe(r);}).listen(8765);
const shots = JSON.parse(process.argv[2]);
const b = await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const pg = await b.newPage({viewport:{width:1600,height:1000}, deviceScaleFactor:1});
pg.on('console', m=>console.log('console:', m.text())); pg.on('pageerror', e=>console.log('err', e.message));
for (const s of shots) {
  await pg.goto(`http://localhost:8765/render.html?${s.q}`);
  await pg.waitForFunction(()=>window.READY, null, {timeout:120000});
  await pg.locator('#v').screenshot({path:s.out, omitBackground:true});
  console.log('wrote', s.out);
}
await b.close(); srv.close();

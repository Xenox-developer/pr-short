// Adapted from blenderAgent three_review_render.cjs. Absolute-time shots, caption pass and local review.
// The generated module is a read-only browser resource, never imported by Node.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const [scene, dest, width, height, rate, count, trace, mode, options] = process.argv.slice(2);
const job = options ? JSON.parse(fs.readFileSync(options,'utf8')) : {};
const check = scene === '--check';
const lib = process.env.THREE_BUILD || path.dirname(require.resolve('three'));
const origin = 'https://review.invalid';
const assets = new Map([
  ['/monitor.mjs', 'export ' + fs.readFileSync(path.join(__dirname,'three_trace.js'), 'utf8')],
  ['/passes.mjs', fs.readFileSync(path.join(__dirname,'three_passes.js'))],
  ['/titles.mjs', fs.readFileSync(path.join(__dirname,'titles.js'))],
  ['/index.html', '<!doctype html><meta charset="utf-8"><canvas></canvas>'],
  ...['three.module.js', 'three.core.js'].map(x => ['/' + x, fs.readFileSync(path.join(lib, x))]),
]);
if (!check) assets.set('/scene.mjs', fs.readFileSync(scene));

async function capture() {
  const browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN || undefined, headless: true, chromiumSandbox: true,
    args: ['--enable-gpu', '--disable-background-networking', '--no-first-run', '--disable-renderer-backgrounding',
      ...(process.env.PR_SHORT_SOFTWARE_GL === '1' ? ['--use-angle=swiftshader'] : [])],
    env: Object.fromEntries(['PATH', 'HOME', 'TMPDIR', 'LANG', 'USER', 'DISPLAY', 'TMP', 'TEMP',
      'SYSTEMROOT', 'WINDIR', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'COMSPEC', 'XDG_RUNTIME_DIR', 'XDG_CACHE_HOME']
      .filter(k => process.env[k]).map(k => [k, process.env[k]])),
  });
  const errors = [];
  try {
    const ctx = await browser.newContext({serviceWorkers: 'block', acceptDownloads: false, permissions: []});
    await ctx.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || !assets.has(url.pathname)) return route.abort();
      await route.fulfill({
        contentType: url.pathname.endsWith('.html') ? 'text/html' : 'text/javascript',
        headers: {'Content-Security-Policy': "default-src 'none'; script-src 'self'; connect-src 'none'; img-src data: blob:; style-src 'unsafe-inline'; frame-src 'none'; worker-src 'none'; base-uri 'none'; form-action 'none'"},
        body: assets.get(url.pathname),
      });
    });
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(String(e).slice(0, 800)));
    page.on('console', e => { if (e.type() === 'error') errors.push(e.text().slice(0, 800)); });
    page.on('dialog', d => d.dismiss());
    await page.goto(origin + '/index.html');
    await ctx.setOffline(true);
    const draw = await page.evaluateHandle(async ({w, h, check, timing}) => {
      const THREE = await import('/three.module.js');
      const canvas = document.querySelector('canvas');
      const renderer = new THREE.WebGLRenderer({canvas, antialias: true, preserveDrawingBuffer: true,
                                               powerPreference: 'high-performance'});
      if (check) return;
      renderer.setPixelRatio(1);
      renderer.setSize(w, h, false);
      const gl = renderer.getContext();
      const {monitor} = await import('/monitor.mjs');
      const {passes} = await import('/passes.mjs');
      const watch = monitor(renderer, THREE, true, passes(THREE,renderer,renderer.render.bind(renderer)),false);
      const compose=(await import('/titles.mjs')).titles(w,h,timing.language,timing.cues,timing.evidence);
      const module = await import('/scene.mjs');
      const frame = module.createScene(THREE, renderer, timing);
      return async ({time,query}) => {
        watch.reset(query);
        frame(time);
        if(gl.isContextLost() || canvas.width!==w || canvas.height!==h)
          throw Error('Invalid canvas at '+time);
        return {sample:await watch.snapshot(), raw:compose(canvas,time)};
      };
    }, {w:Number(width),h:Number(height),check,timing:job.timing});
    if(check) return;
    const samples=[];
    for(const f of job.frames || Array.from({length:Number(count)},(_,i)=>i)){
      if(!Number.isInteger(f)||f<0||f>=Number(count)) throw Error('Invalid frame: '+f);
      const result=await draw.evaluate((fn,t)=>fn(t),{time:f/Number(rate),query:job.checks?.[f]});
      if(errors.length) throw Error(errors.slice(0,2).join('\n'));
      const image=Buffer.from(result.raw,'base64');
      if(image.length<100) throw Error('Empty frame '+f);
      samples.push({...result.sample,frame:f,pixels:crypto.createHash('sha256').update(image).digest('hex')});
      fs.writeFileSync(path.join(dest,String(f).padStart(8,'0')+'.jpg'),image);
    }
    fs.writeFileSync(trace,JSON.stringify(samples));
  } finally { await browser.close(); }
}
capture().catch(e => { console.error(e); process.exitCode = 1; });

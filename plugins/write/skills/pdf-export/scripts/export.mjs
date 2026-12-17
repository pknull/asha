import { spawn, spawnSync } from 'node:child_process';
import { accessSync, constants, statSync } from 'node:fs';
import { lstat, mkdir, mkdtemp, readFile, realpath, rename, rm, stat, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, delimiter, dirname, extname, isAbsolute, join, relative, resolve, sep } from 'node:path';
import { parseArgs } from 'node:util';

const ORIGIN = 'http://asha-print.invalid';
const TIMEOUT = 60_000;
const PAPER = { a4: [595.28, 841.89], letter: [612, 792] };
const TYPES = {
  '.css': 'text/css', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.webp': 'image/webp', '.avif': 'image/avif',
  '.ico': 'image/x-icon', '.bmp': 'image/bmp', '.woff': 'font/woff', '.woff2': 'font/woff2',
  '.ttf': 'font/ttf', '.otf': 'font/otf',
};
const ASSET_TYPES = new Set(['Image', 'Font', 'Stylesheet']);
const CSP = "default-src 'none'; style-src * 'unsafe-inline' data:; img-src * data:; " +
  "font-src * data:; base-uri 'self'; form-action 'none'";
const MARKDOWN_STYLE = `
  @page { margin: 16mm; }
  body { font: 11pt/1.45 system-ui, sans-serif; overflow-wrap: break-word; }
  h1, h2, h3, h4, h5, h6 { break-after: avoid; }
  img { max-width: 100%; }
  table { width: 100%; border-collapse: collapse; }
  thead { display: table-header-group; }
  tr { break-inside: avoid; }
  th, td { border: 1px solid #888; padding: .25em .5em; text-align: left; }
  pre { white-space: pre-wrap; background: #f4f4f4; padding: .6em; }
`;

class ExportError extends Error {
  constructor(code, detail) {
    super(detail);
    this.code = code;
  }
}

function executable(names, code, detail) {
  for (const name of names) {
    const candidates = name.includes(sep) ? [resolve(name)] :
      (process.env.PATH ?? '').split(delimiter).filter(Boolean).map(dir => join(dir, name));
    for (const file of candidates) {
      try {
        if (!statSync(file).isFile()) continue;
        accessSync(file, constants.X_OK);
        return resolve(file);
      } catch {
        // Try the next executable on PATH.
      }
    }
  }
  throw new ExportError(code, detail);
}

function run(tool, args, options = {}) {
  const result = spawnSync(tool, args, { encoding: 'utf8', timeout: TIMEOUT, maxBuffer: 64 * 1024 ** 2, ...options });
  if (result.error || result.status !== 0) {
    throw new ExportError('tool_failed', `${basename(tool)}: ${result.error?.message || result.stderr.trim() || result.signal}`);
  }
  return result.stdout;
}

// CDP uses NUL-delimited JSON on private child-process pipes. There is no
// listening DevTools port, web server, live browser profile, or package install.
class Chrome {
  constructor(browser, stage) {
    this.pending = new Map();
    this.handlers = new Map();
    this.nextId = 0;
    this.stderr = '';
    this.child = spawn(browser, [
      '--headless', '--remote-debugging-pipe', `--user-data-dir=${join(stage, 'profile')}`,
      '--no-first-run', '--no-default-browser-check', '--disable-background-networking',
      '--disable-component-update', '--disable-sync', '--disable-extensions',
      '--no-pings', '--dns-prefetch-disable', '--disable-crash-reporter',
      // Interception fulfills the synthetic origin. Even traffic outside a
      // page's DevTools target has no usable route or DNS resolver.
      '--proxy-server=http://proxy.invalid:9', '--proxy-bypass-list=<-loopback>',
      '--host-resolver-rules=MAP * ~NOTFOUND', 'about:blank',
    ], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'], cwd: stage,
      env: { HOME: stage, PATH: process.env.PATH, LANG: 'C.UTF-8', TMPDIR: stage } });
    this.closed = new Promise(resolve => this.child.once('close', resolve));
    this.child.stderr.setEncoding('utf8').on('data', part => { this.stderr = (this.stderr + part).slice(-3000); });
    this.child.on('error', error => this.fail(error.message));
    this.child.on('close', code => this.fail(this.stderr.trim() || `Chromium exited (${code})`));
    this.child.stdio[3].on('error', error => this.fail(error.message));
    const reader = this.child.stdio[4].setEncoding('utf8');
    let buffer = '';
    reader.on('data', part => {
      buffer += part;
      let end;
      while ((end = buffer.indexOf('\0')) !== -1) {
        const message = JSON.parse(buffer.slice(0, end));
        buffer = buffer.slice(end + 1);
        const reply = this.pending.get(message.id);
        if (reply) {
          this.pending.delete(message.id);
          if (message.error) {
            const error = new ExportError('render_failed', message.error.message);
            error.protocolCode = message.error.code;
            reply.reject(error);
          } else reply.resolve(message.result);
        }
        this.handlers.get(message.method)?.(message.params);
      }
    });
    reader.on('error', error => this.fail(error.message));
    this.deadline = setTimeout(() => this.fail('Chromium render timed out'), TIMEOUT);
  }

  fail(detail) {
    const diagnostic = this.stderr.trim();
    this.failure ??= new ExportError('render_failed', diagnostic && diagnostic !== detail ?
      `${detail}\n${diagnostic}` : detail);
    for (const { reject } of this.pending.values()) reject(this.failure);
    this.pending.clear();
    if (this.rejectLoad) this.rejectLoad(this.failure);
  }

  send(method, params = {}) {
    if (this.failure) return Promise.reject(this.failure);
    return new Promise((resolve, reject) => {
      const id = ++this.nextId;
      this.pending.set(id, { resolve, reject });
      this.child.stdio[3].write(JSON.stringify({ id, method, params, sessionId: this.session }) + '\0');
    });
  }

  async evaluate(expression) {
    const { result, exceptionDetails } = await this.send('Runtime.evaluate', {
      expression, awaitPromise: true, returnByValue: true,
    });
    if (exceptionDetails) throw new ExportError('render_failed', result.description || exceptionDetails.text);
    return result.value;
  }

  async close() {
    clearTimeout(this.deadline);
    this.child.kill('SIGTERM');
    const kill = setTimeout(() => this.child.kill('SIGKILL'), 2500);
    await this.closed;
    clearTimeout(kill);
  }
}

function inside(root, file) {
  const path = relative(root, file);
  return path !== '..' && !path.startsWith(`..${sep}`) && !isAbsolute(path);
}

async function fulfill(chrome, event, source, documentUrl, html, warn) {
  const { requestId, request, resourceType } = event;
  const url = new URL(request.url);
  const fail = (code, detail) => {
    warn(code, detail);
    return chrome.send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' });
  };
  const responseHeaders = [];
  let content = html;
  let type = 'text/html';
  if (resourceType === 'Document' && url.href === documentUrl && request.method === 'GET') {
    responseHeaders.push({ name: 'Content-Security-Policy', value: CSP });
  } else {
    if (resourceType === 'Other' && url.href === `${ORIGIN}/favicon.ico`) {
      return chrome.send('Fetch.failRequest', { requestId, errorReason: 'BlockedByClient' });
    }
    if (url.origin !== ORIGIN || request.method !== 'GET' || !ASSET_TYPES.has(resourceType)) {
      return fail('blocked_asset', request.url);
    }
    let decoded;
    try {
      decoded = decodeURIComponent(url.pathname);
    } catch {
      return fail('blocked_asset', request.url);
    }
    const path = resolve(dirname(source), `.${decoded}`);
    if (!inside(dirname(source), path)) return fail('blocked_asset', decoded);
    try {
      const file = await realpath(path);
      if (!inside(dirname(source), file)) return fail('blocked_asset', decoded);
      if (!(await stat(file)).isFile()) return fail('missing_asset', decoded);
      content = await readFile(file);
    } catch {
      return fail('missing_asset', decoded);
    }
    type = TYPES[extname(path).toLowerCase()] ?? 'application/octet-stream';
  }
  responseHeaders.push({ name: 'Content-Type', value: type });
  return chrome.send('Fetch.fulfillRequest', {
    requestId, responseCode: 200, responseHeaders, body: Buffer.from(content).toString('base64'),
  });
}

async function prepareForPrintWidth() {
  const held = new Map();
  const responsive = [];
  for (const image of findImages(document)) {
    hold(image, image.crossOrigin);
    if (!(image.parentElement instanceof HTMLPictureElement)) continue;
    for (const sibling of image.parentElement.children) {
      if (sibling === image) break;
      if (sibling instanceof HTMLSourceElement) hold(sibling, image.crossOrigin);
    }
  }
  // Keep the decoded resources available when Chromium switches into pagination.
  globalThis.ashaPrintImages = [...held.values()];
  await Promise.all(ashaPrintImages.map(image => image.decode().catch(() => {})));

  // Chromium reports the print width to this listener inside the print itself.
  // It does not apply sizes to that width alone; setting srcset makes it choose.
  // Outside a print the two widths agree, also when the layout check resizes.
  const atWindowWidth = () => matchMedia(`(width: ${innerWidth}px)`);
  atWindowWidth().addEventListener('change', () => {
    if (atWindowWidth().matches) return;
    for (const element of responsive) element.srcset = element.srcset;
    document.body.getBoundingClientRect();
    globalThis.ashaPrintFonts = Array.from(document.fonts, ({ family, status }) => ({ family, status }));
  });

  // document.images leaves out shadow DOM. Closed roots stay out of reach.
  function findImages(root) {
    return [...root.querySelectorAll('*')].flatMap(element => element instanceof HTMLImageElement ? [element] :
      element.shadowRoot ? findImages(element.shadowRoot) : []);
  }

  function hold(element, crossOrigin) {
    const { srcset } = element;
    if (srcset) responsive.push(element);
    // URLs run to HTML whitespace and may contain commas. A trailing comma
    // ends a descriptorless candidate. Otherwise skip to the next comma
    // outside descriptor parentheses. Let Chromium validate each candidate.
    const url = /[,\t\n\f\r ]*([^,\t\n\f\r ][^\t\n\f\r ]*)/gy;
    const descriptors = /(?:[^,(]+|\([^)]*(?:\)|$))*,?/y;
    for (let match; (match = url.exec(srcset));) {
      const start = url.lastIndex - match[1].length;
      if (!match[1].endsWith(',')) {
        descriptors.lastIndex = url.lastIndex;
        descriptors.exec(srcset);
        url.lastIndex = descriptors.lastIndex;
      }
      const candidate = srcset.slice(start, url.lastIndex);
      const key = `${crossOrigin}:${candidate}`;
      if (held.has(key)) continue;
      const preload = new Image();
      if (crossOrigin !== null) preload.crossOrigin = crossOrigin;
      preload.srcset = candidate;
      held.set(key, preload);
    }
  }
}

// Runs in Chromium with print media active. Chromium exposes the continuous
// DOM here, so these findings still need verification against the paginated PDF.
async function inspectPage(widthPt, heightPt) {
  const findings = [];
  const add = (code, detail) => findings.push({ code, detail });
  const label = el => el.id ? `#${el.id}` : el.localName;
  const rect = el => el.getBoundingClientRect();
  const visible = el => rect(el).width > 0 && rect(el).height > 0 && getComputedStyle(el).visibility === 'visible';
  for (const image of document.images) image.loading = 'eager';
  await Promise.all([...document.images].filter(image => image.currentSrc || image.src || image.srcset).map(async image => {
    try {
      // A resize can switch the source, which rejects a decode already under way.
      await image.decode().catch(() => image.decode());
    } catch {
      if (getComputedStyle(image).display !== 'none') {
        add('image_load', `${label(image)} could not decode ${image.currentSrc || image.src || image.srcset}`);
      }
    }
  }));
  document.body.getBoundingClientRect();
  await document.fonts.ready;
  for (const face of document.fonts) {
    if (face.status === 'error') add('font_load', `Could not load ${face.family}`);
  }
  for (const el of document.body.querySelectorAll('*')) {
    if (!visible(el)) continue;
    const style = getComputedStyle(el);
    const clips = value => /^(hidden|clip|auto|scroll)$/.test(value);
    if ((clips(style.overflowX) && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 1) ||
        (clips(style.overflowY) && el.clientHeight > 0 && el.scrollHeight > el.clientHeight + 1)) {
      add('clipping', `${label(el)} has content beyond its overflow boundary`);
    }
    const bounds = rect(el);
    if (bounds.left < -1 || bounds.right > widthPt * 4 / 3 + 1) {
      add('clipping', `${label(el)} extends past the sheet width`);
    }
    if (bounds.height > heightPt * 4 / 3 + 1 &&
        (style.breakInside === 'avoid' || /^(absolute|fixed)$/.test(style.position))) {
      add('clipping', `${label(el)} may be taller than the sheet`);
    }
  }
  const footers = [...document.querySelectorAll('footer, [role="contentinfo"]')].filter(visible);
  if (footers.length) {
    const boxes = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      if (!node.textContent.trim() || node.parentElement.closest('footer, [role="contentinfo"]') ||
          !visible(node.parentElement)) continue;
      range.selectNodeContents(node);
      boxes.push(...range.getClientRects());
    }
    boxes.push(...[...document.querySelectorAll('img, svg, canvas')]
      .filter(el => visible(el) && !el.closest('footer, [role="contentinfo"]')).map(rect));
    for (const footer of footers) {
      const bounds = rect(footer);
      if (boxes.some(box => Math.min(box.right, bounds.right) - Math.max(box.left, bounds.left) > 1 &&
          Math.min(box.bottom, bounds.bottom) - Math.max(box.top, bounds.top) > 1)) {
        add('footer_overlap', `${label(footer)} may overlap printable content`);
      }
    }
  }
  for (const violation of globalThis.ashaPrintViolations) add('blocked_asset', violation);
  return findings;
}

function setPaper(width, height) {
  const size = `${width}pt ${height}pt`;
  function visitSheet(sheet) {
    let rules;
    try {
      rules = sheet.cssRules;
    } catch (error) {
      // Request interception already reports the blocked or missing sheet.
      if (error.name === 'SecurityError') return;
      throw error;
    }
    visit(rules);
  }
  function visit(rules) {
    for (const rule of rules) {
      if (rule instanceof CSSPageRule) {
        rule.style.setProperty('size', size, 'important');
        rule.style.setProperty('page-orientation', 'upright', 'important');
      }
      if (rule instanceof CSSImportRule && rule.styleSheet) visitSheet(rule.styleSheet);
      if (rule.cssRules) visit(rule.cssRules);
    }
  }
  for (const sheet of document.styleSheets) visitSheet(sheet);
  const style = document.createElement('style');
  style.textContent = `@page { size: ${size} !important; page-orientation: upright !important; }`;
  document.head.append(style);
}

async function print(chrome, file) {
  const { data } = await chrome.send('Page.printToPDF', {
    printBackground: true, displayHeaderFooter: false, preferCSSPageSize: true,
  });
  await writeFile(file, Buffer.from(data, 'base64'));
}

function pageSizes(pdfinfo, pdf) {
  const output = run(pdfinfo, ['-f', '1', '-l', '999999999', pdf], { env: { ...process.env, LC_ALL: 'C' } });
  const count = Number(output.match(/^Pages:\s+(\d+)/m)?.[1]);
  const rotations = new Map([...output.matchAll(/^Page\s+(\d+) rot:\s*(\d+)/gm)]
    .map(([, page, rotation]) => [page, Number(rotation)]));
  const pages = [...output.matchAll(/^Page\s+(\d+) size:\s+(\d+(?:\.\d+)?) x (\d+(?:\.\d+)?) pts/gm)]
    .map(([, page, width, height]) => rotations.get(page) % 180 === 90 ?
      { width_pt: Number(height), height_pt: Number(width) } : { width_pt: Number(width), height_pt: Number(height) });
  if (!count || pages.length !== count) {
    throw new ExportError('pdf_verification_failed', 'Could not read physical dimensions for every PDF page');
  }
  return pages;
}

async function render({ browser, source, html, pdf, pdfinfo, paper, orientation, warn }) {
  // Chrome creates Unix sockets below TMPDIR. Keep its private profile away
  // from the potentially deep output path used for atomic PDF replacement.
  const profile = await mkdtemp(join(tmpdir(), 'asha-print-'));
  let chrome;
  try {
    // Let Chromium honor BOMs and HTML declarations, with UTF-8 as the fallback
    // for documents that do not declare an encoding.
    await mkdir(join(profile, 'profile', 'Default'), { recursive: true });
    await writeFile(join(profile, 'profile', 'Default', 'Preferences'),
      JSON.stringify({ intl: { charset_default: 'UTF-8' } }));
    chrome = new Chrome(browser, profile);
    const requests = new Set();
    const localAssets = new Map();
    const pendingAssets = new Map();
    let deliveredAssets = 0;
    const { targetId } = await chrome.send('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await chrome.send('Target.attachToTarget', { targetId, flatten: true });
    chrome.session = sessionId;
    await chrome.send('Page.enable');
    await chrome.send('Emulation.setEmulatedMedia', { media: 'print' });
    await chrome.send('Page.addScriptToEvaluateOnNewDocument', { source: `
      globalThis.ashaPrintViolations = [];
      globalThis.ashaPrintFonts = [];
      document.addEventListener('securitypolicyviolation', event => {
        if (event.blockedURI && event.blockedURI !== 'inline') {
          ashaPrintViolations.push(event.blockedURI);
        }
      });
    ` });
    const documentUrl = `${ORIGIN}/${encodeURIComponent(basename(source))}`;
    chrome.handlers.set('Network.loadingFinished', ({ requestId }) => {
      const asset = pendingAssets.get(requestId);
      pendingAssets.delete(requestId);
      if (asset && !asset.delivered) {
        asset.delivered = true;
        deliveredAssets++;
      }
    });
    chrome.handlers.set('Network.loadingFailed', ({ requestId, canceled }) => {
      const asset = pendingAssets.get(requestId);
      pendingAssets.delete(requestId);
      if (asset && canceled) asset.cancelled = true;
    });
    chrome.handlers.set('Fetch.requestPaused', event => {
      let asset;
      if (ASSET_TYPES.has(event.resourceType) && event.request.url.startsWith(`${ORIGIN}/`)) {
        asset = localAssets.get(event.request.url) ?? {};
        localAssets.set(event.request.url, asset);
        if (event.networkId) pendingAssets.set(event.networkId, asset);
      }
      const warnAsset = (code, detail) => {
        if (asset) asset.warned = true;
        warn(code, detail);
      };
      const request = fulfill(chrome, event, source, documentUrl, html, warnAsset).catch(error => {
        // A responsive source can be dropped while its paused request is being
        // resolved. Chromium removes the interception ID when that happens.
        if (event.resourceType !== 'Document' && error.protocolCode === -32602 &&
            error.message === 'Invalid InterceptionId.') {
          if (asset) asset.cancelled = true;
          return;
        }
        chrome.fail(error.message);
      }).finally(() => requests.delete(request));
      requests.add(request);
    });
    await chrome.send('Network.enable');
    await chrome.send('Fetch.enable', { patterns: [{ urlPattern: '*' }] });
    const loaded = new Promise((resolve, reject) => {
      chrome.rejectLoad = reject;
      chrome.handlers.set('Page.loadEventFired', resolve);
    });
    const [{ errorText }] = await Promise.all([chrome.send('Page.navigate', { url: documentUrl }), loaded]);
    if (errorText) throw new ExportError('render_failed', errorText);

    // Wait for lazy images and layout-selected fonts before the authored print.
    const initial = await chrome.evaluate(`(${inspectPage})(Infinity, Infinity)`);
    for (const { code, detail } of initial.filter(w => w.code.endsWith('_load'))) warn(code, detail);
    await chrome.evaluate(`(${prepareForPrintWidth})()`);
    await printWithAssets();
    let pages = pageSizes(pdfinfo, pdf);
    if (paper || orientation) {
      const first = pages[0];
      const landscape = orientation ? orientation === 'landscape' : first.width_pt > first.height_pt;
      const size = paper ? [...PAPER[paper]] : [first.width_pt, first.height_pt].sort((a, b) => a - b);
      const [width, height] = landscape ? size.reverse() : size;
      const matches = p => Math.abs(p.width_pt - width) < 1 && Math.abs(p.height_pt - height) < 1;
      if (pages.some(p => !matches(p))) {
        const authored = [...new Set(pages.map(p => `${p.width_pt} × ${p.height_pt}`))].join(', ');
        warn('paper_override', `Authored sheets (${authored} pt) differ from the requested ${width} × ${height} pt. Review every page for reflow or clipping.`);
      }
      await chrome.evaluate(`(${setPaper})(${width}, ${height})`);
      await printWithAssets();
      pages = pageSizes(pdfinfo, pdf);
      if (pages.some(p => !matches(p))) {
        throw new ExportError('paper_size_mismatch', `Printed sheet dimensions differ from ${width} × ${height} pt`);
      }
    }
    await settleRequests();
    for (const [url, { cancelled, delivered, warned }] of localAssets) {
      if (cancelled && !delivered && !warned) warn('asset_load', `Chromium cancelled ${url} before delivery`);
    }
    // Inspect after the last print: its device metrics would stop a later print
    // from switching a picture to the source for the page width.
    await inspectLayout(pages[0].width_pt, pages[0].height_pt);
    await settleRequests();
    return pages;

    async function settleRequests() {
      while (requests.size) await Promise.all(requests);
      if (chrome.failure) throw chrome.failure;
    }

    async function printWithAssets() {
      // Actual pagination can activate media rules that the continuous print
      // DOM never uses. Retry for new requests, for first deliveries of assets
      // that an earlier pass requested without receiving, and for fonts that
      // were still loading in the print. Embedded fonts make no request.
      let knownAssets;
      let readyAssets;
      let fonts;
      do {
        knownAssets = localAssets.size;
        readyAssets = deliveredAssets;
        await print(chrome, pdf);
        await settleRequests();
        fonts = await chrome.evaluate('ashaPrintFonts');
        await settleRequests();
      } while (localAssets.size !== knownAssets || deliveredAssets !== readyAssets ||
        fonts.some(({ status }) => status === 'loading'));
      for (const { family, status } of fonts) {
        if (status === 'error') warn('font_load', `Could not load ${family}`);
      }
    }

    async function inspectLayout(width, height) {
      await chrome.send('Emulation.setDeviceMetricsOverride', {
        width: Math.round(width * 4 / 3), height: Math.round(height * 4 / 3), deviceScaleFactor: 1, mobile: false,
      });
      for (const { code, detail } of await chrome.evaluate(`(${inspectPage})(${width}, ${height})`)) warn(code, detail);
    }
  } finally {
    await chrome?.close();
    await rm(profile, { recursive: true, force: true });
  }
}

async function exportPdf(source, options) {
  const output = resolve(options.output);
  const warnings = new Map();
  const warn = (code, detail) => warnings.set(`${code}:${detail}`, { code, detail });
  const extension = extname(source).toLowerCase();
  const markdown = ['.md', '.markdown'].includes(extension);
  if (!markdown && !['.html', '.htm'].includes(extension)) {
    throw new ExportError('invalid_input', 'Use a local .html, .htm, .md or .markdown document');
  }
  const browser = executable(options.browser ? [options.browser] : ['chromium', 'chromium-browser', 'google-chrome', 'google-chrome-stable'],
    'missing_browser', 'Chromium or Google Chrome is required. Use --browser with its executable path.');
  const pdfinfo = executable(['pdfinfo'], 'missing_preview_tool', 'Poppler pdfinfo is required to verify page dimensions.');
  const preview = executable(['pdftoppm'], 'missing_preview_tool', 'Poppler pdftoppm is required to create page previews.');
  const pandoc = markdown && executable(['pandoc'], 'missing_markdown_converter', 'Pandoc is required for Markdown input.');
  const expected = options['expect-pages'];
  if (output === source || (await lstat(output).catch(error => {
    if (error.code !== 'ENOENT') throw error;
  }))?.isSymbolicLink()) {
    throw new ExportError('invalid_output', 'Choose a separate, non-symlink PDF destination');
  }
  const stage = await mkdtemp(join(dirname(output), '.asha-pdf-'));
  let previews;
  let published = false;
  try {
    const input = await readFile(source);
    const html = markdown ? '<!doctype html><html><head><meta charset="utf-8"><style>' + MARKDOWN_STYLE +
      '</style></head><body>' + run(pandoc, ['--from=gfm', '--to=html5', '--no-highlight'], { input, cwd: stage }) +
      '</body></html>' : input;
    if (/<template\b[^>]*\bshadowrootmode\s*=\s*["']?closed/i.test(html)) {
      warn('closed_shadow_root', 'Responsive pictures in a closed shadow root may print the wrong image. Use an open root.');
    }
    const pdf = join(stage, 'result.pdf');
    const pages = await render({ ...options, browser, source, html, pdf, pdfinfo, warn });
    if (expected !== undefined && pages.length !== Number(expected)) {
      throw new ExportError('page_count_mismatch', `Expected ${expected} pages, printed ${pages.length}`);
    }
    const first = join(stage, 'preview');
    // Writing the PNGs takes far longer than the print, in step with the page count.
    run(preview, ['-r', '144', '-png', pdf, first], { timeout: TIMEOUT + pages.length * 2000 });
    const digits = Math.max(3, String(pages.length).length);
    previews = await mkdtemp(`${output}.previews-`);
    for (let page = 1; page <= pages.length; page++) {
      const raw = String(page).padStart(String(pages.length).length, '0');
      await rename(`${first}-${raw}.png`, join(previews, `page-${String(page).padStart(digits, '0')}.png`));
    }
    await rename(pdf, output);
    published = true;
    return { output, page_count: pages.length, pages, preview_dir: previews,
      preview_review: 'required', warnings: [...warnings.values()] };
  } finally {
    if (!published && previews) await rm(previews, { recursive: true, force: true });
    await rm(stage, { recursive: true, force: true });
  }
}

try {
  const { values, positionals } = parseArgs({ allowPositionals: true, options: {
    output: { type: 'string' }, browser: { type: 'string' }, paper: { type: 'string' },
    orientation: { type: 'string' }, 'expect-pages': { type: 'string' }, help: { type: 'boolean' },
  } });
  if (values.help) {
    console.log('Usage: node export.mjs INPUT --output FILE.pdf [--paper a4|letter] ' +
      '[--orientation portrait|landscape] [--expect-pages N] [--browser EXECUTABLE]');
  } else {
    if (positionals.length !== 1 || !values.output || extname(values.output).toLowerCase() !== '.pdf' ||
        (values.paper !== undefined && !Object.hasOwn(PAPER, values.paper)) ||
        (values.orientation !== undefined && !['portrait', 'landscape'].includes(values.orientation)) ||
        (values['expect-pages'] !== undefined && !/^[1-9]\d*$/.test(values['expect-pages']))) {
      throw new ExportError('invalid_arguments', 'Run with --help for PDF export arguments');
    }
    const source = await realpath(positionals[0]);
    console.log(JSON.stringify(await exportPdf(source, values), null, 2));
  }
} catch (error) {
  const code = error instanceof ExportError ? error.code : 'export_failed';
  console.error(JSON.stringify({ error: { code, detail: error.message } }));
  process.exitCode = 1;
}

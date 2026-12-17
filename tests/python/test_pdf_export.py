"""Exercise PDF export through its public entry point and real local tools."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import unittest
import zlib


ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / 'plugins/write/skills/pdf-export/scripts/export.mjs'
MARK_PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGMQri0CAAGpAQOfheIMAAAAAElFTkSuQmCC'


@unittest.skipUnless(shutil.which('node'), 'Node.js is unavailable')
class ExportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = self.root / 'printed.pdf'

    def source(self, text, name='report.html'):
        path = self.root / name
        path.write_text(text, encoding='utf-8')
        return path

    def invoke(self, source, *args, code=0, env=None):
        result = subprocess.run(['node', str(ENTRY), str(source), '--output', str(self.output), *args],
                                text=True, capture_output=True, timeout=155, env=env)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return json.loads(result.stdout if code == 0 else result.stderr)

    def test_missing_browser_preserves_existing_pdf(self):
        source = self.source('<h1>Sample</h1>')
        self.output.write_bytes(b'previous PDF bytes')
        report = self.invoke(source, '--browser', str(self.root / 'absent'), code=1)
        self.assertEqual(report['error']['code'], 'missing_browser')
        self.assertEqual(self.output.read_bytes(), b'previous PDF bytes')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['printed.pdf', 'report.html'])


@unittest.skipUnless(os.environ.get('ASHA_PDF_SMOKE') == '1',
                     'Set ASHA_PDF_SMOKE=1 in an environment with a working Chromium sandbox')
class BrowserTests(unittest.TestCase):
    setUp = ExportTests.setUp
    source = ExportTests.source
    invoke = ExportTests.invoke

    def pdf_text(self):
        data = subprocess.check_output(['pdftotext', '-layout', str(self.output), '-'], text=True)
        return data.strip().split('\f')

    def pdf_images(self):
        return subprocess.check_output(['pdfimages', '-list', str(self.output)], text=True)

    def test_plain_export_print_media_background_and_font(self):
        # Letter with 36pt margins has a 720 CSS pixel content width.
        font = Path(subprocess.check_output(['fc-match', '-f', '%{file}', 'DejaVu Serif'], text=True))
        shutil.copyfile(font, self.root / 'print-face.ttf')
        (self.root / 'print-mark.png').write_bytes(base64.b64decode(MARK_PNG))
        source = self.source('''<!doctype html><style>
          @page { size: letter; margin: 36pt; }
          @font-face { font-family: ReportFace; src: url(print-face.ttf); }
          @media print and (max-width: 768px) {
            h1 { font-family: ReportFace; background: url(print-mark.png) no-repeat right / 32px; }
          }
        </style><h1>Print media assets</h1>''')
        report = self.invoke(source)
        fonts = subprocess.check_output(['pdffonts', str(self.output)], text=True)
        images = self.pdf_images()
        self.assertEqual(report['warnings'], [])
        self.assertEqual((bool(re.search(r'^\s*1\s+\d+\s+image\s+1\s+1\b', images, re.MULTILINE)),
                          font.stem.replace('-', '') in fonts.replace('-', '')), (True, True), images + fonts)

    def test_paper_override_with_unreadable_stylesheets(self):
        for css, code, asset in (
            ('<style>@import "https://example.invalid/blocked.css";</style>', 'blocked_asset', 'blocked.css'),
            ('<link rel="stylesheet" href="missing.css">', 'missing_asset', 'missing.css'),
        ):
            with self.subTest(asset=asset):
                source = self.source(f'''<!doctype html>{css}
                  <style>@page {{ size: A4 portrait; }}</style><h1>Physical override</h1>''')
                report = self.invoke(source, '--paper', 'letter', '--orientation', 'landscape')
                self.assertEqual(report['pages'], [{'width_pt': 792, 'height_pt': 612}])
                self.assertTrue(any(w['code'] == code and asset in w['detail'] for w in report['warnings']),
                                report['warnings'])

    def test_html_honors_declared_charset(self):
        source = self.root / 'report.htm'
        source.write_bytes('<!doctype html><meta charset="windows-1252"><h1>Résumé – €10</h1>'
                           .encode('windows-1252'))
        self.invoke(source)
        self.assertIn('Résumé – €10', self.pdf_text()[0])
        self.invoke(self.source('<!doctype html><h1>Résumé – €10</h1>'))
        self.assertIn('Résumé – €10', self.pdf_text()[0])

    def write_png(self, name, width, height):
        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))

        pixels = random.Random(21)
        rows = b''.join(b'\0' + pixels.randbytes(width * 3) for _ in range(height))
        png = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
               + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
        (self.root / name).write_bytes(png)

    def test_picture_uses_print_width_source(self):
        # Use real pixel data so the PNG takes about 400 KB to deliver.
        width, height = 400, 340
        self.write_png('mobile.png', width, height)
        (self.root / 'desktop.png').write_bytes(base64.b64decode(MARK_PNG))
        source = self.source('''<!doctype html><style>@page { size: letter; margin: 36pt; }</style>
          <picture><source media="(max-width:768px)" srcset="mobile.png">
          <img src="desktop.png" width="200" alt="Responsive picture"></picture>''')
        for options, warnings in (((), []), (('--paper', 'letter'), []), (('--paper', 'a4'), ['paper_override']),
                                  (('--orientation', 'portrait'), [])):
            with self.subTest(options=options):
                report = self.invoke(source, *options)
                images = self.pdf_images()
                self.assertRegex(images, rf'(?m)^\s*1\s+\d+\s+image\s+{width}\s+{height}\b')
                self.assertNotRegex(images, r'(?m)^\s*1\s+\d+\s+image\s+1\s+1\b')
                self.assertEqual([w['code'] for w in report['warnings']], warnings)

    def test_sizes_follow_the_print_width(self):
        # Without a CSS width, the image is as wide as the size chosen for the page.
        for name, width in (('small.png', 100), ('large.png', 600)):
            self.write_png(name, width, width // 2)
        chosen = 'srcset="small.png 100w, large.png 600w" sizes="(max-width: 768px) 300px, 100px"'
        page = '<!doctype html><style>@page { size: letter; margin: 36pt; }</style>'
        for name, html in (
            ('img', f'<img {chosen} alt="">'),
            ('picture', f'<picture><source {chosen}><img alt=""></picture>'),
            ('shadow', f'<div><template shadowrootmode="open"><img {chosen} alt=""></template></div>'),
        ):
            for options, warnings in (((), []), (('--paper', 'a4'), ['paper_override'])):
                with self.subTest(name=name, options=options):
                    report = self.invoke(self.source(page + html), *options)
                    self.assertEqual([w['code'] for w in report['warnings']], warnings)
                    images = re.findall(r'(?m)^\s*1\s+\d+\s+image\s+(\d+)\s.*?(\d+)\s+\d+\s+\S+\s+\S+$',
                                        self.pdf_images())
                    self.assertEqual([round(int(pixels) / int(ppi) * 96) for pixels, ppi in images], [300],
                                     self.pdf_images())

    def test_source_switch_during_decode_is_not_a_failed_image(self):
        for name, width in (('small.png', 100), ('large.png', 600)):
            self.write_png(name, width, width // 2)
        # Chromium can choose a source again just after the layout check resizes the page.
        hook = self.source('''import childProcess from 'node:child_process';
          import { syncBuiltinESMExports } from 'node:module';
          const spawn = childProcess.spawn;
          childProcess.spawn = (...args) => {
            const child = spawn(...args);
            const pipe = child.stdio[3];
            const write = pipe.write.bind(pipe);
            pipe.write = (json) => {
              const command = JSON.parse(json.slice(0, -1));
              if (command.method === 'Page.addScriptToEvaluateOnNewDocument') {
                command.params.source += `
                  const decode = HTMLImageElement.prototype.decode;
                  HTMLImageElement.prototype.decode = function () {
                    const decoded = decode.call(this);
                    if (this.sizes) this.sizes = '600px';
                    return decoded;
                  };`;
              }
              return write(JSON.stringify(command) + '\\0');
            };
            return child;
          };
          syncBuiltinESMExports();
        ''', 'switch.mjs')
        source = self.source('<!doctype html><img srcset="small.png 100w, large.png 600w" sizes="100px" alt="">')
        report = self.invoke(source, env={**os.environ, 'NODE_OPTIONS': f'--import={hook}'})
        self.assertEqual(report['warnings'], [])

    def test_data_font_first_used_at_the_print_width(self):
        font = Path(subprocess.check_output(['fc-match', '-f', '%{file}', 'DejaVu Serif'], text=True))
        encoded = base64.b64encode(font.read_bytes()).decode()
        for name, data, embedded, warnings in (('working', encoded, True, []),
                                               ('broken', encoded[:400], False, ['font_load'])):
            with self.subTest(name):
                report = self.invoke(self.source(f'''<!doctype html><style>
                  @page {{ size: letter; margin: 36pt; }}
                  @font-face {{ font-family: ReportFace; src: url(data:font/ttf;base64,{data}); }}
                  @media (max-width: 768px) {{ h1 {{ font-family: ReportFace; }} }}
                </style><h1>Print width font</h1>'''))
                fonts = subprocess.check_output(['pdffonts', str(self.output)], text=True)
                self.assertEqual(font.stem.replace('-', '') in fonts.replace('-', ''), embedded, fonts)
                self.assertEqual([w['code'] for w in report['warnings']], warnings)

    def test_shadow_dom_picture_uses_print_width_source(self):
        self.write_png('mobile.png', 400, 340)
        (self.root / 'desktop.png').write_bytes(base64.b64decode(MARK_PNG))
        embedded = base64.b64encode((self.root / 'mobile.png').read_bytes()).decode()
        for mode, url in (('open', 'mobile.png'), ('open', f'data:image/png;base64,{embedded}'),
                          ('closed', 'mobile.png')):
            with self.subTest(mode=mode, url=url[:10]):
                report = self.invoke(self.source(f'''<!doctype html>
                  <style>@page {{ size: letter; margin: 36pt; }}</style>
                  <div><template shadowrootmode="open"><div><template shadowrootmode="{mode}">
                    <picture><source media="(max-width:768px)" srcset="{url}">
                    <img src="desktop.png" width="200" alt="Responsive picture"></picture>
                  </template></div></template></div>'''))
                codes = [w['code'] for w in report['warnings']]
                if mode == 'closed':
                    self.assertIn('closed_shadow_root', codes)
                    continue
                self.assertEqual(codes, [])
                self.assertRegex(self.pdf_images(), r'(?m)^\s*1\s+\d+\s+image\s+400\s+340\b')

    def test_preloads_srcset_candidates_and_reports_missing_once(self):
        data_url = f'data:image/png;base64,{MARK_PNG}'
        source = self.source(f'''<!doctype html><style>@page {{ size: letter; margin: 36pt; }}</style>
          <picture><source media="(max-width:768px)"
            srcset="{data_url} 1x,missing.png 2x,report.html 3x,http://[ 4x">
          <img width="200" alt="Responsive picture"></picture>
          <img srcset="{data_url}, absent.png 2x" width="200" alt="Embedded image">''')
        report = self.invoke(source)
        images = self.pdf_images()
        self.assertEqual(len(re.findall(r'(?m)^\s*1\s+\d+\s+image\s+1\s+1\b', images)), 2, images)
        self.assertCountEqual(report['warnings'], [
            {'code': 'missing_asset', 'detail': '/missing.png'},
            {'code': 'missing_asset', 'detail': '/absent.png'},
        ])

    def test_cancelled_asset_warns_only_without_delivery(self):
        (self.root / 'cancelled.png').write_bytes(base64.b64decode(MARK_PNG))
        trace = self.root / 'requests.log'
        hook = self.source('''import childProcess from 'node:child_process';
          import { appendFileSync } from 'node:fs';
          import { syncBuiltinESMExports } from 'node:module';
          const spawn = childProcess.spawn;
          let aborted = false;
          childProcess.spawn = (...args) => {
            const child = spawn(...args);
            const pipe = child.stdio[3];
            const write = pipe.write.bind(pipe);
            pipe.write = (json) => {
              const command = JSON.parse(json.slice(0, -1));
              if (command.method !== 'Fetch.fulfillRequest' || command.params.body !== process.env.PICTURE_BODY) {
                return write(json);
              }
              appendFileSync(process.env.REQUEST_TRACE, aborted ? 'fulfilled\\n' : 'aborted\\n');
              if (aborted) return write(json);
              aborted = true;
              return write(JSON.stringify({ ...command, method: 'Fetch.failRequest', params: {
                requestId: command.params.requestId, errorReason: 'Aborted',
              } }) + '\\0');
            };
            return child;
          };
          syncBuiltinESMExports();
        ''', 'cancel-image.mjs')
        env = {**os.environ, 'NODE_OPTIONS': f'--import={hook}', 'PICTURE_BODY': MARK_PNG,
               'REQUEST_TRACE': str(trace)}
        picture = '''<picture><source media="(max-width:1px)" srcset="cancelled.png">
          <img {attributes} alt="Unselected candidate"></picture>'''
        for retry in (False, True):
            with self.subTest(retry=retry):
                trace.write_text('', encoding='utf-8')
                html = '<!doctype html>' + picture.format(attributes='')
                if retry:
                    # The CORS request has a separate image cache entry for the same URL.
                    html += picture.format(attributes='crossorigin')
                report = self.invoke(self.source(html), env=env)
                self.assertEqual(trace.read_text().splitlines(), ['aborted', 'fulfilled'] if retry else ['aborted'])
                if retry:
                    self.assertEqual(report['warnings'], [])
                else:
                    self.assertEqual([w['code'] for w in report['warnings']], ['asset_load'])
                    self.assertIn('/cancelled.png', report['warnings'][0]['detail'])

    def test_responsive_picture_with_retired_interception(self):
        (self.root / 'selected.png').write_bytes(base64.b64decode(MARK_PNG))
        source = self.source('''<!doctype html><picture>
          <source media="print and (min-width: 600px)" srcset="selected.png">
          <img alt="Picture fixture">
        </picture><h1>Printed picture</h1>''')
        hook = self.source('''import childProcess from 'node:child_process';
          import { syncBuiltinESMExports } from 'node:module';
          const spawn = childProcess.spawn;
          childProcess.spawn = (...args) => {
            const child = spawn(...args);
            const pipe = child.stdio[3];
            const write = pipe.write.bind(pipe);
            pipe.write = (json) => {
              const command = JSON.parse(json.slice(0, -1));
              if (command.method === 'Fetch.fulfillRequest' && command.params.body === process.env.PICTURE_BODY) {
                if (process.env.BAD_RESPONSE) command.params.responseCode = 'invalid';
                else write(JSON.stringify({ ...command, id: 999999 }) + '\\0');
              }
              return write(JSON.stringify(command) + '\\0');
            };
            return child;
          };
          syncBuiltinESMExports();
        ''', 'interception.mjs')
        # Retire the request before the exporter's reply reaches Chromium. The
        # duplicate exercises the real stale-ID response without a timing race.
        env = {**os.environ, 'NODE_OPTIONS': f'--import={hook}', 'PICTURE_BODY': MARK_PNG}
        report = self.invoke(source, env=env)
        self.assertEqual(report['warnings'], [])
        self.assertRegex(self.pdf_images(), r'(?m)^\s*1\s+\d+\s+image\s+1\s+1\b')

        previous = self.output.read_bytes()
        report = self.invoke(source, code=1, env={**env, 'BAD_RESPONSE': '1'})
        self.assertEqual(report['error']['code'], 'render_failed')
        self.assertEqual(report['error']['detail'].splitlines()[0], 'Invalid parameters')
        self.assertEqual(self.output.read_bytes(), previous)

    def test_authored_breaks_assets_dimensions_and_override(self):
        # The destination may be much deeper than Chromium's Unix socket limit.
        self.output = self.root.joinpath(*(['document-revisions'] * 8), 'printed.pdf')
        self.output.parent.mkdir(parents=True)
        font = Path(subprocess.check_output(['fc-match', '-f', '%{file}', 'DejaVu Serif'], text=True))
        encoded = base64.b64encode(font.read_bytes()).decode()
        self.source('<svg xmlns="http://www.w3.org/2000/svg" width="90" height="40">'
                    '<rect width="90" height="40" fill="#137d72"/></svg>', 'chart.svg')
        original = f'''<!doctype html><style>
          @font-face {{ font-family: ReportFace; src: url(data:font/ttf;base64,{encoded}); }}
          @page {{ size: A4 landscape; margin: 16mm; }}
          body {{ font: 18pt ReportFace; }} section + section {{ break-before: page; }}
          h1 {{ background: #d3e7ec; padding: 12px; }}
        </style>
        <section><h1>First sheet</h1><img loading="lazy" src="chart.svg" alt="Chart"></section>
        <section><h1>Second sheet</h1></section>'''
        source = self.source(original)
        report = self.invoke(source, '--expect-pages', '2')
        self.assertEqual(report['page_count'], 2)
        for page in report['pages']:
            self.assertAlmostEqual(page['width_pt'], 841.89, delta=1)
            self.assertAlmostEqual(page['height_pt'], 595.28, delta=1)
        self.assertEqual(report['warnings'], [])
        images = sorted(Path(report['preview_dir']).iterdir())
        self.assertEqual([p.name for p in images], ['page-001.png', 'page-002.png'])
        self.assertTrue(all(p.read_bytes().startswith(b'\x89PNG') for p in images))
        fonts = subprocess.check_output(['pdffonts', str(self.output)], text=True)
        self.assertIn(font.stem.replace('-', ''), fonts.replace('-', ''))
        self.assertIn('First sheet', self.pdf_text()[0])
        self.assertIn('Second sheet', self.pdf_text()[1])
        self.assertEqual(source.read_text(encoding='utf-8'), original)

        override = self.invoke(source, '--paper', 'letter', '--orientation', 'portrait')
        self.assertIn('paper_override', [w['code'] for w in override['warnings']])
        self.assertEqual(override['pages'], [{'width_pt': 612, 'height_pt': 792}] * 2)

    def test_markdown_table_repeats_header_with_flow_and_code(self):
        rows = '\n'.join(f'| Sample row {i:03d} | Value |' for i in range(100))
        source = self.source(f'# Flowing report\n\n- A list item\n\n```text\ncode value\n```\n\n'
                             f'| Repeated heading | Result |\n| --- | --- |\n{rows}\n', 'report.md')
        report = self.invoke(source)
        pages = self.pdf_text()
        self.assertGreater(report['page_count'], 1)
        self.assertEqual(len(pages), report['page_count'])
        self.assertIn('Flowing report', pages[0])
        self.assertIn('A list item', pages[0])
        self.assertIn('code value', pages[0])
        self.assertTrue(all('Repeated heading' in p for p in pages))
        self.assertIn('Sample row 099', pages[-1])

    def test_warns_on_layout_and_assets_without_sending_request(self):
        calls = []

        class Receiver(BaseHTTPRequestHandler):
            def do_GET(self):
                calls.append(self.path)
                self.send_error(404)

        with ThreadingHTTPServer(('127.0.0.1', 0), Receiver) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                remote = f'http://127.0.0.1:{server.server_port}'
                source = self.source(f'''<!doctype html><style>
                  @font-face {{ font-family: Missing; src: url(missing.woff2); }}
                  #clipped {{ width: 8em; height: 1em; overflow: hidden; }}
                  footer {{ position: absolute; top: 0; }}
                  main {{ font-family: Missing, serif; }}
                </style>
                <main><div id="clipped">Line one<br>Line two</div>
                  <img src="absent.png"><img src="{remote}/image.png">
                  <script>fetch('{remote}/script');</script>
                </main><footer>Overlapping footer</footer>''')
                report = self.invoke(source)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(calls, [])
        self.assertGreaterEqual({w['code'] for w in report['warnings']}, {
            'clipping', 'footer_overlap', 'missing_asset', 'blocked_asset', 'image_load', 'font_load',
        })
        messages = '\n'.join(w['detail'] for w in report['warnings'])
        self.assertIn('absent.png', messages)
        self.assertIn('/image.png', messages)

    def test_preview_time_limit_grows_with_the_page_count(self):
        trace = self.root / 'limits.log'
        hook = self.source('''import childProcess from 'node:child_process';
          import { appendFileSync } from 'node:fs';
          import { syncBuiltinESMExports } from 'node:module';
          const spawnSync = childProcess.spawnSync;
          childProcess.spawnSync = (tool, args, options) => {
            if (tool.endsWith('pdftoppm')) appendFileSync(process.env.LIMIT_TRACE, `${options.timeout}\\n`);
            return spawnSync(tool, args, options);
          };
          syncBuiltinESMExports();
        ''', 'limits.mjs')
        env = {**os.environ, 'NODE_OPTIONS': f'--import={hook}', 'LIMIT_TRACE': str(trace)}
        for pages in (1, 11):
            self.invoke(self.source('<!doctype html>' + '<p style="break-after: page">Page</p>' * (pages - 1) + 'End'),
                        '--expect-pages', str(pages), env=env)
        short, long = map(int, trace.read_text().split())
        # Rendering a text page as a PNG takes about 0.4 s, and several times that on a busy machine.
        self.assertGreaterEqual(long - short, 10 * 1500)

    def test_expected_count_failure_preserves_output(self):
        self.output.write_bytes(b'previous PDF bytes')
        report = self.invoke(self.source('<h1>One page</h1>'), '--expect-pages', '2', code=1)
        self.assertEqual(report['error']['code'], 'page_count_mismatch')
        self.assertEqual(self.output.read_bytes(), b'previous PDF bytes')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['printed.pdf', 'report.html'])

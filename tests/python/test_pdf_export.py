"""Exercise PDF export through its public entry point and real local tools."""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[2]
ENTRY = ROOT / 'plugins/write/skills/pdf-export/scripts/export.mjs'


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

    def invoke(self, source, *args, code=0):
        result = subprocess.run(['node', str(ENTRY), str(source), '--output', str(self.output), *args],
                                text=True, capture_output=True, timeout=155)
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

    def test_expected_count_failure_preserves_output(self):
        self.output.write_bytes(b'previous PDF bytes')
        report = self.invoke(self.source('<h1>One page</h1>'), '--expect-pages', '2', code=1)
        self.assertEqual(report['error']['code'], 'page_count_mismatch')
        self.assertEqual(self.output.read_bytes(), b'previous PDF bytes')
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['printed.pdf', 'report.html'])

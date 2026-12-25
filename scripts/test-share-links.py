"""Run with python3 scripts/test-share-links.py (Playwright and Chromium required)."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import which
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.sync_api import sync_playwright, expect


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


# Dimensions in mm, optional quantity field and non-default shape.
CASES = [
    ('concrete-slab', dict(length=3000, width=3000, depth=100), None, None),
    ('circular-slab', dict(diameter=2400, thickness=125), None, None),
    ('footing', dict(length=4200, width=350, depth=400), 'footingCount', None),
    ('column', dict(width=350, depth=300, height=2400), 'columnCount', 'square'),
    ('post-hole', dict(holeDiameter=300, holeDepth=600, postWidth=90), 'postCount', 'round'),
]


def check_unit(page, unit):
    expect(page.locator('#unit-toggle .is-active input:checked')).to_have_value(unit)
    for label in page.locator('.input-suffix[data-type="length"]:visible').all():
        expect(label).to_have_text('mm' if unit == 'mm' else 'm')


def check_page(page, url, name, dims, count, shape):
    default = 'mm' if name == 'post-hole' else 'metres'
    if name == 'concrete-slab':
        page.goto(url + '?l=3000&w=3000&d=100&waste=5')
        check_unit(page, 'metres')
        expect(page.locator('#result-volume')).to_have_text('945000000.00 m³')
    for unit in ('mm', 'metres'):
        page.goto(url)
        page.locator(f'#unit-toggle label:has(input[value="{unit}"])').click()
        if shape:
            page.locator(f'#shape-toggle label:has(input[value="{shape}"])').click()
        fields = {k: str(v) if unit == 'mm' else f'{v/1000:g}' for k, v in dims.items()}
        if count:
            fields[count] = '7'
        if name == 'concrete-slab':
            page.locator('[data-preset="shed"]').click()
            expect(page.locator('#result-bags')).to_have_text('107')
        else:
            for key, value in fields.items():
                page.locator('#' + key).fill(value)
        page.locator('#wastage').press('Home')
        expect(page.locator('#wastage-value')).to_have_text('5%')
        expect(page.locator('#result-volume')).not_to_have_text('--')
        results = page.locator('.result-value').all_text_contents()
        page.get_by_role('button', name='Share Link').click()
        link = page.evaluate('navigator.clipboard.readText()')
        params = parse_qs(urlsplit(link).query)
        assert link.startswith(url + '?') and params['unit'] == [unit], link
        if shape:
            assert params['shape'] == [shape], link

        page.goto('about:blank')
        page.goto(link)
        check_unit(page, unit)
        if shape:
            expect(page.locator('#shape-toggle .is-active input:checked')).to_have_value(shape)
        for key, value in fields.items():
            field = page.locator('#' + key)
            expect(field).to_be_visible()
            expect(field).to_have_value(value)
        expect(page.locator('#wastage')).to_have_value('5')
        expect(page.locator('#wastage-value')).to_have_text('5%')
        expect(page.locator('.result-value')).to_have_text(results)
        if name == 'concrete-slab':
            expect(page.locator('#result-bags')).to_have_text('103')
            expect(page.locator('#result-volume')).to_have_text('0.95 m³')
        print(name, unit, results[:2])
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.locator('#' + next(iter(dims))).fill('-1')
        expect(page.locator('#result-volume')).to_have_text('--')

        if unit == default:
            params.pop('unit')
            params.pop('shape', None)
            legacy = url + '?' + urlencode(params, doseq=True)
            for suffix in ('', '&unit=unknown&shape=unknown'):
                page.goto(legacy + suffix)
                check_unit(page, default)
                expect(page.locator('#wastage-value')).to_have_text('5%')
                if shape:
                    expected = 'square' if name == 'post-hole' else 'round'
                    expect(page.locator('#shape-toggle input:checked')).to_have_value(expected)
                else:
                    expect(page.locator('.result-value')).to_have_text(results)


def main():
    handler = partial(QuietHandler, directory=str(Path(__file__).resolve().parents[1]))
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server, sync_playwright() as pw:
        Thread(target=server.serve_forever, daemon=True).start()
        origin = f'http://127.0.0.1:{server.server_port}'
        browser = pw.chromium.launch(executable_path=which('chromium'))
        for width in (1280, 390):
            page = browser.new_page(viewport=dict(width=width, height=850),
                                    permissions=['clipboard-read', 'clipboard-write'])
            page.route('**/*', lambda route: route.continue_() if
                       route.request.url.startswith(origin + '/') else route.abort())
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            for case in CASES:
                check_page(page, f'{origin}/{case[0]}-calculator/', *case)
            assert not errors, errors
            page.close()
        browser.close()
        server.shutdown()


if __name__ == '__main__':
    main()

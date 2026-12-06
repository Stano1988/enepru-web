"""Check public typography, navigation to enquiry forms and the portable preview."""
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app

class PreviewHandler(app.Handler):
    def do_GET(self):
        if self.path == '/nahled.html':
            body = (app.ROOT / 'nahled.html').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        return super().do_GET()


with tempfile.TemporaryDirectory() as temp:
    app.DATA = Path(temp)
    app.initialize()
    server = app.ThreadingHTTPServer(('127.0.0.1', 0), PreviewHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{server.server_address[1]}'

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path='/usr/bin/chromium', args=['--no-sandbox'])
        page = browser.new_page()
        for width in (360, 1440, 1920):
            page.set_viewport_size({'width': width, 'height': 900})
            page.goto(origin + '/')
            expect(page.get_by_role('heading', name='Energetický štítek PENB a pasport stavby', level=1)).to_be_visible()
            apartment = page.locator('.building-scene .service').nth(1)
            apartment.click()
            expect(apartment).to_have_attribute('aria-pressed', 'true')
            assert page.locator('#scene canvas').nth(1).evaluate('(canvas) => canvas.width > 0')
            page.locator('a[href="/cenik#typ-bytovy"]').click()
            expect(page.locator('#price')).to_have_text('7 800 Kč')
            expect(page.locator('input[name=building][value=apartment]')).to_be_checked()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')

        page.goto(origin + '/pasporty')
        page.locator('#passport-link').click()
        expect(page).to_have_url(origin + '/cenik#quote-form')
        expect(page.locator('#passport')).to_be_checked()

        page.goto(origin + '/nahled.html')
        page.locator('.home-hero').get_by_role('link', name='Zjistit cenu PENB').click()
        expect(page.locator('#quote-form')).to_be_focused()
        page.locator('#size').select_option('area-3')
        page.locator('#print-delivery').check()
        page.locator('#print-extra').fill('2')
        expect(page.locator('#price')).to_have_text('8 990 Kč')
        expect(page.locator('#quote-summary-total')).to_have_text('8 990 Kč')
        page.locator('#purpose').select_option('public')
        expect(page.locator('#price')).to_have_text('Na dotaz')
        expect(page.locator('#quote-form [data-send]')).to_be_disabled()
        browser.close()

    server.shutdown()
    server.server_close()
    print('PASS: interactive building visual, price links, mobile and desktop widths, printed copies and standalone preview.')

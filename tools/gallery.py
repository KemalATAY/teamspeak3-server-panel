"""Capture the real, offline demo in both languages. The runner never connects to TeamSpeak."""
import subprocess
import sys
import tempfile
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
VIEWS=(('overview','dashboard'),('module:music','music'),('banner','banner'),
       ('bot-connection','connection'),('channels','channels'),('module:speech','speech'))

def capture(page, demo, lang, fragment, name, out):
    page.goto(demo.as_uri()+'#'+fragment)
    page.locator('#content h1').wait_for()
    if fragment.startswith('module:'):
        page.locator('#module-form[data-module="'+fragment.split(':')[1]+'"]').wait_for()
    if fragment=='banner':
        button=page.locator('#new-entry-banner')
        button.wait_for()
        button.click()
        page.locator('.entry-form').scroll_into_view_if_needed()
    elif fragment=='bot-connection':
        page.get_by_text('Northstar FM',exact=True).last.wait_for()
    elif fragment=='channels':
        page.locator('#channel-create-form').wait_for()
    else:
        page.locator('#content h1').scroll_into_view_if_needed()
    path=out/(name+'-'+lang+'.png')
    page.screenshot(path=str(path),animations='disabled')
    with Image.open(path) as screenshot:
        screenshot.thumbnail((592,412),Image.Resampling.LANCZOS)
        screenshot.convert('RGB').save(out/('thumb-'+path.name),optimize=True)

def main():
    out=ROOT/'docs/screenshots'
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as pw:
        browser=pw.chromium.launch()
        try:
            for lang in ('en','tr'):
                demo=Path(temporary)/('demo-'+lang+'.html')
                subprocess.run([sys.executable,str(ROOT/'tools/demo.py'),'--lang',lang,'--out',str(demo)],check=True)
                page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1,color_scheme='light')
                page_errors=[]
                page.on('pageerror',lambda err:page_errors.append(str(err)))
                for fragment,name in VIEWS:
                    capture(page,demo,lang,fragment,name,out)
                page.close()
                if page_errors:raise RuntimeError('; '.join(page_errors))
        finally:browser.close()

if __name__=='__main__':main()

"""Take screenshots on a clean documentation runner. No TeamSpeak connection is used."""
import subprocess
import sys
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
pages={'en':[('overview','dashboard-en'),('module:music','music-en'),('banner','banner-en')],
       'tr':[('overview','dashboard-tr'),('bot-connection','connection-tr')]}

def main():
    out=ROOT/'docs/screenshots'
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as temporary, sync_playwright() as pw:
        browser=pw.chromium.launch()
        try:
            for lang,views in pages.items():
                demo=Path(temporary)/('demo-'+lang+'.html')
                subprocess.run([sys.executable,str(ROOT/'tools/demo.py'),'--lang',lang,'--out',str(demo)],check=True)
                page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1,color_scheme='light')
                page_errors=[]
                page.on('pageerror',lambda err:page_errors.append(str(err)))
                for fragment,name in views:
                    page.goto(demo.as_uri()+'#'+fragment)
                    page.locator('#content h1').wait_for()
                    if fragment=='module:music':page.locator('#module-form').wait_for()
                    if fragment=='banner':
                        page.locator('#new-entry-banner').wait_for()
                        page.get_by_role('button',name='Add person').click()
                        page.locator('.entry-form').scroll_into_view_if_needed()
                    if fragment=='bot-connection':page.get_by_text('Northstar FM',exact=True).last.wait_for()
                    page.screenshot(path=str(out/(name+'.png')),animations='disabled')
                page.close()
                if page_errors:raise RuntimeError('; '.join(page_errors))
        finally:browser.close()

if __name__=='__main__':main()

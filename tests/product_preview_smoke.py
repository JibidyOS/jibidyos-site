"""Real Chrome smoke test of the product preview and dedicated routes.
Run with the dependencies in tests/requirements.txt.
"""
import functools, json, os, shutil, subprocess, tempfile, threading, time, urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import websocket
from browser_smoke import cdp_client, free_port

ROOT=Path(__file__).resolve().parents[1]

def main():
    server=ThreadingHTTPServer(('127.0.0.1',0),functools.partial(SimpleHTTPRequestHandler,directory=str(ROOT)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f'http://127.0.0.1:{server.server_port}'
    port=free_port()
    chrome=shutil.which('google-chrome') or shutil.which('chromium')
    with tempfile.TemporaryDirectory() as profile:
        proc=subprocess.Popen([chrome,'--headless=new','--no-sandbox','--disable-gpu','--disable-dev-shm-usage',f'--remote-debugging-port={port}','--remote-allow-origins=*',f'--user-data-dir={profile}','--window-size=1440,900',base],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        ws=None
        try:
            for _ in range(60):
                try:
                    pages=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/json',timeout=1))
                    target=next(p for p in pages if p.get('type')=='page')
                    break
                except Exception: time.sleep(.2)
            else: raise RuntimeError('Chrome startup failed')
            ws=websocket.create_connection(target['webSocketDebuggerUrl'],timeout=10,origin='http://localhost')
            command,evaluate=cdp_client(ws)
            command('Page.enable')
            command('Runtime.enable')
            def until(expr):
                for _ in range(80):
                    if evaluate(expr):return
                    time.sleep(.1)
                raise AssertionError(expr)
            command('Page.navigate',{'url':base+'/'})
            until("document.readyState==='complete' && !!document.querySelector('#products-trigger')")
            evaluate("document.querySelector('#products-trigger').click()")
            until("document.querySelector('#products-world').dataset.state==='open'")
            time.sleep(.6)
            cards=evaluate("[...document.querySelectorAll('.product-tile')].map(a=>({name:a.querySelector('.product-name').textContent,href:a.href,summary:a.dataset.summary}))")
            assert len(cards)==13 and len({c['href'] for c in cards})==13
            def preview(i):
                evaluate(f"document.querySelectorAll('.product-tile')[{i}].scrollIntoView({{block:'center'}})")
                time.sleep(.15)
                start=evaluate(f"document.querySelectorAll('.product-art')[{i}].getBoundingClientRect().width")
                evaluate(f"document.querySelectorAll('.product-tile')[{i}].click()")
                until("!document.querySelector('#product-preview').hidden && !document.querySelector('.preview-ghost')")
                state=evaluate("(()=>{let p=document.querySelector('#preview-art').getBoundingClientRect();return {title:document.querySelector('#preview-title').textContent,summary:document.querySelector('#preview-summary').textContent,href:document.querySelector('#preview-learn').href,width:p.width,top:p.top,center:p.left+p.width/2,viewport:document.documentElement.clientWidth,hidden:document.querySelector('#product-catalog').hidden,loaded:document.querySelector('#preview-image').naturalWidth>0}})()")
                assert state['title']==cards[i]['name'] and state['summary']==cards[i]['summary'] and state['href']==cards[i]['href'],state
                assert state['hidden'] and state['loaded'] and state['width']>start and abs(state['center']-state['viewport']/2)<20 and state['top']<200,state
                evaluate("document.querySelector('#preview-back').click()")
                assert evaluate("document.querySelector('#product-preview').hidden && !document.querySelector('#product-catalog').hidden")
            preview(1);preview(8);preview(12)
            # All products open, including reduced-motion path.
            command('Emulation.setEmulatedMedia',{'features':[{'name':'prefers-reduced-motion','value':'reduce'}]})
            for i in range(13):
                evaluate(f"document.querySelectorAll('.product-tile')[{i}].click()")
                until("!document.querySelector('#product-preview').hidden")
                assert evaluate("document.querySelector('#preview-title').textContent")==cards[i]['name']
                evaluate("document.querySelector('#preview-back').click()")
            command('Emulation.setDeviceMetricsOverride',{'width':390,'height':844,'deviceScaleFactor':1,'mobile':True})
            evaluate("document.querySelectorAll('.product-tile')[12].click()")
            until("!document.querySelector('#product-preview').hidden")
            assert evaluate("document.querySelector('#preview-art').getBoundingClientRect().width<=390")
            evaluate("document.querySelector('#preview-back').dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))")
            assert evaluate("document.querySelector('#product-preview').hidden")
            # Verify every linked detail page over HTTP.
            for c in cards:
                with urllib.request.urlopen(c['href']) as r:
                    page=r.read().decode()
                    assert r.status==200 and c['name'] in page and 'Design and capabilities' in page
            print('PASS: 13 preview states and detail routes, desktop shared-element geometry, reduced motion, mobile and Escape')
        finally:
            if ws: ws.close()
            proc.terminate()
            try:proc.wait(timeout=3)
            except subprocess.TimeoutExpired:proc.kill()
            server.shutdown()

if __name__=='__main__':main()

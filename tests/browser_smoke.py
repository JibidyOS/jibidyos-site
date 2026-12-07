#!/usr/bin/env python3
"""Headless Chromium acceptance test for the homepage logo morph and dial hitbox."""
from __future__ import annotations
import functools
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import websocket

ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def cdp_client(ws):
    sequence = [0]

    def command(method, params=None):
        sequence[0] += 1
        ident = sequence[0]
        ws.send(json.dumps({'id': ident, 'method': method, 'params': params or {}}))
        while True:
            message = json.loads(ws.recv())
            if message.get('id') == ident:
                if 'error' in message:
                    raise RuntimeError(f'{method}: {message["error"]}')
                return message.get('result', {})

    def evaluate(expression):
        result = command('Runtime.evaluate', {
            'expression': expression,
            'returnByValue': True,
            'awaitPromise': True,
        })
        if result.get('exceptionDetails'):
            raise RuntimeError(result['exceptionDetails'])
        return result.get('result', {}).get('value')

    return command, evaluate


def assert_same_rect(reference, actual, label):
    if len(reference['rect']) != len(actual['rect']) or any(
        abs(a - b) > 0.02 for a, b in zip(reference['rect'], actual['rect'])
    ):
        raise AssertionError(f'{label} changed the button hitbox: {reference} -> {actual}')
    if reference['transform'] != actual['transform']:
        raise AssertionError(f'{label} changed the button transform: {reference} -> {actual}')


def main():
    chrome = (os.environ.get('CHROME_BIN') or shutil.which('google-chrome') or
              shutil.which('chromium') or shutil.which('chromium-browser'))
    if not chrome:
        raise RuntimeError('Install Chromium/Chrome or set CHROME_BIN to run this browser test')

    server = ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(QuietHandler, directory=str(ROOT)))
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    debug_port = free_port()
    ws = None
    chrome_process = None
    geometry = {}
    try:
        with tempfile.TemporaryDirectory(prefix='jos-home-smoke-') as profile:
            chrome_process = subprocess.Popen([
                chrome, '--headless=new', '--no-sandbox', '--disable-gpu',
                '--disable-dev-shm-usage', '--disable-background-networking',
                f'--remote-debugging-port={debug_port}', '--remote-allow-origins=*',
                f'--user-data-dir={profile}', '--window-size=1440,900',
                f'http://127.0.0.1:{server.server_port}/',
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

            target = None
            for _ in range(60):
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{debug_port}/json', timeout=1) as response:
                        pages = json.load(response)
                    target = next((page for page in pages if page.get('type') == 'page'), None)
                    if target:
                        break
                except Exception:
                    pass
                time.sleep(0.2)
            if not target:
                raise RuntimeError('Chromium did not expose a DevTools page target')

            ws = websocket.create_connection(target['webSocketDebuggerUrl'], timeout=10, origin='http://localhost')
            command, evaluate = cdp_client(ws)
            command('Page.enable')
            command('Runtime.enable')
            command('DOM.enable')
            command('CSS.enable')
            page_ready = False
            for _ in range(60):
                try:
                    page_ready = bool(evaluate("document.readyState === 'complete' && !!document.getElementById('products-trigger') && !!window.JOS_WORDMARK_DATA"))
                    if page_ready:
                        break
                except Exception:
                    pass
                time.sleep(0.1)
            if not page_ready:
                raise RuntimeError('Homepage did not finish loading its button and vector wordmark data')

            def palette():
                return evaluate("""(() => {
                  const w=document.getElementById('products-world');
                  const css=(sel,prop)=>getComputedStyle(document.querySelector(sel))[prop];
                  return {bg:getComputedStyle(w).backgroundColor,
                    texture:getComputedStyle(w,'::before').backgroundColor,
                    mark:css('.world-wordmark','color'),
                    title:css('#products-title','color'),close:css('.world-close','color'),
                    caption:css('.product-tile','color'),type:css('.product-type','color'),
                    art:css('.product-art','backgroundColor'),
                    gradient:css('.product-art img','objectFit'),
                    flight:[...w.querySelectorAll('.flight-layer path')].map(p=>getComputedStyle(p).fill),
                    ink:css('.dial-j-mask','backgroundColor')};
                })()""")

            def assert_palette(dark):
                p=palette()
                bg='rgb(7, 20, 38)' if dark else 'rgb(248, 250, 255)'
                ink='rgb(255, 255, 255)' if dark else 'rgb(1, 32, 102)'
                text='rgb(245, 248, 255)' if dark else ink
                assert p['bg']=='rgba(0, 0, 0, 0)' and p['texture']==bg, p
                assert p['mark']==p['ink']==ink and all(f==ink for f in p['flight']), p
                assert p['title']==p['close']==p['caption']==text, p
                assert p['art']==('rgb(11, 27, 49)' if dark else 'rgb(237, 242, 250)'), p
                assert p['gradient']=='cover', p
                return p

            command('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-color-scheme','value':'dark'}]})
            evaluate("document.getElementById('light').click()")
            light_before=assert_palette(False)
            def assert_clean_dial():
                panel=evaluate("""(() => {
                  const d=document.getElementById('jos-dial'),s=getComputedStyle(d);
                  return {background:s.backgroundColor,image:s.backgroundImage,grid:!!d.querySelector('.dial-grid'),
                    orbit:!!d.querySelector('.dial-orbit'),nodes:d.querySelectorAll('.dial-node').length};
                })()""")
                assert panel=={'background':'rgba(0, 0, 0, 0)','image':'none','grid':False,'orbit':False,'nodes':0}, panel
            assert_clean_dial()
            cards=evaluate("""(() => [...document.querySelectorAll('.product-tile')].map(a=>({
              name:a.querySelector('.product-name')?.textContent.trim(),
              type:a.querySelector('.product-type')?.textContent.trim(),
              href:a.getAttribute('href'),
              image:a.querySelector('.product-art img')?.getAttribute('src'),
              loaded:!!a.querySelector('.product-art img')?.naturalWidth
            })))()""")
            expected=['JOS Trove', 'JOS DAW', 'JOS Calendar', 'JOS Voice Memos', 'JOS Smart Recorder', 'JOS Chat', 'JOS Smart Shopping', 'JOS Notes', 'JOS Life', 'JOS Multilingual Word Puzzle', 'JOS Psychedelics', 'JOS Food for Thought', 'JOS LingAn']
            assert [c['name'] for c in cards]==expected, cards
            assert [c["type"] for c in cards]==['Multi-factor authentication and account security', 'Music production with advanced sound design and automation', 'Customizable scheduling, appointments and event planning', 'Voice recording, transcription and searchable spoken notes', 'Automatic capture and organization of musical performances', 'Wrapper for Multi-Agentic Workflows', 'Shopping lists, price comparisons and purchase planning', 'Structured, shared knowledge for humans and AI agents', 'An integrated workspace for everyday life and personal organization', 'Multilingual word deduction and vocabulary discovery', 'Interactive generative art and visual experimentation', 'Thought-provoking questions, ideas and perspectives', 'Statistical analysis of language and conversational patterns'], cards
            assert all(c['loaded'] and c['image'] for c in cards), cards
            assert [c['href'] for c in cards]==['/trove/', '/projects/#jos-daw', '/projects/#jos-calendar', '/projects/#jos-voice-memos', '/projects/#jos-smart-recorder', '/projects/#jos-everchat', '/projects/#jos-shopping-list', '/projects/#jos-notes', '/projects/#jos-life', '/projects/#word-puzzle', '/projects/#jos-psychedelics', '/projects/#curiosity-learning', '/projects/#jos-charlex'], cards
            print('PRODUCT GRID PASS: exact names/order, descriptive subtitles, thirteen loaded thumbnails and original destinations')

            # A focused dial may keep its accessible outline but must not
            # keep the outer J rotated after the pointer leaves.
            evaluate("document.getElementById('products-trigger').focus()")
            center=evaluate("""(() => {const r=document.getElementById('products-trigger').getBoundingClientRect();return [r.x+r.width/2,r.y+r.height/2]})()""")
            command('Input.dispatchMouseEvent', {'type':'mouseMoved','x':center[0],'y':center[1]})
            time.sleep(.95)
            angle_js="new DOMMatrix(getComputedStyle(document.querySelector('.dial-j-mask')).transform)"
            angle=evaluate(f"Math.atan2(({angle_js}).b,({angle_js}).a)*180/Math.PI")
            assert abs(angle-28)<.1, angle
            command('Input.dispatchMouseEvent', {'type':'mouseMoved','x':5,'y':5})
            time.sleep(.95)
            angle=evaluate(f"Math.atan2(({angle_js}).b,({angle_js}).a)*180/Math.PI")
            assert abs(angle)<.1 and evaluate("document.activeElement.id==='products-trigger'"), angle
            print('HOVER PASS: J returns to 0 degrees despite retained focus')
            root_node = command('DOM.getDocument')['root']['nodeId']
            button_node = command('DOM.querySelector', {
                'nodeId': root_node, 'selector': '#products-trigger'
            })['nodeId']
            geometry['base'] = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")

            for state in (['hover'], ['active'], ['focus', 'focus-visible']):
                command('CSS.forcePseudoState', {'nodeId': button_node, 'forcedPseudoClasses': state})
                label = ','.join(state)
                geometry[label] = evaluate("""(() => {
                  const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
                  return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
                })()""")
                assert_same_rect(geometry['base'], geometry[label], label)
            command('CSS.forcePseudoState', {'nodeId': button_node, 'forcedPseudoClasses': []})

            x = geometry['base']['rect'][0] + geometry['base']['rect'][2] / 2
            y = geometry['base']['rect'][1] + geometry['base']['rect'][3] / 2
            command('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': x, 'y': y})
            geometry['pointer-hover'] = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")
            assert_same_rect(geometry['base'], geometry['pointer-hover'], 'pointer hover')
            command('Input.dispatchMouseEvent', {
                'type': 'mousePressed', 'x': x, 'y': y, 'button': 'left', 'clickCount': 1
            })
            geometry['pointer-down'] = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")
            assert_same_rect(geometry['base'], geometry['pointer-down'], 'pointer down')
            evaluate("""(() => {
              window.typingTrace = []; window.morphTrace = []; window.rippleTrace = [];
              const world=document.getElementById('products-world');
              const sample=()=> {
                const glyphs=['j','o','s'].map(k=>world.querySelector('[data-wordmark-'+k+']'));
                const rects=glyphs.map(g=>g.querySelector('path').getBoundingClientRect());
                if(world.classList.contains('is-rippling')) {
                  const css=getComputedStyle(world);
                  window.rippleTrace.push({time:performance.now(),
                    x:parseFloat(css.getPropertyValue('--ripple-x')),
                    y:parseFloat(css.getPropertyValue('--ripple-y')),
                    radius:parseFloat(css.getPropertyValue('--ripple-radius')),
                    feather:parseFloat(css.getPropertyValue('--ripple-feather')),
                    mask:getComputedStyle(world,'::before').maskImage,
                    homeOpacity:['header','main','footer'].map(sel=>getComputedStyle(document.querySelector('body>'+sel)).opacity),
                    worldOpacity:css.opacity});
                }
                if (world.dataset.state==='assembling' || world.dataset.state==='typing') {
                  const layers=['j','o','s'].map(k=>world.querySelector('.flight-'+k));
                  const flights=layers.map(g=>g?.getBoundingClientRect());
                  const pathData=layers.map(g=>g?.querySelector('path')?.getAttribute('d') || null);
                  window.morphTrace.push({time:performance.now(),state:world.dataset.state,
                    rects:flights.map(r=>r?[r.x,r.y,r.width,r.height]:null),
                    paths:pathData, rotation:layers[0]?.style.transform || null,
                    sRotation:layers[2]?.querySelector('path')?.getAttribute('transform') || null,
                    ringRotation:layers[1]?.querySelector('path')?.getAttribute('transform') || null,
                    targets:rects.map(r=>[r.x,r.y,r.width,r.height]),
                    visible:glyphs.map(g=>getComputedStyle(g).opacity==='1'),
                    alphas:[...world.querySelectorAll('[data-letter-order] .wordmark-letter-motion')].map(g=>Number(getComputedStyle(g).opacity))});
                }
                if (['abbreviation','typing','open'].includes(world.dataset.state)) {
                  window.typingTrace.push({time:performance.now(),state:world.dataset.state,
                    x:rects.map(r=>r.x),jRight:rects[0].right,
                    opacities:[...world.querySelectorAll('[data-letter-order] .wordmark-letter-motion')].map(g=>Number(getComputedStyle(g).opacity)),
                    visible:glyphs.every(g=>getComputedStyle(g).opacity==='1'),
                    flights:world.querySelectorAll('.flight-layer').length});
                }
              };
              const observer = new MutationObserver(sample);
              observer.observe(world,{attributes:true,attributeFilter:['data-state']});
              const tick=()=>{sample();if(world.dataset.state!=='open')requestAnimationFrame(tick);else observer.disconnect();};
              requestAnimationFrame(tick);
            })()""")
            command('Input.dispatchMouseEvent', {
                'type': 'mouseReleased', 'x': x, 'y': y, 'button': 'left', 'clickCount': 1
            })
            geometry['pointer-release'] = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")
            assert_same_rect(geometry['base'], geometry['pointer-release'], 'pointer release/click')

            time.sleep(.72)
            light_flight=assert_palette(False)
            assert len(light_flight['flight'])==3, light_flight
            mid = evaluate("""(() => {
              const data=window.JOS_WORDMARK_DATA,fmt=n=>String(Number(n.toFixed(4)));
              const format=(values,counts)=>{let k=0,parts=[];for(const count of counts){
                parts.push('M'+fmt(values[k++])+' '+fmt(values[k++]));
                for(let i=0;i<count;i++){parts.push('C'+values.slice(k,k+6).map(fmt).join(' '));k+=6;}
                parts.push('Z');}return parts.join(' ');};
              const path=document.querySelector('.flight-j path');
              return {state:document.getElementById('products-world').dataset.state,
                path:path?.getAttribute('d'),source:format(data.glyphs.J.source,data.glyphs.J.contours),
                target:format(data.glyphs.J.target,data.glyphs.J.contours),
                opacity:path?getComputedStyle(path).opacity:null};
            })()""")
            if not mid or not mid['path'] or mid['path'] in (mid['source'], mid['target']):
                raise AssertionError('J path did not interpolate between its source logo and font glyph')
            if mid['opacity'] != '1':
                raise AssertionError(f'J morph was faded rather than geometrically interpolated: {mid["opacity"]}')

            time.sleep(2.65)
            final = evaluate("""(() => {
              const data=window.JOS_WORDMARK_DATA,fmt=n=>String(Number(n.toFixed(4)));
              const format=(values,counts)=>{let k=0,parts=[];for(const count of counts){
                parts.push('M'+fmt(values[k++])+' '+fmt(values[k++]));
                for(let i=0;i<count;i++){parts.push('C'+values.slice(k,k+6).map(fmt).join(' '));k+=6;}
                parts.push('Z');}return parts.join(' ');};
              const paths={J:document.querySelector('[data-wordmark-j] path'),
                O:document.querySelector('[data-wordmark-o] path'),S:document.querySelector('[data-wordmark-s] path')};
              const letterGroups=[...document.querySelectorAll('[data-letter-order]')];
              return {state:document.getElementById('products-world').dataset.state,
                contentOpacity:getComputedStyle(document.getElementById('world-content')).opacity,
                visibleGlyphs:[...document.querySelectorAll('.wordmark-glyph')].filter(g=>getComputedStyle(g).opacity==='1').length,
                letterMotion:letterGroups.map(g=>({opacity:getComputedStyle(g.querySelector('.wordmark-letter-motion')).opacity,
                  width:g.querySelector('path').getBoundingClientRect().width,
                  height:g.querySelector('path').getBoundingClientRect().height})),
                flightLayers:document.querySelectorAll('.flight-layer').length,
                targetPathsMatch:Object.fromEntries(Object.entries(paths).map(([key,path])=>
                  [key,path?.getAttribute('d')===format(data.glyphs[key].target,data.glyphs[key].contours)]))};
            })()""")
            light_final=assert_palette(False)
            wave=evaluate("window.rippleTrace")
            assert len(wave)>10, wave
            assert abs(wave[0]['x']-x)<.1 and abs(wave[0]['y']-y)<.1, wave[0]
            assert all(f['homeOpacity']==['1','1','1'] and f['worldOpacity']=='1' for f in wave), wave
            assert all('radial-gradient' in f['mask'] for f in wave), wave
            assert all(b['radius']>=a['radius'] for a,b in zip(wave,wave[1:])), wave
            assert wave[0]['radius']<50 and wave[-1]['radius']>1000, (wave[0],wave[-1])
            assert evaluate("!document.getElementById('products-world').classList.contains('is-rippling') && getComputedStyle(document.getElementById('products-world'),'::before').maskImage==='none'")
            print('RIPPLE PASS: origin matches dial center; advancing feathered mask; original page stays opaque; final mask cleared',len(wave),'frames')

            trace = evaluate("window.typingTrace")
            first, last = trace[0], trace[-1]
            typing_ms = last['time'] - first['time']
            morph_trace = evaluate("window.morphTrace")
            assembly=[f for f in morph_trace if f['state']=='assembling']
            landed=[f for f in assembly if f['visible'][0]]
            assert landed, 'J never lands ahead of the intact central emblem'
            j_landing=landed[0]['time']
            split=[f for f in morph_trace if f['state']=='typing' and f['rects'][1] is not None]
            assert split and 120 <= split[0]['time']-j_landing <= 280, (j_landing, split[0]['time'])
            assert all(f['rects'][0] is None and f['visible']==[True,False,False] for f in landed), 'J must land before O/S'
            initial=assembly[0]
            assert all(f['paths'][1:]==initial['paths'][1:] for f in assembly), 'Central emblem changed shape before landing'
            angles=[float(f['sRotation'].split('(')[1].split()[0]) for f in assembly if f['sRotation']]
            assert angles and abs(angles[0])<.01 and min(angles)<-355, angles
            assert all(b<=a+.001 for a,b in zip(angles,angles[1:])), angles
            assert all(f['ringRotation'] is None for f in assembly), 'O-ring rotated instead of S'
            assert any(-190<a<-170 for a in angles), angles

            for f in assembly:
                o,s=f['rects'][1:]
                assert o and s, f
                assert abs(o[0]+o[2]/2-s[0]-s[2]/2)<.1 and abs(o[1]+o[3]/2-s[1]-s[3]/2)<.1, f
            spinning_travel=[f for f in assembly if f['rects'][0] and f['rotation'] and f['rotation'] != initial['rotation'] and abs(f['rects'][0][0]-initial['rects'][0][0])>30]
            assert len(spinning_travel)>8, 'J did not spin during flight'
            first_split=split[0]
            assert first_split['sRotation'] is None, 'S rotation not reset before split'
            assert first_split['paths'][1:]==initial['paths'][1:], 'Emblem did not arrive intact'
            overlap=[f for f in split if f['alphas'][0]>0 and f['paths'][1:]!=initial['paths'][1:]]
            assert overlap, 'First i must fade while O/S are morphing'
            assert overlap[0]['time']-first_split['time']<65, 'Split and first letter must start together'
            # Compare the vertical trajectory against a straight line between
            # launch and landing: the two hops have distinct raised peaks.
            def center(rect): return rect[0]+rect[2]/2, rect[1]+rect[3]/2
            origin=center(initial['rects'][1])
            target=center(first_split['rects'][1])
            flight_start=next(f['time'] for f in assembly if abs(center(f['rects'][1])[0]-origin[0])>2)
            def lift(f):
                x,y=center(f['rects'][1])
                fraction=(x-origin[0])/(target[0]-origin[0])
                return origin[1]+(target[1]-origin[1])*fraction-y
            hop=[lift(f) for f in assembly if flight_start+70 < f['time'] < j_landing-30]
            rebound=[lift(f) for f in landed if f['time']-j_landing>45]
            assert max(hop)>35 and max(rebound)>8, (hop,rebound)
            assert abs(lift(first_split))<.1, first_split
            # Hidden O/S endpoints are moving immediately and their morph
            # remains coupled to the fade timeline.
            assert overlap[0]['targets'][1][0] > first_split['targets'][1][0]
            print(f'BOUNCE PASS: first hop {max(hop):.1f}px, rebound {max(rebound):.1f}px')

            print(f'CHOREOGRAPHY PASS: J lands {first_split["time"]-j_landing:.1f}ms before split; first i overlaps O/S morph')
            if first['state'] != 'typing' or any(first['opacities']) or first['visible'] or first['flights'] != 2:
                raise AssertionError(f'Intact circle must start splitting as typing starts: {first}')
            if not 0 < first['x'][1] - first['jRight'] < 20:
                raise AssertionError(f'Initial JOS has an incorrect gap: {first}')
            if not 500 <= typing_ms <= 650:
                raise AssertionError(f'Unexpected overlapping fade duration: {typing_ms}')
            starts = [next(frame['time'] for frame in trace if frame['opacities'][i] > 0)
                      for i in range(5)]
            finishes = [next(frame['time'] for frame in trace if frame['opacities'][i] >= 0.999)
                        for i in range(5)]
            if any(not 35 <= b-a <= 85 for a,b in zip(starts,starts[1:])):
                raise AssertionError(f'Incorrect letter stagger: {starts}')
            if any(not 250 <= b-a <= 320 for a,b in zip(starts,finishes)):
                raise AssertionError(f'Incorrect fade duration: {starts}, {finishes}')
            if not any(all(0 < alpha < 1 for alpha in f['opacities']) for f in trace):
                raise AssertionError('All five fades must overlap')
            if not any(frame['flights']==2 and frame['opacities'][0]>0 for frame in trace):
                raise AssertionError('Letter fading did not overlap the O/S separation')
            for a, b in zip(trace, trace[1:]):
                if abs(a['x'][0] - b['x'][0]) > .05 or b['x'][1] < a['x'][1] - .05:
                    raise AssertionError('J moved or O slid backwards')
                if abs((a['x'][2] - a['x'][1]) - (b['x'][2] - b['x'][1])) > .05:
                    raise AssertionError('O/S spacing changed')
            if last['x'][1] - first['x'][1] < 100:
                raise AssertionError('OS did not move far enough during typing')
            if final['state'] != 'open' or final['contentOpacity'] != '1':
                raise AssertionError(f'Product world did not settle: {final}')
            if final['visibleGlyphs'] != 8 or final['flightLayers'] != 0:
                raise AssertionError(f'Wordmark assembly did not complete cleanly: {final}')
            if not all(final['targetPathsMatch'].values()):
                raise AssertionError(f'Final J/O/S paths differ from the exact target glyph geometry: {final}')
            if any(item['opacity'] != '1' or item['width'] <= 0 or item['height'] <= 0 for item in final['letterMotion']):
                raise AssertionError(f'Animated ibidy glyphs are missing or invisible: {final}')

            evaluate("document.getElementById('products-close').click()")
            time.sleep(0.85)
            closed = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {hidden:document.getElementById('products-world').hidden,
                overflow:document.body.style.overflow,paddingRight:document.body.style.paddingRight,
                rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")
            if not closed['hidden'] or closed['overflow'] or closed['paddingRight']:
                raise AssertionError(f'Closing did not restore the page scroll/layout styles: {closed}')
            assert_same_rect(geometry['base'], closed, 'close/return focus')

            command('Emulation.setDeviceMetricsOverride', {
                'width': 390, 'height': 844, 'deviceScaleFactor': 1, 'mobile': True
            })
            time.sleep(0.2)
            mobile_base = evaluate("""(() => {
              const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();
              return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform};
            })()""")
            mx = mobile_base['rect'][0] + mobile_base['rect'][2] / 2
            my = mobile_base['rect'][1] + mobile_base['rect'][3] / 2
            command('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-color-scheme','value':'light'}]})
            evaluate("document.getElementById('dark').click()")
            dark_before=assert_palette(True)
            assert_clean_dial()
            command('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': mx, 'y': my})
            command('Input.dispatchMouseEvent', {'type': 'mousePressed', 'x': mx, 'y': my, 'button': 'left', 'clickCount': 1})
            mobile_down = evaluate("""(() => {const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform}})()""")
            assert_same_rect(mobile_base, mobile_down, 'mobile pointer down')
            command('Input.dispatchMouseEvent', {'type': 'mouseReleased', 'x': mx, 'y': my, 'button': 'left', 'clickCount': 1})
            mobile_release = evaluate("""(() => {const b=document.getElementById('products-trigger'),r=b.getBoundingClientRect();return {rect:[r.x,r.y,r.width,r.height],transform:getComputedStyle(b).transform}})()""")
            assert_same_rect(mobile_base, mobile_release, 'mobile click/scroll lock')
            time.sleep(.45)
            dark_flight=assert_palette(True)
            assert len(dark_flight['flight'])==3, dark_flight
            time.sleep(2.85)
            mobile_final = evaluate("""(() => {
              const r=document.querySelector('.world-wordmark').getBoundingClientRect();
              return {state:document.getElementById('products-world').dataset.state,
                viewport:[innerWidth,innerHeight],wordmarkRect:[r.x,r.y,r.width,r.height],
                visibleGlyphs:[...document.querySelectorAll('.wordmark-glyph')].filter(g=>getComputedStyle(g).opacity==='1').length,
                flightLayers:document.querySelectorAll('.flight-layer').length};
            })()""")
            if mobile_final['state'] != 'open' or mobile_final['visibleGlyphs'] != 8 or mobile_final['flightLayers'] != 0:
                raise AssertionError(f'Mobile wordmark assembly did not complete: {mobile_final}')
            x0, y0, ww, hh = mobile_final['wordmarkRect']
            vw, vh = mobile_final['viewport']
            if x0 < 0 or y0 < 0 or x0 + ww > vw or y0 + hh > vh:
                raise AssertionError(f'Mobile wordmark overflows the viewport: {mobile_final}')

            dark_final=assert_palette(True)
            assert evaluate("!document.getElementById('products-world').classList.contains('is-rippling')")
            # Interrupt the wave on mobile, then reopen in reduced motion.
            evaluate("document.getElementById('products-close').click()")
            time.sleep(.8)
            evaluate("document.getElementById('products-trigger').click()")
            time.sleep(.18)
            assert evaluate("document.getElementById('products-world').classList.contains('is-rippling')")
            evaluate("document.getElementById('products-close').click()")
            time.sleep(.8)
            assert evaluate("document.getElementById('products-world').hidden && !document.getElementById('products-world').classList.contains('is-rippling') && !document.body.classList.contains('products-logo-in-flight')")

            command('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-reduced-motion','value':'reduce'},{'name':'prefers-color-scheme','value':'dark'}]})
            evaluate("document.getElementById('products-close').click()")
            time.sleep(.08)
            evaluate("document.getElementById('auto').click();document.getElementById('products-trigger').click()")
            time.sleep(.1)
            auto_dark=assert_palette(True)
            command('Emulation.setEmulatedMedia', {'features':[{'name':'prefers-reduced-motion','value':'reduce'},{'name':'prefers-color-scheme','value':'light'}]})
            time.sleep(.08)
            auto_light=assert_palette(False)
            print('THEME PASS: explicit light on dark OS; explicit dark on light OS; auto dark/light while open; all flight paths and final palette match')
            print(json.dumps({'result': 'PASS', 'buttonGeometry': geometry,
                              'midMorph': {'pathChanged': True, 'opacity': mid['opacity'], 'state': mid['state']},
                              'typing': {'typingMs': typing_ms, 'fadeStartsMs': [t-first['time'] for t in starts], 'fadeFinishesMs': [t-first['time'] for t in finishes], 'frames': len(trace), 'initial': first, 'final': last},
                              'final': final, 'closed': closed, 'mobile': mobile_final}, indent=2))
    finally:
        if ws:
            try: ws.close()
            except Exception: pass
        if chrome_process:
            try:
                os.killpg(chrome_process.pid, signal.SIGTERM)
                chrome_process.wait(timeout=5)
            except Exception:
                try: os.killpg(chrome_process.pid, signal.SIGKILL)
                except Exception: pass
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    main()

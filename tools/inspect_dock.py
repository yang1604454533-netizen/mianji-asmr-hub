import time, webview
w=webview.create_window('dock-test','http://127.0.0.1:8791/',width=1400,height=900)
def js(c): return w.evaluate_js(c)
def after():
    try:
        time.sleep(4)
        print('INIT',js("JSON.stringify({n:document.querySelectorAll('.discover-card').length,count:document.querySelector('#discoverCount').textContent,titles:[...document.querySelectorAll('.discover-title')].slice(0,2).map(e=>e.textContent),desc:document.querySelector('.discover-desc')?.textContent})"), flush=True)
        js("document.querySelector('#discoverRefresh').click()")
        time.sleep(2)
        print('REFRESH',js("JSON.stringify({n:document.querySelectorAll('.discover-card').length,titles:[...document.querySelectorAll('.discover-title')].slice(0,2).map(e=>e.textContent)})"), flush=True)
        js("document.querySelector('#discoverToggle').click()")
        time.sleep(.5)
        print('COLLAPSE',js("JSON.stringify({collapsed:document.body.classList.contains('discover-collapsed'),body:document.querySelector('.discover-body').offsetHeight})"), flush=True)
        js("document.querySelector('#discoverToggle').click()")
        time.sleep(.5)
        print('EXPAND',js("JSON.stringify({collapsed:document.body.classList.contains('discover-collapsed'),h:document.querySelector('.discover-body').offsetHeight})"), flush=True)
    finally:
        w.destroy()
webview.start(after)

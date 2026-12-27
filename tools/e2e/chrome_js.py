"""Runs a test written for node + jsdom inside a real Chrome (playwright), where jsdom is not installed: the few things of node it asks for are given here, and its
JSDOM is an iframe. run(script, argv_files, base) -> what the script printed. available() says if it can be used."""


def available():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


SHIM = r"""
async ([script, files]) => {
  const lines = []; let end; const ended = new Promise((r) => { end = r; });
  const log = (...a) => { lines.push(a.join(' ')); if (/^(RESULT|SKIP|JSON)/.test(a.join(' '))) end(); };
  class JSDOM { constructor(h) { const f = document.createElement('iframe'); f.style.cssText = 'width:900px;height:900px'; document.body.appendChild(f);
    const b = /<body>([\s\S]*)<\/body>/.exec(h); f.contentDocument.body.innerHTML = b ? b[1] : h; this.window = f.contentWindow; this.window.close = () => f.remove(); } }
  const req = (n) => n === 'fs' ? { readFileSync: (p) => files[p] } : n === 'jsdom' ? { JSDOM } : {}; req.resolve = (n) => n;
  const proc = { argv: ['node', 'test'].concat(Object.keys(files)), cwd: () => '.', exit: () => end() };
  new Function('require', 'process', 'console', script)(req, proc, { log });
  await Promise.race([ended, new Promise((r) => setTimeout(r, 60000))]);
  return lines.join('\n');
}
"""


def run(script, files, base):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel='chrome', headless=True)
        except Exception:
            b = p.chromium.launch(headless=True)   # no Chrome here: the Chromium of playwright
        try:
            pg = b.new_page()
            pg.goto(base + '/wgbtest/thanks.html')
            return pg.evaluate(SHIM, [script, files])
        finally:
            b.close()

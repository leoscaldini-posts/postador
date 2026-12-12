#!/usr/bin/python3
"""Gera os slides (1080x1350, preto e dourado) de um carrossel ou estático.

  gera_slides.py conteudo/2026-12-02-11.json   -> slides/2026-12-02-11/01.jpg ...

Formato do JSON: {"slides": [ {"tipo": "capa"|"topico"|"lista"|"numero"|"comparativo"|"fim", ...} ]}
"""
import json, os, sys, subprocess, html, tempfile, shutil

BASE = os.path.dirname(os.path.abspath(__file__))
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
FFMPEG = os.path.expanduser('~/.editor-video/bin/ffmpeg')

CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px;background:#0a0a0a;overflow:hidden}
body{font-family:'Avenir Next','Helvetica Neue',Arial,sans-serif;color:#f3efe6;position:relative}
.bg{position:absolute;inset:0;background:radial-gradient(ellipse at 80% 0%,rgba(212,175,55,.16),transparent 55%),radial-gradient(ellipse at 0% 100%,rgba(212,175,55,.10),transparent 50%),#0a0a0a}
.frame{position:absolute;inset:36px;border:2px solid rgba(212,175,55,.35);border-radius:6px}
.wrap{position:absolute;inset:110px 100px 150px 100px;display:flex;flex-direction:column;justify-content:center}
.gold{background:linear-gradient(180deg,#f6e39a 0%,#d4af37 45%,#a8841f 100%);-webkit-background-clip:text;background-clip:text;color:transparent}
.kicker{font-size:30px;letter-spacing:6px;text-transform:uppercase;color:#d4af37;font-weight:600;margin-bottom:34px}
h1{font-size:96px;line-height:1.02;font-weight:800;letter-spacing:-1px}
h2{font-size:70px;line-height:1.06;font-weight:800;margin-bottom:38px}
p{font-size:40px;line-height:1.38;color:#d9d3c4}
p+p{margin-top:24px}
b{color:#f6e39a;font-weight:700}
.sub{font-size:42px;line-height:1.3;color:#cfc8b6;margin-top:44px;font-weight:500}
.num{font-size:150px;white-space:nowrap;font-weight:800;line-height:1;margin:10px 0 26px}
ul{list-style:none;margin-top:6px}
li{font-size:42px;line-height:1.3;padding:20px 0 20px 56px;position:relative;border-bottom:1px solid rgba(212,175,55,.18)}
li:last-child{border-bottom:none}
li:before{content:'';position:absolute;left:6px;top:36px;width:18px;height:18px;background:#d4af37;transform:rotate(45deg)}
.badge{display:inline-flex;align-items:center;justify-content:center;width:120px;height:120px;border:3px solid #d4af37;border-radius:50%;font-size:60px;font-weight:800;color:#d4af37;margin-bottom:36px}
.cols{display:flex;gap:28px;margin-top:10px}
.col{flex:1;border:2px solid rgba(212,175,55,.3);border-radius:14px;padding:36px 30px;background:rgba(255,255,255,.02)}
.col.win{border-color:#d4af37;background:rgba(212,175,55,.08)}
.col h3{font-size:30px;letter-spacing:3px;text-transform:uppercase;color:#bfb7a3;margin-bottom:18px;font-weight:600}
.col.win h3{color:#d4af37}
.col .v{font-size:54px;white-space:nowrap;font-weight:800;line-height:1.05;margin-bottom:16px}
.col p{font-size:32px}
.foot{position:absolute;left:100px;right:100px;bottom:80px;display:flex;justify-content:space-between;align-items:center;font-size:28px;color:#8d8675;letter-spacing:1px}
.foot .h{color:#d4af37;font-weight:600}
.arrow{font-size:28px;color:#d4af37;letter-spacing:3px}
.cta{margin-top:50px;display:inline-block;padding:26px 44px;border:2px solid #d4af37;border-radius:60px;font-size:36px;color:#f6e39a;font-weight:600;align-self:flex-start}
"""


def e(t):
    """Escapa o texto e transforma **negrito** em <b>."""
    t = html.escape(t)
    partes = t.split('**')
    return ''.join(f'<b>{p}</b>' if i % 2 else p for i, p in enumerate(partes))


def corpo(s):
    t = s['tipo']
    k = f"<div class='kicker'>{e(s['kicker'])}</div>" if s.get('kicker') else ''
    if t == 'capa':
        sub = f"<div class='sub'>{e(s['sub'])}</div>" if s.get('sub') else ''
        return f"{k}<h1 class='gold'>{e(s['titulo'])}</h1>{sub}"
    if t == 'topico':
        badge = f"<div class='badge'>{e(s['badge'])}</div>" if s.get('badge') else ''
        ps = ''.join(f'<p>{e(x)}</p>' for x in s.get('texto', []))
        return f"{badge}{k}<h2>{e(s['titulo'])}</h2>{ps}"
    if t == 'lista':
        badge = f"<div class='badge'>{e(s['badge'])}</div>" if s.get('badge') else ''
        lis = ''.join(f'<li>{e(x)}</li>' for x in s['itens'])
        return f"{badge}{k}<h2>{e(s['titulo'])}</h2><ul>{lis}</ul>"
    if t == 'numero':
        ps = ''.join(f'<p>{e(x)}</p>' for x in s.get('texto', []))
        return f"{k}<div class='num gold'>{e(s['numero'])}</div>{ps}"
    if t == 'comparativo':
        cols = ''.join(
            f"<div class='col{' win' if c.get('destaque') else ''}'><h3>{e(c['rotulo'])}</h3>"
            f"<div class='v{' gold' if c.get('destaque') else ''}'>{e(c['valor'])}</div><p>{e(c.get('nota', ''))}</p></div>"
            for c in s['colunas'])
        ps = ''.join(f'<p style="margin-top:40px">{e(x)}</p>' for x in s.get('texto', []))
        return f"{k}<h2>{e(s['titulo'])}</h2><div class='cols'>{cols}</div>{ps}"
    if t == 'fim':
        ps = ''.join(f'<p>{e(x)}</p>' for x in s.get('texto', []))
        cta = f"<div class='cta'>{e(s['cta'])}</div>" if s.get('cta') else ''
        return f"{k}<h2 class='gold'>{e(s['titulo'])}</h2>{ps}{cta}"
    raise ValueError(t)


def pagina(s, i, total):
    seta = "<span class='arrow'>ARRASTA &rarr;</span>" if i < total and total > 1 else '<span></span>'
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>"
            f"<div class='bg'></div><div class='frame'></div><div class='wrap'>{corpo(s)}</div>"
            f"<div class='foot'><span class='h'>@leoscaldini</span>{seta}</div></body></html>")


def gera(arq_json):
    dados = json.load(open(arq_json))
    nome = os.path.splitext(os.path.basename(arq_json))[0]
    saida = os.path.join(BASE, 'slides', nome)
    shutil.rmtree(saida, ignore_errors=True)
    os.makedirs(saida)
    tmp = tempfile.mkdtemp()
    slides = dados['slides']
    feitos = []
    for i, s in enumerate(slides, 1):
        h = os.path.join(tmp, f'{i:02d}.html')
        open(h, 'w').write(pagina(s, i, len(slides)))
        png = os.path.join(tmp, f'{i:02d}.png')
        subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                        f'--screenshot={png}', '--window-size=1080,1350', f'file://{h}'],
                       check=True, capture_output=True)
        jpg = os.path.join(saida, f'{i:02d}.jpg')
        subprocess.run([FFMPEG, '-loglevel', 'error', '-y', '-i', png, '-q:v', '2', jpg], check=True)
        feitos.append(jpg)
    shutil.rmtree(tmp)
    return feitos


if __name__ == '__main__':
    for a in sys.argv[1:]:
        print('\n'.join(gera(a)))

#!/usr/bin/python3
"""Artes estáticas de oferta (consórcio de imóvel Ademicon, só créditos de R$ 500 mil para cima).

Os valores seguem a tabela do Léo (todas-as-artes-consorcio.zip), que é proporcional ao crédito:
  parcela cheia = 0,564546% do crédito; parcela até contemplar = 0,36%;
  crédito liberado com lance embutido de 20% = 75,16%; parcela após contemplar = 0,486%.

  gera_ofertas.py ofertas/2026-12-04-13.json  -> slides/2026-12-04-13/01.jpg
JSON: {"modelo": "detalhe"|"tabela"|"numero", "creditos": [500000, ...], "titulo": [...], "sub": "..."}
"""
import json, os, sys, subprocess, html, tempfile, base64

BASE = os.path.dirname(os.path.abspath(__file__))
CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
FFMPEG = os.path.expanduser('~/.editor-video/bin/ffmpeg')
CASA = os.path.join(BASE, 'ofertas', 'casa.png')


def valores(c):
    from decimal import Decimal, ROUND_HALF_UP
    r = lambda f: float((Decimal(c) * Decimal(f)).quantize(Decimal('0.01'), ROUND_HALF_UP))
    return dict(credito=c, cheia=r('0.00564546'), reduzida=r('0.0036'), liberado=r('0.7516'), apos=r('0.00486'))


def brl(v, cent=True):
    s = f"{v:,.2f}" if cent else f"{v:,.0f}"
    return s.replace(',', 'X').replace('.', ',').replace('X', '.')


def grande(v):
    """R$ 1.800<sup>,00</sup>"""
    inteiro, cent = brl(v).split(',')
    return f'<span class="rs">R$</span>{inteiro}<sup>,{cent}</sup>'


def e(t):
    # *palavra* vira destaque laranja
    t = html.escape(t)
    partes = t.split('*')
    return ''.join(f'<em>{p}</em>' if k % 2 else p for k, p in enumerate(partes))


CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:1080px;height:1350px;background:#0d0d0d;overflow:hidden}
body{font-family:'Avenir Next','Helvetica Neue',Arial,sans-serif;color:#fff;position:relative}
.casa{position:absolute;top:0;right:0;width:620px;height:760px;background:url(CASA) center/cover;
  -webkit-mask-image:linear-gradient(to left,#000 55%,transparent),linear-gradient(to top,transparent,#000 40%);
  -webkit-mask-composite:source-in;opacity:.95}
.casa.full{width:1080px;height:1350px;opacity:.38;-webkit-mask-image:none;filter:blur(1px)}
.glow{position:absolute;left:-200px;bottom:-200px;width:700px;height:700px;background:radial-gradient(circle,rgba(255,122,24,.18),transparent 65%)}
.top{position:absolute;left:70px;top:80px;width:620px}
.kicker{font-size:34px;font-weight:700;margin-bottom:12px;white-space:nowrap}
h1{font-size:92px;line-height:1.0;font-weight:800;letter-spacing:-1px}
em{font-style:normal;background:linear-gradient(90deg,#ff7a18,#ffb347);-webkit-background-clip:text;color:transparent}
.risco{width:380px;height:5px;border-radius:5px;background:linear-gradient(90deg,#ff7a18,#ffb347);margin:24px 0 22px}
.sub{font-size:35px;line-height:1.3;color:#e6e6e6;font-weight:500}
.sub b{color:#ffb347}
.card{position:absolute;left:44px;right:44px;bottom:84px;border:2px solid rgba(255,255,255,.14);border-radius:30px;
  background:rgba(22,22,22,.92);padding:44px 44px}
.lbl{font-size:32px;font-weight:700;margin-bottom:12px}
.pill{display:inline-block;border-radius:18px;padding:14px 30px;background:linear-gradient(90deg,#ff7a18,#ffb347);color:#151515;
  font-weight:800;box-shadow:0 0 40px rgba(255,140,40,.45)}
.pill.big{font-size:80px;line-height:1}
.pill.mid{font-size:64px;line-height:1}
.rs{font-size:.5em;margin-right:6px}
sup{font-size:.42em;vertical-align:top;position:relative;top:.15em}
.cheia{font-size:40px;font-weight:700;text-decoration:line-through;text-decoration-color:#ff3b30;text-decoration-thickness:4px;margin:6px 0 14px}
.row{display:flex;gap:40px}
.col1{flex:1.15}.col2{flex:1;border-left:2px solid rgba(255,255,255,.12);padding-left:40px;display:flex;flex-direction:column;justify-content:center;gap:28px}
.info{font-size:28px;color:#cfcfcf;line-height:1.25}
.info b{display:block;white-space:nowrap;font-size:40px;color:#ffb347;font-weight:800;margin-top:4px}
.tags{margin-top:24px;display:flex;gap:14px;flex-wrap:wrap}
.tag{border:2px solid #ff8c28;color:#ffb347;border-radius:40px;padding:8px 22px;font-size:27px;font-weight:700}
.disc{position:absolute;left:40px;right:40px;bottom:34px;text-align:center;font-size:19px;color:#8a8a8a;white-space:nowrap}
.linha{display:flex;align-items:center;justify-content:space-between;padding:30px 0;border-bottom:2px solid rgba(255,255,255,.1)}
.linha:last-child{border-bottom:none}
.linha .c small{display:block;font-size:28px;color:#bdbdbd;margin-bottom:6px}
.linha .c b{font-size:62px;color:#ffb347;font-weight:800}
.linha .p{text-align:right}
.linha .p small{display:block;font-size:28px;color:#ddd;margin-bottom:10px}
.linha .p s{text-decoration-color:#ff3b30;text-decoration-thickness:3px}
.cta{position:absolute;left:0;right:0;bottom:78px;text-align:center;font-size:36px;font-weight:800}
.centro{position:absolute;left:70px;right:70px;top:250px}
.centro h1{font-size:104px}
.mega{font-size:150px;font-weight:900;line-height:1;margin:18px 0 8px;letter-spacing:-3px}
.lista{margin-top:30px}
.lista div{font-size:38px;padding:16px 0 16px 54px;position:relative;color:#eee}
.lista div:before{content:'✓';position:absolute;left:0;color:#ff8c28;font-weight:900}
"""


def detalhe(d):
    v = valores(d['creditos'][0])
    return f"""<div class="casa"></div><div class="glow"></div>
<div class="top"><div class="kicker">{e(d.get('kicker', 'Você quer um imóvel'))}</div>
<h1 style="font-size:80px">{'<br>'.join(e(t) for t in d['titulo'])}</h1><div class="risco"></div>
<div class="sub">{e(d.get('sub', ''))}</div></div>
<div class="card"><div class="row"><div class="col1">
<div class="lbl">Crédito de</div><div class="pill mid">{grande(v['credito'])}</div>
<div class="lbl" style="margin-top:22px">Parcela cheia</div><div class="cheia">R$ {brl(v['cheia'])}</div>
<div class="lbl">por apenas</div><div class="pill big">{grande(v['reduzida'])}<span style="font-size:34px">/mês</span></div>
<div class="lbl" style="margin-top:18px">até contemplar.</div>
<div class="tags"><span class="tag">Sem entrada</span><span class="tag">Sem taxa de adesão</span></div></div>
<div class="col2"><div class="info">Crédito liberado usando lance embutido de 20%<b>R$ {brl(v['liberado'])}</b></div>
<div class="info">Parcela após a contemplação<b>R$ {brl(v['apos'])}</b></div>
<div class="info">Use pra<b style="font-size:30px;line-height:1.3;white-space:normal">comprar, arrematar em leilão, reformar ou construir</b></div>
</div></div></div>
<div class="disc">Consórcio imobiliário Ademicon · prazo de 220 meses · custo efetivo 1,76% a.a. · simulação sujeita às regras do grupo</div>"""


def tabela(d):
    linhas = ''.join(f"""<div class="linha"><div class="c"><small>Crédito de</small><b>R$ {brl(c, False)}</b></div>
<div class="p"><small>de <s>R$ {brl(valores(c)['cheia'])}</s> por</small><span class="pill mid" style="font-size:56px">{grande(valores(c)['reduzida'])}<span style="font-size:28px">/mês</span></span></div></div>"""
                     for c in d['creditos'])
    return f"""<div class="casa"></div><div class="glow"></div>
<div class="top" style="width:640px"><div class="kicker">{e(d.get('kicker', 'Separei algumas opções pra você'))}</div>
<h1 style="font-size:78px">{'<br>'.join(e(t) for t in d['titulo'])}</h1><div class="risco"></div>
<div class="sub">{e(d.get('sub', ''))}</div></div>
<div class="card" style="bottom:140px;padding:16px 44px">{linhas}</div>
<div class="cta">{e(d.get('cta', 'Começa agora e *depois aumenta o valor*. Bora?'))}</div>
<div class="disc">Consórcio imobiliário Ademicon · parcela até a contemplação · prazo de 220 meses · sujeito às regras do grupo</div>"""


def numero(d):
    v = valores(d['creditos'][0])
    mil = f"{int(v['credito'] / 1000)} mil" if v['credito'] < 1_000_000 else (
        '1 milhão' if v['credito'] == 1_000_000 else f"{brl(v['credito'] / 1e6)} milhões")
    itens = ''.join(f'<div>{e(t)}</div>' for t in d.get('lista', [
        'Sem entrada e sem taxa de adesão', f"Lance embutido libera R$ {brl(v['liberado'], False)}",
        'Pra morar, alugar, reformar ou construir']))
    return f"""<div class="casa full"></div><div class="glow"></div>
<div class="centro"><div class="kicker">{e(d.get('kicker', 'Imóvel de alto padrão'))}</div>
<h1>{'<br>'.join(e(t) for t in d['titulo'])}</h1>
<div class="mega"><em>R$ {mil}</em></div>
<div class="sub" style="font-size:44px">por <b>R$ {brl(v['reduzida'])}/mês</b> até contemplar</div>
<div class="risco"></div><div class="lista">{itens}</div></div>
<div class="cta">{e(d.get('cta', 'Comenta *IMÓVEL* que eu te mando a simulação'))}</div>
<div class="disc">Consórcio imobiliário Ademicon · prazo de 220 meses · custo efetivo 1,76% a.a. · simulação sujeita às regras do grupo</div>"""


def gera(arq):
    d = json.load(open(arq))
    nome = os.path.splitext(os.path.basename(arq))[0]
    corpo = {'detalhe': detalhe, 'tabela': tabela, 'numero': numero}[d['modelo']](d)
    casa = 'data:image/png;base64,' + base64.b64encode(open(CASA, 'rb').read()).decode()
    pag = f"<!doctype html><html><head><meta charset=utf-8><style>{CSS.replace('CASA', casa)}</style></head><body>{corpo}</body></html>"
    saida = os.path.join(BASE, 'slides', nome)
    os.makedirs(saida, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        h = os.path.join(tmp, 'p.html'); open(h, 'w').write(pag)
        png = os.path.join(tmp, 'p.png')
        subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1',
                        f'--screenshot={png}', '--window-size=1080,1350', f'file://{h}'], check=True, capture_output=True)
        jpg = os.path.join(saida, '01.jpg')
        subprocess.run([FFMPEG, '-loglevel', 'error', '-y', '-i', png, '-q:v', '2', jpg], check=True)
    return [jpg]


if __name__ == '__main__':
    for a in sys.argv[1:]:
        print(gera(a))

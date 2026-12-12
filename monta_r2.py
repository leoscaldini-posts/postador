#!/usr/bin/python3
"""2ª rodada: versões tela cheia dos mesmos cortes, com legendas e posts novos.

Lê ~/postador-ig/rascunhos-r2/*.json, copia (hardlink) os vídeos para videos/<aula>-tc/,
gera os slides e encaixa na fila a partir do dia seguinte ao último item, na mesma
ordem da 1ª rodada. Reel às 6h/16h, post dele às 11h/20h. Não duplica.

  monta_r2.py          monta de verdade
  monta_r2.py --seco   só mostra o que faria (não gera slides nem mexe na fila)
"""
import json, os, glob, datetime, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = os.path.dirname(os.path.abspath(__file__))
FILA = os.path.join(BASE, 'fila.json')
RASC = os.path.expanduser('~/postador-ig/rascunhos-r2')
SECO = '--seco' in sys.argv
TZ = '-03:00'

fila = json.load(open(FILA))
ja = {a for i in fila for a in i['arquivos']}
ultimo = max(datetime.date.fromisoformat(i['quando'][:10]) for i in fila)
dia = ultimo + datetime.timedelta(days=1)

# mesma ordem da 1ª rodada
ordem = [os.path.basename(i['arquivos'][0]) for i in fila if i['tipo'] == 'reel']
rascs = []
for r in glob.glob(os.path.join(RASC, '*.json')):
    d = json.load(open(r))
    orig = os.path.basename(d['reel']).replace('-TELA-CHEIA', '')
    rascs.append((ordem.index(orig) if orig in ordem else 999, r, d))
rascs.sort()

if not SECO:
    import gera_slides

pares = [(6, 11), (16, 20)]
slot = novos = 0
for _, r, d in rascs:
    aula = os.path.basename(os.path.dirname(os.path.dirname(d['reel'])))
    rel = f"videos/{aula}-tc/{os.path.basename(d['reel'])}"
    if rel in ja:
        continue
    if not os.path.exists(d['reel']):
        print('FALTA VIDEO', r); continue
    hr, hp = pares[slot % 2]
    nome_post = f"{dia.isoformat()}-{hp:02d}"
    if SECO:
        slides = [f"slides/{nome_post}/{k + 1:02d}.jpg" for k in range(len(d['post']['slides']))]
    else:
        os.makedirs(os.path.join(BASE, os.path.dirname(rel)), exist_ok=True)
        if not os.path.exists(os.path.join(BASE, rel)):
            os.link(d['reel'], os.path.join(BASE, rel))
        cj = os.path.join(BASE, 'conteudo', nome_post + '.json')
        os.makedirs(os.path.dirname(cj), exist_ok=True)
        json.dump({'slides': d['post']['slides']}, open(cj, 'w'), ensure_ascii=False, indent=1)
        slides = [os.path.relpath(s, BASE) for s in gera_slides.gera(cj)]
    tipo = 'imagem' if d['post']['tipo'] == 'imagem' or len(slides) == 1 else 'carrossel'
    fila.append(dict(id=f"{dia.isoformat()}-{hr:02d}", quando=f"{dia.isoformat()}T{hr:02d}:00:00{TZ}", tipo='reel',
                     titulo=d['titulo'], arquivos=[rel], legenda=d['legenda_reel'], status='pendente',
                     origem='r2/' + os.path.basename(r)))
    fila.append(dict(id=nome_post, quando=f"{dia.isoformat()}T{hp:02d}:00:00{TZ}", tipo=tipo,
                     titulo=d['post']['titulo'], arquivos=slides, legenda=d['post']['legenda'], status='pendente',
                     origem='r2/' + os.path.basename(r)))
    novos += 1
    slot += 1
    if slot % 2 == 0:
        dia += datetime.timedelta(days=1)

if not SECO:
    json.dump(fila, open(FILA, 'w'), ensure_ascii=False, indent=1)
print(f"{novos} reels {'seriam ' if SECO else ''}enfileirados; fila vai até {fila[-1]['quando'][:10]}")

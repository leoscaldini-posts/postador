#!/usr/bin/python3
"""Reels de TESTE (só não seguidores; o Instagram libera para os seguidores se forem bem).

Lê ~/postador-ig/cortes_texto.json (ordem de postagem) e ~/postador-ig/legendas-teste/*.json
({id: legenda | null}), e põe na fila 10 por dia nos horários abaixo, a partir do dia seguinte
ao último teste já enfileirado (ou de amanhã). O vídeo fica numa release do GitHub
(release:testes-N/<id>.mp4). Cortes sem legenda (null) ficam de fora. Não duplica.

  monta_testes.py [--seco] [--desde AAAA-MM-DD]
"""
import json, os, glob, datetime, sys, re, unicodedata

BASE = os.path.dirname(os.path.abspath(__file__))
FILA = os.path.join(BASE, 'fila.json')
H = os.path.expanduser('~/postador-ig')
HORAS = ['07:00', '08:30', '10:00', '12:30', '14:00', '15:30', '17:30', '19:00', '21:30', '23:00']
POR_RELEASE = 900  # igual ao sobe_testes.py

fila = json.load(open(FILA))
cortes = json.load(open(os.path.join(H, 'cortes_texto.json')))
leg = {}
for f in glob.glob(os.path.join(H, 'legendas-teste', '*.json')):
    leg.update(json.load(open(f)))

# Regra de ouro (dez/2026): público = comprador/investidor de imóvel. Só entra corte classificado
# numa das 5 teses (~/postador-ig/teses_cortes.json: {id: {tese, gancho, legenda}}), com o vídeo
# já com o gancho "Você que..." (ganchos/<id>-h.mp4, via gancho_novo.py). Nada de ConstruBlack nem fala de vendedor.
TS = json.load(open(os.path.join(H, 'teses_cortes.json')))
leg = {k: v['legenda'] for k, v in TS.items() if v.get('tese') not in (None, 'descartar')}
EXC = os.path.expanduser('~/EDIT-IA-PRO/estudio-cortes/excluidos.txt')
excluidos = {l.strip() for l in open(EXC)} if os.path.exists(EXC) else set()
PROIBIDO = re.compile(r'constru ?black|\bcrm\b|conaproc|comiss|consultor|vendedor|corretor|palestra|time de vendas|captar')
def proibido(c):
    t = unicodedata.normalize('NFKD', c['texto'] + ' ' + (leg.get(c['id']) or '')).encode('ascii', 'ignore').decode().lower()
    return c['arquivo'] in excluidos or bool(PROIBIDO.search(t))

ja = {i.get('corte') for i in fila if i['tipo'] == 'reel_teste'}
testes = [i for i in fila if i['tipo'] == 'reel_teste' and i['status'] != 'removido']
if '--desde' in sys.argv:
    dia = datetime.date.fromisoformat(sys.argv[sys.argv.index('--desde') + 1]); slot = 0
elif testes:
    ult = max(i['quando'] for i in testes)
    dia = datetime.date.fromisoformat(ult[:10]); slot = HORAS.index(ult[11:16]) + 1
else:
    dia = datetime.date.today() + datetime.timedelta(days=1); slot = 0

novos = sem_leg = repetidos = 0
legs_usadas = {i['legenda'] for i in fila if i['tipo'] == 'reel_teste'}
vistos = {' '.join(c['texto'].lower().split()) for c in cortes if c['id'] in ja}
for k, c in enumerate(cortes):
    if c['id'] in ja:
        continue
    chave = ' '.join(c['texto'].lower().split())
    if chave in vistos:  # mesma fala em dois vídeos de origem: posta uma vez só
        repetidos += 1; continue
    if not leg.get(c['id']):
        sem_leg += 1; continue
    if proibido(c):
        sem_leg += 1; continue
    if leg[c['id']] in legs_usadas:  # mesmo trecho cortado de dois vídeos
        repetidos += 1; continue
    if slot >= len(HORAS):
        dia += datetime.timedelta(days=1); slot = 0
    hh = HORAS[slot]
    fila.append(dict(id=f"{dia.isoformat()}-t{hh.replace(':', '')}", quando=f"{dia.isoformat()}T{hh}:00-03:00",
                     tipo='reel_teste', titulo=c['origem'][:60], corte=c['id'],
                     arquivos=[f"release:testes-h/{c['id']}-h.mp4"],
                     legenda=leg[c['id']], tese=TS[c['id']]['tese'], status='pendente'))
    vistos.add(chave); legs_usadas.add(leg[c['id']])
    novos += 1; slot += 1

fila.sort(key=lambda i: i['quando'])
if '--seco' not in sys.argv:
    json.dump(fila, open(FILA, 'w'), ensure_ascii=False, indent=1)
ult = max((i['quando'] for i in testes), default='-')
print(f"{novos} reels de teste {'seriam ' if '--seco' in sys.argv else ''}enfileirados "
      f"({sem_leg} sem legenda e {repetidos} repetidos ficaram de fora); testes vão até {ult[:10]}")

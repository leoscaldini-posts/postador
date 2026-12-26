"""Responde quem comenta "EU QUERO" (ou a palavra de uma campanha extra, como MÁQUINA) nos posts do Instagram.

Para cada comentário novo com "eu quero" (sem ligar para maiúscula/acento):
  1. manda um direct (resposta privada ao comentário) pedindo nome, e-mail e telefone;
  2. responde o comentário em público ("te mandei no direct").
Cada comentário é atendido uma vez só (respondidos.json guarda os IDs).
O Instagram só deixa mandar a resposta privada até 7 dias depois do comentário.
"""
import json, os, random, unicodedata, datetime

import postar
from postar import api, log, IG, CFG, BASE, TZ

CTA = CFG.get('cta', {})
ARQ = os.path.join(BASE, 'respondidos.json')
PAGE = CFG['page_id']


def normaliza(txt):
    txt = unicodedata.normalize('NFKD', txt or '').encode('ascii', 'ignore').decode().lower()
    return ' '.join(''.join(c if c.isalnum() else ' ' for c in txt).split())


def quer(txt, camp=None):
    camp = CTA if camp is None else camp
    t = normaliza(txt)
    if camp.get('max_palavras'):  # palavra comum: só vale palavra inteira, em comentário curto
        ps = t.split()
        return len(ps) <= camp['max_palavras'] and any(normaliza(p) in ps for p in camp.get('palavras', []))
    return any(normaliza(p) in t or normaliza(p).replace(' ', '') in t.replace(' ', '') for p in camp.get('palavras', ['eu quero']))


def campanha(txt):
    """Campanhas extras (cta.extras, ex.: MÁQUINA da historinha) vêm antes da principal (EU QUERO)."""
    for camp in CTA.get('extras', []):
        if camp.get('ativo', True) and quer(txt, camp):
            return camp
    if CTA.get('ativo') and quer(txt):
        return CTA
    return None


def carrega():
    return json.load(open(ARQ)) if os.path.exists(ARQ) else {}


def salva(feitos):
    # guarda só os últimos 30 dias (o Instagram não deixa responder depois de 7)
    corte = (datetime.datetime.now(TZ) - datetime.timedelta(days=30)).isoformat()
    feitos = {k: v for k, v in feitos.items() if v.get('em', '') >= corte}
    json.dump(feitos, open(ARQ, 'w'), ensure_ascii=False, indent=0)


def pagina(path, campos):
    """Lê todas as páginas de uma listagem da Graph API."""
    r = api(path, campos, 'GET')
    dados = r.get('data', [])
    while r.get('paging', {}).get('next') and len(dados) < 1000:
        r = json.load(postar.urllib.request.urlopen(r['paging']['next'], timeout=60))
        dados += r.get('data', [])
    return dados


def manda_direct(comentario_id, texto):
    rec = json.dumps({'comment_id': comentario_id})
    msg = json.dumps({'text': texto})
    return api(f"{IG}/messages", {'recipient': rec, 'message': msg})


def roda(limite=60):
    if not CTA.get('ativo') and not any(c.get('ativo', True) for c in CTA.get('extras', [])):
        return
    agora = datetime.datetime.now(datetime.timezone.utc)
    feitos = carrega()
    eu = CTA.get('meu_usuario', 'leoscaldini')
    enviados = 0

    midias = api(f"{IG}/media", {'fields': 'id,timestamp,comments_count', 'limit': 100}, 'GET')['data']
    for m in midias:
        ts = datetime.datetime.strptime(m['timestamp'], '%Y-%m-%dT%H:%M:%S%z')
        if agora - ts > datetime.timedelta(days=8) or not m.get('comments_count'):
            continue
        for c in pagina(f"{m['id']}/comments", {'fields': 'id,text,timestamp,username', 'limit': 50}):
            cid = c['id']
            if cid in feitos or c.get('username') == eu:
                continue
            camp = campanha(c.get('text'))
            if not camp:
                continue
            inicio = camp.get('desde', '')  # só atende comentários feitos depois que a campanha começou
            cts = datetime.datetime.strptime(c['timestamp'], '%Y-%m-%dT%H:%M:%S%z')
            if inicio and cts < datetime.datetime.fromisoformat(inicio):
                continue
            if agora - cts > datetime.timedelta(days=7):
                continue
            reg = {'em': datetime.datetime.now(TZ).isoformat(timespec='seconds'), 'midia': m['id'], 'usuario': c.get('username'), 'texto': (c.get('text') or '')[:200], 'campanha': camp.get('nome', 'eu quero')}
            try:
                manda_direct(cid, camp['direct'].replace('{link}', camp.get('link', '')))
                reg['dm'] = 'ok'
            except Exception as e:
                reg['dm'] = 'erro'
                reg['erro'] = str(e)[:300]
            try:
                api(f"{cid}/replies", {'message': random.choice(camp.get('respostas_publicas') or CTA['respostas_publicas'])})
                reg['publico'] = 'ok'
            except Exception as e:
                reg['publico'] = 'erro'
                reg['erro_publico'] = str(e)[:300]
            feitos[cid] = reg
            salva(feitos)
            enviados += 1
            log(f"responder: comentário {cid} -> direct {reg['dm']}, resposta {reg['publico']}"
                + (f" ({reg.get('erro', '')[:150]})" if reg['dm'] == 'erro' else ''))
            if enviados >= limite:
                return
    if not enviados:
        print('responder: nenhum comentário novo com a palavra-chave')

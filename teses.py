#!/usr/bin/python3
"""Testes por tese (regra de ouro do Léo: público = comprador/investidor de imóvel).

Teses: leilao, revenda_cota, aluguel_normal, aluguel_temporada, sair_aluguel.
- Toda rodada: reorganiza os reels de teste futuros pra que cada bloco de 10 misture as teses
  (a vencedora entra 2x por rodada, as outras 1x; a perdedora sai).
- A cada 48h: mede os testes publicados há 48h–10 dias. Sucesso NÃO é view:
    pontos = (salvamentos + 1,5×compartilhamentos + 3×comentários "IMÓVEL"/"QUERO" + 2×seguidores) / alcance × 1000
  A tese com mais pontos vira vencedora (ganha mais horários); a de menos pontos morre
  (os testes pendentes dela ficam 'pausado'), sempre sobrando pelo menos 2 teses vivas.
- Grava o placar em relatorio_teses.md e o estado em teses.json.

  python3 teses.py            -> só mostra o placar e o plano (não grava)
"""
import json, os, re, sys, datetime, collections

BASE = os.path.dirname(os.path.abspath(__file__))
ESTADO = os.path.join(BASE, 'teses.json')
RELATORIO = os.path.join(BASE, 'relatorio_teses.md')
TESES = ['leilao', 'revenda_cota', 'aluguel_normal', 'aluguel_temporada', 'sair_aluguel']
NOME = {'leilao': 'Leilão', 'revenda_cota': 'Revenda de cota', 'aluguel_normal': 'Aluguel normal',
        'aluguel_temporada': 'Aluguel por temporada', 'sair_aluguel': 'Sair do aluguel'}
TZ = datetime.timezone(datetime.timedelta(hours=-3))
PALAVRA = re.compile(r'im[oó]vel|quero', re.I)
MIN_POR_TESE = 2  # testes medidos pra tese entrar na disputa


def estado():
    if os.path.exists(ESTADO):
        return json.load(open(ESTADO))
    return {'mortas': [], 'vencedora': None, 'ultima_decisao': None, 'historico': []}


def metricas(api, item):
    """Insights do reel (cacheados no item por 6h)."""
    m = item.get('metricas') or {}
    agora = datetime.datetime.now(TZ)
    if m.get('em') and not m.get('sem_insights') and agora - datetime.datetime.fromisoformat(m['em']) < datetime.timedelta(hours=6):
        return m
    pid = item['post_id']
    vals = {}
    for lista in ('reach,saved,shares',):  # 'follows' não existe por reel na API
        try:
            for d in api(f'{pid}/insights', {'metric': lista}, 'GET')['data']:
                vals[d['name']] = d['values'][0]['value'] if d.get('values') else d.get('total_value', {}).get('value', 0)
            break
        except Exception:
            continue
    chave = 0
    try:
        r = api(f'{pid}/comments', {'fields': 'text,username', 'limit': 100}, 'GET')
        chave = sum(1 for c in r.get('data', []) if PALAVRA.search(c.get('text') or '') and c.get('username') != 'leoscaldini')
    except Exception:
        pass
    m = dict(alcance=vals.get('reach', 0), salvos=vals.get('saved', 0), compart=vals.get('shares', 0),
             seguidores=vals.get('follows', 0), comentarios_chave=chave, em=agora.isoformat(timespec='seconds'))
    if not vals:  # app sem instagram_manage_insights: só dá pra contar os comentários IMÓVEL/QUERO
        m['sem_insights'] = True
        m['pontos'] = float(chave)
    else:
        m['pontos'] = round((m['salvos'] + 1.5 * m['compart'] + 3 * m['comentarios_chave'] + 2 * m['seguidores'])
                            / max(m['alcance'], 1) * 1000, 2)
    item['metricas'] = m
    return m


def placar(fila, api):
    agora = datetime.datetime.now(TZ)
    por = collections.defaultdict(list)
    for i in fila:
        if i['tipo'] != 'reel_teste' or i['status'] != 'publicado' or not i.get('tese') or not i.get('post_id'):
            continue
        idade = agora - datetime.datetime.fromisoformat(i['publicado_em'])
        if datetime.timedelta(hours=48) <= idade <= datetime.timedelta(days=10):
            try:
                por[i['tese']].append(metricas(api, i))
            except Exception:
                pass
    out = {}
    for t, ms in por.items():
        soma = lambda k: sum(m[k] for m in ms)
        out[t] = dict(n=len(ms), pontos=round(sum(m['pontos'] for m in ms) / len(ms), 2), alcance=soma('alcance'),
                      salvos=soma('salvos'), compart=soma('compart'), comentarios_chave=soma('comentarios_chave'),
                      seguidores=soma('seguidores'))
    return out


def decide(fila, est, api, log=print):
    agora = datetime.datetime.now(TZ)
    if est.get('ultima_decisao') and agora - datetime.datetime.fromisoformat(est['ultima_decisao']) < datetime.timedelta(hours=48):
        return False
    p = placar(fila, api)
    vivas = [t for t in TESES if t not in est['mortas']]
    aptas = sorted((t for t in vivas if p.get(t, {}).get('n', 0) >= MIN_POR_TESE), key=lambda t: p[t]['pontos'], reverse=True)
    if len(aptas) < 2:
        return False
    venc, perd = aptas[0], aptas[-1]
    morta = None
    if len(vivas) > 2 and p[perd]['pontos'] < p[venc]['pontos']:
        morta = perd
        est['mortas'].append(perd)
        for i in fila:
            if i['tipo'] == 'reel_teste' and i['status'] == 'pendente' and i.get('tese') == perd:
                i.update(status='pausado', motivo=f'tese perdedora em {agora:%d/%m}')
    est['vencedora'] = venc
    est['ultima_decisao'] = agora.isoformat(timespec='seconds')
    est['historico'].append(dict(em=est['ultima_decisao'], vencedora=venc, morta=morta, placar=p))
    log(f'teses: vencedora {venc}' + (f', morta {morta}' if morta else ''))
    return True


def replaneja(fila, est):
    """Redistribui os horários futuros dos testes pendentes alternando as teses."""
    agora = datetime.datetime.now(TZ) + datetime.timedelta(minutes=10)
    futuros = [i for i in fila if i['tipo'] == 'reel_teste' and i['status'] == 'pendente'
               and datetime.datetime.fromisoformat(i['quando']) > agora]
    if not futuros:
        return
    slots = sorted(i['quando'] for i in futuros)
    filas = collections.OrderedDict()
    for t in TESES:
        if t in est['mortas']:
            continue
        filas[t] = sorted((i for i in futuros if i.get('tese') == t), key=lambda i: (i.get('ordem', 0), i['quando']))
    sem = [i for i in futuros if i.get('tese') not in filas]
    for i in sem:  # sem tese ou de tese morta não entra mais
        i.update(status='pausado', motivo=i.get('motivo') or 'sem tese viva')
    # Escolhe tese por horário: no mesmo dia, a que tem menos testes (publicados + já planejados),
    # a vencedora vale 2x; empate -> a usada há mais tempo. Assim cada rodada continua de onde parou
    # (antes o 1º horário futuro ia sempre pra mesma tese e saíam 7 de leilão seguidos).
    venc = est.get('vencedora') if est.get('vencedora') in filas else None
    por_dia = collections.defaultdict(collections.Counter)
    ultimo = {t: '' for t in filas}
    for i in fila:
        if i['tipo'] == 'reel_teste' and i['status'] == 'publicado' and i.get('tese') in filas:
            q = i.get('publicado_em') or i['quando']
            por_dia[q[:10]][i['tese']] += 1
            ultimo[i['tese']] = max(ultimo[i['tese']], q)
    ordem = []
    for q in slots:
        vivas = [t for t in filas if filas[t]]
        if not vivas:
            break
        t = min(vivas, key=lambda t: (por_dia[q[:10]][t] / (2 if t == venc else 1), ultimo[t], TESES.index(t)))
        ordem.append(filas[t].pop(0))
        por_dia[q[:10]][t] += 1
        ultimo[t] = q
    for q, i in zip(slots, ordem):
        i['quando'] = q
    fila.sort(key=lambda i: i['quando'])


def relatorio(fila, est, api):
    p = placar(fila, api) if api else {}
    pend = collections.Counter(i.get('tese') for i in fila if i['tipo'] == 'reel_teste' and i['status'] == 'pendente')
    ult = max((i['quando'] for i in fila if i['tipo'] == 'reel_teste' and i['status'] == 'pendente'), default='-')
    L = [f"# Testes por tese\n\nAtualizado {datetime.datetime.now(TZ):%d/%m %H:%M}. "
         "Pontos = (salvos + 1,5×compart. + 3×coment. IMÓVEL/QUERO + 2×seguidores) por mil de alcance. Views não contam.\n",
         f"Vencedora atual: **{NOME.get(est.get('vencedora'), '-')}** · Mortas: {', '.join(NOME[t] for t in est['mortas']) or 'nenhuma'}"
         f" · Testes na fila até {ult[:10]}\n",
         ("\n⚠️ Sem permissão de insights (instagram_manage_insights): por enquanto os pontos são só os comentários IMÓVEL/QUERO.\n"
          if any(i.get('metricas', {}).get('sem_insights') for i in fila) else ''),
         "| Tese | Medidos (48h+) | Pontos | Alcance | Salvos | Compart. | Coment. chave | Seguidores | Na fila |",
         "|---|---|---|---|---|---|---|---|---|"]
    for t in TESES:
        x = p.get(t, {})
        L.append(f"| {NOME[t]}{' ✝' if t in est['mortas'] else ''}{' 🏆' if t == est.get('vencedora') else ''} | {x.get('n', 0)} | "
                 f"{x.get('pontos', '-')} | {x.get('alcance', 0)} | {x.get('salvos', 0)} | {x.get('compart', 0)} | "
                 f"{x.get('comentarios_chave', 0)} | {x.get('seguidores', 0)} | {pend.get(t, 0)} |")
    if est['historico']:
        L.append('\n## Decisões\n')
        for h in est['historico']:
            L.append(f"- {h['em'][:16]}: vencedora {NOME[h['vencedora']]}" + (f", morta {NOME[h['morta']]}" if h.get('morta') else ''))
    open(RELATORIO, 'w').write('\n'.join(L) + '\n')


def roda(fila, api, log=print):
    est = estado()
    decide(fila, est, api, log)
    replaneja(fila, est)
    json.dump(est, open(ESTADO, 'w'), ensure_ascii=False, indent=1)
    try:
        relatorio(fila, est, api)
    except Exception as e:
        log(f'teses: relatorio falhou {str(e)[:200]}')


if __name__ == '__main__':
    fila = json.load(open(os.path.join(BASE, 'fila.json')))
    est = estado()
    replaneja(fila, est)
    t = [i for i in fila if i['tipo'] == 'reel_teste' and i['status'] == 'pendente']
    dias = collections.defaultdict(list)
    for i in t:
        dias[i['quando'][:10]].append(i.get('tese'))
    for d, ts in sorted(dias.items()):
        print(d, dict(collections.Counter(ts)))

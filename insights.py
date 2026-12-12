#!/usr/bin/python3
"""Relatório diário do perfil @leoscaldini (o dia de ontem, em horário de Brasília).

- Conta: alcance, contas engajadas, interações, salvos, compartilhamentos, comentários, views,
  visitas ao perfil, cliques no link, seguidores ganhos — comparado com a média dos 7 dias antes.
- Cada post publicado ontem pelo postador (reel, teste, carrossel, estático, oferta) com as métricas dele.
- Placar das teses (sucesso = salvos, compart., comentários IMÓVEL/QUERO por mil de alcance — não views).
- Pedidos EU QUERO recebidos ontem.
- Público: % de homens 35-44 e % SP/São José dos Campos entre seguidores e entre quem engajou no mês.
- Leituras automáticas do que funcionou.

  python3 insights.py            -> grava insights/AAAA-MM-DD.md e imprime o caminho
"""
import json, os, sys, datetime, collections, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, 'config.json')))
TOKEN = os.environ.get('IG_PAGE_TOKEN') or CFG.get('page_token')
IG = CFG['ig_user_id']
G = 'https://graph.facebook.com/v21.0'
TZ = datetime.timezone(datetime.timedelta(hours=-3))
PASTA = os.path.join(BASE, 'insights')
NOME_TESE = {'leilao': 'Leilão', 'revenda_cota': 'Revenda de cota', 'aluguel_normal': 'Aluguel normal',
             'aluguel_temporada': 'Aluguel por temporada', 'sair_aluguel': 'Sair do aluguel'}
NOME_TIPO = {'reel': 'Reel', 'reel_teste': 'Teste', 'carrossel': 'Carrossel', 'imagem': 'Estático'}
CONTA = ['reach', 'accounts_engaged', 'total_interactions', 'saves', 'shares', 'comments', 'likes',
         'views', 'profile_views', 'profile_links_taps']
ROTULO = {'reach': 'Alcance', 'accounts_engaged': 'Contas engajadas', 'total_interactions': 'Interações',
          'saves': 'Salvamentos', 'shares': 'Compartilhamentos', 'comments': 'Comentários', 'likes': 'Curtidas',
          'views': 'Visualizações', 'profile_views': 'Visitas ao perfil', 'profile_links_taps': 'Cliques no link do perfil',
          'seguidores': 'Seguidores novos (Meta; pode chegar com 1 dia de atraso)'}


def api(path, **p):
    p['access_token'] = TOKEN
    try:
        return json.load(urllib.request.urlopen(f"{G}/{path}?{urllib.parse.urlencode(p)}", timeout=60))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()[:300])


def meia_noite(d):
    return int(datetime.datetime(d.year, d.month, d.day, tzinfo=TZ).timestamp())


def conta_dia(d):
    """Métricas da conta num dia (BRT)."""
    out = {}
    try:
        r = api(f'{IG}/insights', metric=','.join(CONTA), period='day', metric_type='total_value',
                since=meia_noite(d), until=meia_noite(d + datetime.timedelta(days=1)))
        for x in r['data']:
            out[x['name']] = x.get('total_value', {}).get('value', 0)
    except Exception:
        pass
    return out


def seguidores_por_dia():
    """follower_count = seguidores novos por dia (a API só guarda os últimos 30 dias)."""
    hoje = datetime.datetime.now(TZ).date()
    r = api(f'{IG}/insights', metric='follower_count', period='day',
            since=meia_noite(hoje - datetime.timedelta(days=9)), until=meia_noite(hoje))
    out = {}
    for v in r['data'][0]['values']:
        # end_time 08:00 UTC = fim do dia anterior em horário do Pacífico; aproxima pro dia BRT anterior
        dia = (datetime.datetime.fromisoformat(v['end_time'].replace('+0000', '+00:00')) - datetime.timedelta(hours=12)).date()
        out[dia] = v['value']
    return out


def media(item):
    pid = item['post_id']
    m = {}
    for lista in ('reach,saved,shares,comments,likes,total_interactions,views', 'reach,saved,shares,comments,likes,total_interactions'):
        try:
            for x in api(f'{pid}/insights', metric=lista)['data']:
                m[x['name']] = x['values'][0]['value'] if x.get('values') else x.get('total_value', {}).get('value', 0)
            break
        except Exception:
            continue
    chave = 0
    try:
        import re
        r = api(f'{pid}/comments', fields='text,username', limit=100)
        chave = sum(1 for c in r.get('data', []) if re.search(r'im[oó]vel|quero', c.get('text') or '', re.I)
                    and c.get('username') != 'leoscaldini')
    except Exception:
        pass
    m['chave'] = chave
    alc = max(m.get('reach', 0), 1)
    m['pontos'] = round((m.get('saved', 0) + 1.5 * m.get('shares', 0) + 3 * chave) / alc * 1000, 1)
    return m


def demografia(metrica, extra):
    out = {}
    for b in ('age,gender', 'city'):
        try:
            r = api(f'{IG}/insights', metric=metrica, period='lifetime', metric_type='total_value', breakdown=b, **extra)
            res = r['data'][0]['total_value']['breakdowns'][0]['results']
            out[b] = {tuple(x['dimension_values']): x['value'] for x in res}
        except Exception:
            out[b] = {}
    return out


def publico(dem):
    ag, ci = dem.get('age,gender', {}), dem.get('city', {})
    tot = sum(ag.values()) or 0
    h3544 = sum(v for k, v in ag.items() if k[0] == '35-44' and k[1] == 'M')
    homens = sum(v for k, v in ag.items() if k[1] == 'M')
    totc = sum(ci.values()) or 0
    sp = sum(v for k, v in ci.items() if k[0].startswith('São Paulo, São Paulo'))
    sjc = sum(v for k, v in ci.items() if k[0].startswith('São José dos Campos'))
    pc = lambda a, b: f"{a / b * 100:.0f}%" if b else '-'
    return dict(total=tot, h3544=pc(h3544, tot), homens=pc(homens, tot), sp=pc(sp, totc), sjc=pc(sjc, totc),
                top=sorted(ci.items(), key=lambda x: -x[1])[:3])


def fmt(n):
    return f"{n:,.0f}".replace(',', '.') if isinstance(n, (int, float)) else str(n)


def variacao(v, base):
    if not base:
        return ''
    d = (v - base) / base * 100
    return f" ({'▲' if d >= 0 else '▼'} {abs(d):.0f}% vs média 7d)"


def main():
    hoje = datetime.datetime.now(TZ).date()
    ontem = hoje - datetime.timedelta(days=1)
    perfil = api(IG, fields='followers_count,media_count')
    snap_f = os.path.join(BASE, 'insights', 'seguidores.json')
    snap = json.load(open(snap_f)) if os.path.exists(snap_f) else {}
    snap[hoje.isoformat()] = perfil.get('followers_count')
    os.makedirs(os.path.dirname(snap_f), exist_ok=True)
    json.dump(dict(sorted(snap.items())[-120:]), open(snap_f, 'w'), indent=0)
    ant = [d for d in snap if d < hoje.isoformat()]
    saldo = perfil['followers_count'] - snap[max(ant)] if ant else None
    saldo7 = perfil['followers_count'] - snap[min(d for d in ant if d >= (hoje - datetime.timedelta(days=7)).isoformat())] \
        if any(d >= (hoje - datetime.timedelta(days=7)).isoformat() for d in ant) else None
    c = conta_dia(ontem)
    semana = [conta_dia(ontem - datetime.timedelta(days=i)) for i in range(1, 8)]
    base = {k: sum(s.get(k, 0) for s in semana) / max(sum(1 for s in semana if s), 1) for k in CONTA}
    try:
        seg = seguidores_por_dia()
        c['seguidores'] = seg.get(ontem, 0)
        base['seguidores'] = sum(seg.get(ontem - datetime.timedelta(days=i), 0) for i in range(1, 8)) / 7
    except Exception:
        pass

    fila = json.load(open(os.path.join(BASE, 'fila.json')))
    posts = [i for i in fila if i.get('status') == 'publicado' and i.get('post_id')
             and i.get('publicado_em', '')[:10] == ontem.isoformat()]
    linhas = []
    for i in sorted(posts, key=lambda i: i['publicado_em']):
        m = media(i)
        linhas.append((i, m))

    try:
        resp = json.load(open(os.path.join(BASE, 'respondidos.json')))
        itens = resp.values() if isinstance(resp, dict) else resp
        pedidos = [r for r in itens if isinstance(r, dict) and str(r.get('em', r.get('quando', '')))[:10] == ontem.isoformat()]
    except Exception:
        pedidos = []

    seguidores_dem = publico(demografia('follower_demographics', {}))
    engajado_dem = publico(demografia('engaged_audience_demographics', {'timeframe': 'this_month'}))

    L = [f"# Insights do @leoscaldini — {ontem:%d/%m/%Y}", '',
         f"**{fmt(perfil.get('followers_count'))} seguidores**"
         + (f" · saldo desde o último relatório: **{saldo:+d}**" if saldo is not None else '')
         + (f" · em 7 dias: **{saldo7:+d}**" if saldo7 is not None else '')
         + (' _(seguiu − deixou de seguir)_' if saldo is not None else ''), '',
         '## Perfil ontem', '', '| Métrica | Ontem | Média 7 dias |', '|---|---|---|']
    for k in CONTA + ['seguidores']:
        if k in c:
            L.append(f"| {ROTULO[k]} | **{fmt(c[k])}**{variacao(c[k], base.get(k)).replace(' vs média 7d', '')} | {fmt(base.get(k, 0))} |")

    L += ['', f'## Posts de ontem ({len(linhas)})', '']
    if linhas:
        L += ['| Hora | Tipo | Tese | Alcance | Views | Salvos | Compart. | Coment. | IMÓVEL/QUERO | Pontos |',
              '|---|---|---|---|---|---|---|---|---|---|']
        for i, m in linhas:
            nome = (i.get('gancho') or i.get('titulo') or i['id'])[:45]
            L.append(f"| {i['publicado_em'][11:16]} | [{NOME_TIPO.get(i['tipo'], i['tipo'])}]({i.get('link', '')}) {nome} | "
                     f"{NOME_TESE.get(i.get('tese'), '-')} | {fmt(m.get('reach', 0))} | {fmt(m.get('views', '-'))} | "
                     f"{m.get('saved', 0)} | {m.get('shares', 0)} | {m.get('comments', 0)} | {m['chave']} | {m['pontos']} |")
        L.append('\n_Pontos = (salvos + 1,5×compart. + 3×coment. IMÓVEL/QUERO) por mil de alcance. Views não contam._')
    else:
        L.append('Nenhum post publicado ontem pelo postador.')

    # leituras automáticas
    dicas = []
    if linhas:
        melhor = max(linhas, key=lambda x: x[1]['pontos'])
        if melhor[1]['pontos'] > 0:
            dicas.append(f"Melhor post: **{NOME_TIPO.get(melhor[0]['tipo'])} das {melhor[0]['publicado_em'][11:16]}** "
                         f"({NOME_TESE.get(melhor[0].get('tese'), 'sem tese')}) com {melhor[1]['pontos']} pontos.")
        mais_alc = max(linhas, key=lambda x: x[1].get('reach', 0))
        dicas.append(f"Maior alcance: {NOME_TIPO.get(mais_alc[0]['tipo'])} das {mais_alc[0]['publicado_em'][11:16]} "
                     f"({fmt(mais_alc[1].get('reach', 0))} contas).")
        por_tese = collections.defaultdict(list)
        for i, m in linhas:
            if i.get('tese'):
                por_tese[i['tese']].append(m['pontos'])
        if len(por_tese) >= 2:
            ordem = sorted(por_tese, key=lambda t: -sum(por_tese[t]) / len(por_tese[t]))
            dicas.append(f"Teses ontem: {' > '.join(NOME_TESE[t] for t in ordem)}.")
        tot_chave = sum(m['chave'] for _, m in linhas)
        if tot_chave:
            dicas.append(f"{tot_chave} comentário(s) IMÓVEL/EU QUERO nos posts de ontem.")
        if all(m['pontos'] == 0 for _, m in linhas):
            dicas.append("Nenhum post gerou salvamento, compartilhamento ou IMÓVEL/EU QUERO ontem — o gancho está atraindo view, não comprador.")
    if c.get('profile_views') and c.get('reach'):
        dicas.append(f"{c['profile_views'] / c['reach'] * 100:.1f}% de quem foi alcançado visitou o perfil.")
    if c.get('seguidores') and c.get('profile_views'):
        dicas.append(f"{c['seguidores'] / c['profile_views'] * 100:.0f}% das visitas ao perfil viraram seguidor.")
    if dicas:
        L += ['', '## O que os números dizem', ''] + [f"- {d}" for d in dicas]

    L += ['', '## Pedidos EU QUERO', '', f"{len(pedidos)} pedido(s) ontem." +
          (' ' + ', '.join('@' + str(p.get('usuario', '?')) for p in pedidos[:10]) if pedidos else '')]

    L += ['', '## Público-alvo (homem 35-44, SP/SJC)', '', '| | Seguidores | Engajou no mês |', '|---|---|---|',
          f"| Homens 35-44 | {seguidores_dem['h3544']} | {engajado_dem['h3544']} |",
          f"| Homens (todas idades) | {seguidores_dem['homens']} | {engajado_dem['homens']} |",
          f"| Cidade de São Paulo | {seguidores_dem['sp']} | {engajado_dem['sp']} |",
          f"| São José dos Campos | {seguidores_dem['sjc']} | {engajado_dem['sjc']} |"]

    try:
        rel = open(os.path.join(BASE, 'relatorio_teses.md')).read().split('\n', 2)[2]
        L += ['', '## Placar das teses (testes com 48h+)', '', rel.strip()]
    except Exception:
        pass

    os.makedirs(PASTA, exist_ok=True)
    caminho = os.path.join(PASTA, f'{ontem.isoformat()}.md')
    open(caminho, 'w').write('\n'.join(L) + '\n')
    print(caminho)


if __name__ == '__main__':
    main()

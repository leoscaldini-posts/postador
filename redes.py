#!/usr/bin/python3
"""TikTok (@leoscaldini) e LinkedIn (perfil pessoal) na mesma rotina do Instagram.

Regra: todo post NORMAL que sai no Instagram (reel, carrossel, estático; reels de teste não)
sai também no TikTok e no LinkedIn, com o mesmo arquivo e legenda adaptada.
- Reel      -> vídeo no TikTok e no LinkedIn
- Carrossel -> modo foto no TikTok; várias imagens no LinkedIn
- Estático  -> foto no TikTok e no LinkedIn
Histórico: o que já saiu no Instagram antes de ligar entra no TikTok, do mais antigo pro mais
novo, 2 por dia (a partir das 10h e das 21h30). LinkedIn só recebe os novos.

Registro por item em fila.json: tt_status / tt_link / tt_em / tt_erro e li_status / li_link / li_em / li_erro.
status: pendente | publicado | erro (tenta de novo no dia seguinte) | rascunho (TikTok: foi pra caixa
de entrada do app esperando o Léo tocar em publicar) | nao (fora da regra).
Resumo legível em registro_redes.md.

Credenciais (só nos secrets do GitHub, nunca no código):
  TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET  -> app do TikTok for Developers
  tokens/tiktok.enc                         -> refresh token do TikTok, cifrado com o client secret
  LINKEDIN_TOKEN                            -> token de 60 dias do LinkedIn (gerador de token do portal)
"""
import html, json, os, re, sys, time, datetime, subprocess, urllib.request, urllib.parse, urllib.error

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, 'config.json')))
RC = CFG.get('redes', {})
TZ = datetime.timezone(datetime.timedelta(hours=-3))
REGISTRO = os.path.join(BASE, 'registro_redes.md')
TT_ENC = os.path.join(BASE, 'tokens', 'tiktok.enc')
LI_ENC = os.path.join(BASE, 'tokens', 'linkedin.enc')
NORMAIS = ('reel', 'carrossel', 'imagem')
agora = lambda: datetime.datetime.now(TZ)


def _log(msg):
    try:
        from postar import log
        log(msg)
    except Exception:
        print(msg)


def http(metodo, url, corpo=None, cab=None, bruto=False, timeout=300):
    cab = dict(cab or {})
    dados = corpo
    if isinstance(corpo, (dict, list)):
        dados = json.dumps(corpo).encode()
        cab.setdefault('Content-Type', 'application/json; charset=UTF-8')
    elif isinstance(corpo, str):
        dados = corpo.encode()
    req = urllib.request.Request(url, data=dados, headers=cab, method=metodo)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            txt = r.read()
            return (r, txt) if bruto else (json.loads(txt) if txt.strip() else {})
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{e.code} {e.read().decode(errors="replace")[:400]}')


# ---------------- legendas ----------------
EMOJI = re.compile('[\U0001F300-\U0001FAFF☀-➿️]')


def _corpo(legenda):
    """Legenda do Instagram sem hashtags soltas e sem a chamada EU QUERO (só existe no Instagram)."""
    linhas = [l for l in legenda.splitlines() if not (l.strip() and all(w.startswith('#') for w in l.split()))]
    txt = '\n'.join(linhas)
    txt = re.sub(r'.*(EU QUERO|eu quero).*\n?', '', txt)
    return re.sub(r'\n{3,}', '\n\n', txt).strip()


def tags_do_item(item, n):
    base = {'leilao': ['#leilaodeimoveis'], 'revenda_cota': ['#cartacontemplada'],
            'aluguel_normal': ['#rendapassiva'], 'aluguel_temporada': ['#airbnb'],
            'sair_aluguel': ['#saidoaluguel']}.get(item.get('tese'), [])
    return list(dict.fromkeys(base + ['#consorcio', '#imoveis', '#investimento', '#consorcioimobiliario']))[:n]


def legenda_tiktok(item):
    """Curta: gancho + primeira ideia + 3 a 5 hashtags. Com legenda_redes no item, usa esse texto exato."""
    if item.get('legenda_redes'):
        return item['legenda_redes'].strip()
    corpo = _corpo(item.get('legenda', ''))
    pars = [p.strip() for p in corpo.split('\n\n') if p.strip()]
    txt = pars[0] if pars else item.get('titulo', '')
    if len(pars) > 1 and len(txt) + len(pars[1]) < 260:
        txt += '\n\n' + pars[1]
    if len(txt) > 300:
        txt = txt[:297].rsplit(' ', 1)[0] + '…'
    return txt + '\n\n' + ' '.join(tags_do_item(item, 4))


def legenda_linkedin(item):
    """Tom profissional: texto inteiro, sem excesso de emoji, 3 hashtags e contato.
    Com legenda_redes no item: esse texto exato + contato, sem hashtags."""
    if item.get('legenda_redes'):
        fim = RC.get('linkedin_contato', 'Quer a simulação para o seu caso? Me chama no WhatsApp (12) 99707-8150.')
        return f"{item['legenda_redes'].strip()}\n\n{fim}"
    corpo = EMOJI.sub('', _corpo(item.get('legenda', '')))
    corpo = re.sub(r'[ \t]+\n', '\n', corpo).strip()
    fim = RC.get('linkedin_contato', 'Quer a simulação para o seu caso? Me chama no WhatsApp (12) 99707-8150.')
    return f"{corpo}\n\n{fim}\n\n{' '.join(tags_do_item(item, 3))}"


# ---------------- arquivos ----------------
def arquivos(item):
    from postar import baixa
    arqs = baixa(item['arquivos'])
    for a in arqs:
        if not os.path.exists(a):
            raise RuntimeError(f'arquivo não existe: {a}')
    return arqs


def url_publica(rel):
    """Fotos do TikTok precisam vir de um endereço verificado: o repositório público de mídia."""
    base = RC.get('midia_publica')
    if not base:
        raise RuntimeError('redes.midia_publica não configurado')
    return base.rstrip('/') + '/' + rel.lstrip('/')


# ---------------- TikTok ----------------
TT = 'https://open.tiktokapis.com/v2'


def _tt_cifra(texto, segredo):
    r = subprocess.run(['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-salt', '-a', '-A', '-pass', 'env:TT_PASS'],
                       input=texto.encode(), capture_output=True, env=dict(os.environ, TT_PASS=segredo), check=True)
    return r.stdout.decode()


def _tt_decifra(cifrado, segredo):
    r = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-a', '-A', '-pass', 'env:TT_PASS'],
                       input=cifrado.encode(), capture_output=True, env=dict(os.environ, TT_PASS=segredo), check=True)
    return r.stdout.decode()


def _tt_token_req(campos):
    ck, cs = os.environ.get('TIKTOK_CLIENT_KEY'), os.environ.get('TIKTOK_CLIENT_SECRET')
    if not (ck and cs):
        raise RuntimeError('TikTok sem TIKTOK_CLIENT_KEY/SECRET')
    r = http('POST', 'https://open.tiktokapis.com/v2/oauth/token/',
             urllib.parse.urlencode(dict(campos, client_key=ck, client_secret=cs)),
             {'Content-Type': 'application/x-www-form-urlencoded'})
    if 'access_token' not in r:
        raise RuntimeError(f'TikTok token: {str(r)[:300]}')
    os.makedirs(os.path.dirname(TT_ENC), exist_ok=True)
    open(TT_ENC, 'w').write(_tt_cifra(json.dumps({'refresh_token': r['refresh_token'], 'open_id': r.get('open_id'),
                                                  'scope': r.get('scope'), 'em': agora().isoformat(timespec='seconds'),
                                                  'expira_refresh': int(time.time()) + int(r.get('refresh_expires_in', 0))}), cs))
    return r['access_token'], r.get('scope', '')


def tt_autoriza(codigo):
    """Troca o código da tela de autorização (uso único, vale minutos) pelo refresh token cifrado."""
    tok, scope = _tt_token_req({'grant_type': 'authorization_code', 'code': codigo.strip(),
                                'redirect_uri': RC['tiktok_redirect']})
    _log(f'tiktok: autorizado (escopos: {scope})')
    return tok


_tt_cache = {}


def tt_token():
    if 'tok' not in _tt_cache:
        if not os.path.exists(TT_ENC):
            raise RuntimeError('TikTok ainda não autorizado')
        info = json.loads(_tt_decifra(open(TT_ENC).read(), os.environ['TIKTOK_CLIENT_SECRET']))
        _tt_cache['tok'], _tt_cache['scope'] = _tt_token_req({'grant_type': 'refresh_token', 'refresh_token': info['refresh_token']})
    return _tt_cache['tok']


def tt(path, corpo):
    r = http('POST', f'{TT}/{path}', corpo, {'Authorization': f'Bearer {tt_token()}'})
    err = r.get('error', {})
    if err.get('code') not in (None, 'ok'):
        raise RuntimeError(f"TikTok {path}: {err.get('code')} {err.get('message', '')[:200]}")
    return r.get('data', {})


def tt_modo():
    """'direto' = publica no perfil (precisa do app aprovado na auditoria do TikTok).
    'rascunho' = manda pra caixa de entrada do app do TikTok; o Léo toca em publicar."""
    return RC.get('tiktok_modo', 'rascunho')


def tt_publica(item):
    modo = tt_modo()
    leg = legenda_tiktok(item)
    if modo == 'direto':
        info = tt('post/publish/creator_info/query/', {})
        priv = 'PUBLIC_TO_EVERYONE' if 'PUBLIC_TO_EVERYONE' in info.get('privacy_level_options', []) else info['privacy_level_options'][0]
    if item['tipo'] == 'reel':
        arq = arquivos(item)[0]
        tam = os.path.getsize(arq)
        bloco = tam if tam <= 64 * 1024 * 1024 else 32 * 1024 * 1024
        n = tam // bloco if tam > bloco else 1
        fonte = {'source': 'FILE_UPLOAD', 'video_size': tam, 'chunk_size': bloco, 'total_chunk_count': n}
        if modo == 'direto':
            d = tt('post/publish/video/init/', {'post_info': {'title': leg[:2200], 'privacy_level': priv,
                                                              'disable_comment': False, 'disable_duet': False,
                                                              'disable_stitch': False}, 'source_info': fonte})
        else:
            d = tt('post/publish/inbox/video/init/', {'source_info': fonte})
        with open(arq, 'rb') as f:
            for k in range(n):
                ini = k * bloco
                fim = tam - 1 if k == n - 1 else ini + bloco - 1
                parte = f.read(fim - ini + 1)
                http('PUT', d['upload_url'], parte, {'Content-Type': 'video/mp4', 'Content-Length': str(len(parte)),
                                                     'Content-Range': f'bytes {ini}-{fim}/{tam}'}, bruto=True, timeout=600)
    else:
        rels = [a for a in item['arquivos'] if not a.lower().endswith(('.mp4', '.mov'))][:35]
        for u in [url_publica(r) for r in rels]:  # a foto tem que estar no espelho público antes
            try:
                urllib.request.urlopen(urllib.request.Request(u, method='HEAD'), timeout=30)
            except Exception as e:
                raise RuntimeError(f'foto ainda não está no repositório público midia: {u} ({e})')
        titulo = re.sub(r'\s+', ' ', leg.split('\n')[0])[:90]
        corpo = {'media_type': 'PHOTO', 'post_mode': 'DIRECT_POST' if modo == 'direto' else 'MEDIA_UPLOAD',
                 'post_info': {'title': titulo, 'description': leg[:4000]},
                 'source_info': {'source': 'PULL_FROM_URL', 'photo_cover_index': 0,
                                 'photo_images': [url_publica(r) for r in rels]}}
        if modo == 'direto':
            corpo['post_info'].update(privacy_level=priv, disable_comment=False, auto_add_music=True)
        d = tt('post/publish/content/init/', corpo)
    pid = d['publish_id']
    for _ in range(40):  # até ~10 min
        time.sleep(15)
        s = tt('post/publish/status/fetch/', {'publish_id': pid})
        st = s.get('status')
        if st == 'PUBLISH_COMPLETE':
            ids = s.get('publicaly_available_post_id') or []
            tipo = 'video' if item['tipo'] == 'reel' else 'photo'
            return 'publicado', (f"https://www.tiktok.com/@{RC.get('tiktok_usuario', 'leoscaldini')}/{tipo}/{ids[0]}" if ids else ''), pid
        if st == 'SEND_TO_USER_INBOX':
            return 'rascunho', 'caixa de entrada do app TikTok', pid
        if st == 'FAILED':
            raise RuntimeError(f"TikTok falhou: {s.get('fail_reason')}")
    raise RuntimeError(f'TikTok não terminou de processar (publish_id {pid})')


# ---------------- LinkedIn ----------------
LI = 'https://api.linkedin.com'
_li_cache = {}


def li_autoriza(codigo):
    """Troca o código da tela de autorização do LinkedIn (vale 30 min) pelo token de 60 dias, guardado cifrado."""
    cs = os.environ.get('LINKEDIN_CLIENT_SECRET')
    if not cs:
        raise RuntimeError('LinkedIn sem LINKEDIN_CLIENT_SECRET')
    r = http('POST', 'https://www.linkedin.com/oauth/v2/accessToken',
             urllib.parse.urlencode({'grant_type': 'authorization_code', 'code': codigo.strip(),
                                     'redirect_uri': RC['linkedin_redirect'], 'client_id': RC['linkedin_client_id'],
                                     'client_secret': cs}),
             {'Content-Type': 'application/x-www-form-urlencoded'})
    if 'access_token' not in r:
        raise RuntimeError(f'LinkedIn token: {str(r)[:300]}')
    os.makedirs(os.path.dirname(LI_ENC), exist_ok=True)
    expira = int(time.time()) + int(r.get('expires_in', 0))
    open(LI_ENC, 'w').write(_tt_cifra(json.dumps({'access_token': r['access_token'], 'scope': r.get('scope'),
                                                  'expira': expira}), cs))
    _log(f"linkedin: autorizado (escopos: {r.get('scope')}), vale até {datetime.datetime.fromtimestamp(expira):%d/%m/%Y}")
    return r['access_token']


def li_expira():
    """Quando o token do LinkedIn vence (timestamp) ou None."""
    cs = os.environ.get('LINKEDIN_CLIENT_SECRET')
    if not (cs and os.path.exists(LI_ENC)):
        return None
    return json.loads(_tt_decifra(open(LI_ENC).read(), cs)).get('expira')


def li_cab(extra=None):
    tok = os.environ.get('LINKEDIN_TOKEN')
    if not tok and os.environ.get('LINKEDIN_CLIENT_SECRET') and os.path.exists(LI_ENC):
        tok = json.loads(_tt_decifra(open(LI_ENC).read(), os.environ['LINKEDIN_CLIENT_SECRET']))['access_token']
    if not tok:
        raise RuntimeError('LinkedIn sem autorização (rode a ação com linkedin_codigo)')
    # versão da API: a do config ou, se vazia, a de 2 meses atrás (o LinkedIn só aceita as dos últimos ~12 meses)
    versao = RC.get('linkedin_versao') or (datetime.date.today() - datetime.timedelta(days=60)).strftime('%Y%m')
    c = {'Authorization': f'Bearer {tok}', 'LinkedIn-Version': versao,
         'X-Restli-Protocol-Version': '2.0.0'}
    c.update(extra or {})
    return c


def li_autor():
    if 'urn' not in _li_cache:
        r = http('GET', f'{LI}/v2/userinfo', cab=li_cab())
        _li_cache['urn'] = f"urn:li:person:{r['sub']}"
    return _li_cache['urn']


def li_texto(t):
    """'little text' do LinkedIn: caracteres reservados com \\; hashtag vira {hashtag|\\#|x}."""
    partes = re.split(r'(#\w+)', t)
    out = []
    for p in partes:
        if re.fullmatch(r'#\w+', p):
            out.append('{hashtag|\\#|' + p[1:] + '}')
        else:
            out.append(re.sub(r'([\\|{}@\[\]()<>#*_~])', r'\\\1', p))
    return ''.join(out)


def li_imagem(arq):
    r = http('POST', f'{LI}/rest/images?action=initializeUpload',
             {'initializeUploadRequest': {'owner': li_autor()}}, li_cab())['value']
    http('PUT', r['uploadUrl'], open(arq, 'rb').read(), {'Authorization': li_cab()['Authorization'],
                                                         'Content-Type': 'application/octet-stream'}, bruto=True)
    return r['image']


def li_video(arq):
    tam = os.path.getsize(arq)
    r = http('POST', f'{LI}/rest/videos?action=initializeUpload',
             {'initializeUploadRequest': {'owner': li_autor(), 'fileSizeBytes': tam,
                                          'uploadCaptions': False, 'uploadThumbnail': False}}, li_cab())['value']
    etags = []
    with open(arq, 'rb') as f:
        for ins in r['uploadInstructions']:
            f.seek(ins['firstByte'])
            parte = f.read(ins['lastByte'] - ins['firstByte'] + 1)
            resp, _ = http('PUT', ins['uploadUrl'], parte, {'Content-Type': 'application/octet-stream'}, bruto=True, timeout=600)
            etags.append(resp.headers.get('ETag', '').strip('"'))
    http('POST', f'{LI}/rest/videos?action=finalizeUpload',
         {'finalizeUploadRequest': {'video': r['video'], 'uploadToken': r.get('uploadToken', ''),
                                    'uploadedPartIds': etags}}, li_cab())
    vid = r['video']
    for _ in range(40):  # espera processar (até ~10 min)
        st = http('GET', f'{LI}/rest/videos/{urllib.parse.quote(vid)}', cab=li_cab()).get('status')
        if st == 'AVAILABLE':
            break
        if st == 'PROCESSING_FAILED':
            raise RuntimeError('LinkedIn: processamento do vídeo falhou')
        time.sleep(15)
    return vid


def li_publica(item):
    arqs = arquivos(item)
    if item['tipo'] == 'reel':
        conteudo = {'media': {'id': li_video(arqs[0]), 'title': (item.get('titulo') or '')[:200]}}
    else:
        imgs = [li_imagem(a) for a in arqs if not a.lower().endswith(('.mp4', '.mov'))][:20]
        conteudo = {'media': {'id': imgs[0]}} if len(imgs) == 1 else {'multiImage': {'images': [{'id': i} for i in imgs]}}
    corpo = {'author': li_autor(), 'commentary': li_texto(legenda_linkedin(item)), 'visibility': 'PUBLIC',
             'distribution': {'feedDistribution': 'MAIN_FEED', 'targetEntities': [], 'thirdPartyDistributionChannels': []},
             'content': conteudo, 'lifecycleState': 'PUBLISHED', 'isReshareDisabledByAuthor': False}
    resp, _ = http('POST', f'{LI}/rest/posts', corpo, li_cab(), bruto=True)
    urn = resp.headers.get('x-restli-id', '')
    return 'publicado', f'https://www.linkedin.com/feed/update/{urn}/', urn


# ---------------- YouTube Shorts (só vídeos) ----------------
def yt_publica(item):
    if item['tipo'] != 'reel':
        raise RuntimeError('YouTube Shorts só recebe vídeo')
    sys.path.insert(0, os.path.join(BASE, 'youtube'))
    import envio
    arq = (arquivos(dict(item, arquivos=[item['arquivo_yt']])) if item.get('arquivo_yt') else arquivos(item))[0]
    titulo = re.sub(r'\s+', ' ', EMOJI.sub('', item.get('titulo_yt') or item.get('titulo') or _corpo(item.get('legenda', ''))[:80])).strip()
    titulo = (titulo[:90].rstrip() + ' #Shorts').strip()
    desc = legenda_tiktok(item) + '\n\n#Shorts'
    v, _ = envio.sobe_video(arq, {'titulo': titulo, 'descricao': desc, 'privacidade': 'public', 'categoria': '27'})
    return 'publicado', f"https://youtube.com/shorts/{v['id']}", v['id']


# ---------------- rotina ----------------
REDE = {'tt': ('TikTok', tt_publica), 'li': ('LinkedIn', li_publica), 'yt': ('YouTube', yt_publica)}
SO_VIDEO = {'yt'}


def ligada(rede):
    return bool(RC.get(f'{rede}_ligado'))


def tenta(item, rede, fila, salva):
    nome, fn = REDE[rede]
    _log(f'{nome.lower()} {item["id"]} ({item["tipo"]})')
    try:
        st, link, pid = fn(item)
        item.update({f'{rede}_status': st, f'{rede}_link': link, f'{rede}_id': pid,
                     f'{rede}_em': agora().isoformat(timespec='seconds')})
        item.pop(f'{rede}_proxima', None)
        _log(f'ok {nome} {item["id"]} -> {st} {link}')
    except Exception as e:
        item[f'{rede}_tentativas'] = item.get(f'{rede}_tentativas', 0) + 1
        item[f'{rede}_erro'] = str(e)[:500]
        item[f'{rede}_status'] = 'erro'
        item[f'{rede}_proxima'] = (agora() + datetime.timedelta(days=1)).isoformat(timespec='seconds')  # de novo amanhã
        _log(f'ERRO {nome} {item["id"]}: {str(e)[:300]}')
    salva(fila)


def manda_legenda_tt(item):
    """O rascunho do TikTok chega sem descrição (limite da API): manda a legenda por e-mail pra copiar e colar."""
    try:
        import envia_email
        leg = legenda_tiktok(item)
        envia_email.envia(f"🎵 TikTok: legenda para colar · {item.get('titulo', item['id'])}",
                          leg + '\n\n(Abra o rascunho na caixa de entrada do TikTok, cole a legenda e publique.)',
                          '<div style="font-family:Arial;font-size:17px;white-space:pre-wrap">' + html.escape(leg) + '</div>'
                          '<p style="color:#888">Abra o rascunho na caixa de entrada do TikTok, cole a legenda e publique.</p>')
        _log(f'e-mail com a legenda do TikTok enviado ({item["id"]})')
    except BaseException as e:
        _log(f'ERRO e-mail legenda TikTok {item["id"]}: {str(e)[:200]}')


def marca_novo(item):
    """Chamado logo depois de publicar no Instagram."""
    if item['tipo'] in NORMAIS:
        for r in REDE:
            if r in SO_VIDEO and item['tipo'] != 'reel':
                continue
            if ligada(r) and not item.get(f'{r}_status'):
                item[f'{r}_status'] = 'pendente'


def vez(item, rede):
    st = item.get(f'{rede}_status')
    if st == 'pendente':
        return True
    if st == 'erro' and item.get(f'{rede}_tentativas', 0) < 5:
        return agora() >= datetime.datetime.fromisoformat(item[f'{rede}_proxima'])
    return False


def roda(fila, salva, limite_tempo=None):
    """Publica pendências do TikTok/LinkedIn. Novos primeiro; depois o histórico do TikTok (2/dia)."""
    inicio = time.time()
    tempo_ok = lambda: limite_tempo is None or time.time() - inicio < limite_tempo
    pub = sorted((i for i in fila if i['status'] == 'publicado' and i['tipo'] in NORMAIS), key=lambda i: i['publicado_em'])
    for rede in REDE:
        if not ligada(rede):
            continue
        for i in [i for i in pub if vez(i, rede)][:3]:
            if tempo_ok():
                tenta(i, rede, fila, salva)
    # histórico do TikTok: do mais antigo pro mais novo, até 2 por dia (10h e 21h30)
    if ligada('tt'):
        corte = RC.get('tt_ligado_em', '9999')
        atrasados = [i for i in pub if i['publicado_em'] < corte and not i.get('tt_status')]
        h = agora()
        hoje = h.date().isoformat()
        feitos = sum(1 for i in fila if i.get('tt_historico') == hoje)
        cota = (h.hour >= 10) + (h.hour * 60 + h.minute >= 21 * 60 + 30)
        if atrasados and feitos < cota and tempo_ok():
            i = atrasados[0]
            i['tt_historico'] = hoje
            tenta(i, 'tt', fila, salva)
    registro(fila)


def registro(fila):
    pub = sorted((i for i in fila if i['status'] == 'publicado' and i['tipo'] in NORMAIS), key=lambda i: i['publicado_em'])
    corte = RC.get('tt_ligado_em', '9999')
    falta_tt = sum(1 for i in pub if not i.get('tt_status') and i['publicado_em'] < corte)
    ico = {'publicado': '✅', 'rascunho': '📥', 'pendente': '⏳', 'erro': '⚠️'}
    cel = lambda i, r: (f"{ico.get(i.get(r + '_status'), '')} [{i.get(r + '_em', '')[:10]}]({i[r + '_link']})"
                        if i.get(r + '_link', '').startswith('http') else
                        f"{ico.get(i.get(r + '_status'), '—')} {i.get(r + '_status', '')} {i.get(r + '_em', '')[:10]}"
                        + (f" ({i.get(r + '_erro', '')[:60]})" if i.get(r + '_status') == 'erro' else ''))
    L = [f'# Registro por rede\n\nAtualizado {agora():%d/%m %H:%M}. TikTok: modo **{tt_modo()}** · '
         f'histórico que falta subir no TikTok: **{falta_tt}** (2 por dia → ~{-(-falta_tt // 2)} dias)\n',
         '| Conteúdo | Tipo | Instagram | TikTok | LinkedIn | YouTube |', '|---|---|---|---|---|---|']
    for i in reversed(pub):
        L.append(f"| {i['id']} {(i.get('titulo') or '')[:40]} | {i['tipo']} | [{i['publicado_em'][:10]}]({i.get('link', '')}) | "
                 f"{cel(i, 'tt')} | {cel(i, 'li')} | {cel(i, 'yt')} |")
    open(REGISTRO, 'w').write('\n'.join(L) + '\n')


if __name__ == '__main__':
    if '--legendas' in sys.argv:  # prévia das legendas adaptadas
        alvo = sys.argv[sys.argv.index('--legendas') + 1]
        it = next(i for i in json.load(open(os.path.join(BASE, 'fila.json'))) if i['id'] == alvo)
        print('--- TIKTOK ---\n' + legenda_tiktok(it) + '\n\n--- LINKEDIN ---\n' + legenda_linkedin(it))
    elif '--autoriza-tiktok' in sys.argv:
        tt_autoriza(os.environ['TIKTOK_CODIGO'])

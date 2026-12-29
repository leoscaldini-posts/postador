#!/usr/bin/python3
"""Postador do Instagram (@leoscaldini) direto pela API oficial da Meta.

Roda pelo launchd nos horários da grade (6h, 11h, 16h, 20h). A cada execução
publica UM item vencido da fila (fila.json), o mais antigo primeiro.

  postar.py            publica o próximo item vencido
  postar.py --status   mostra a fila
  postar.py --teste ID publica agora o item ID (ignora o horário)
"""
import json, os, sys, time, uuid, subprocess, urllib.request, urllib.parse, datetime, re, http.server, threading, socket
import musica

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, 'config.json')))
TOKEN = os.environ.get('IG_PAGE_TOKEN') or CFG.get('page_token')
SECO = '--seco' in sys.argv  # testa tudo sem publicar
IG = CFG['ig_user_id']
G = 'https://graph.facebook.com/v21.0'
FILA = os.path.join(BASE, 'fila.json')
LOG = os.path.join(BASE, 'postador.log')
TZ = datetime.timezone(datetime.timedelta(hours=-3))
CLOUDFLARED = os.environ.get('CLOUDFLARED') or os.path.join(BASE, 'bin', 'cloudflared')


def log(msg):
    linha = f"{datetime.datetime.now(TZ):%Y-%m-%d %H:%M:%S} {msg}"
    print(linha)
    with open(LOG, 'a') as f:
        f.write(linha + '\n')


def avisa(titulo, texto):
    if sys.platform != 'darwin':
        return
    texto = texto.replace('"', "'")[:180]
    subprocess.run(['osascript', '-e', f'display notification "{texto}" with title "{titulo}"'], check=False)


def api(path, campos=None, metodo='POST'):
    campos = dict(campos or {})
    campos['access_token'] = TOKEN
    if metodo == 'GET':
        req = urllib.request.Request(f"{G}/{path}?{urllib.parse.urlencode(campos)}")
    else:
        req = urllib.request.Request(f"{G}/{path}", data=urllib.parse.urlencode(campos).encode())
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()[:500])


def espera_pronto(cid, limite=600):
    t0 = time.time()
    while time.time() - t0 < limite:
        s = api(cid, {'fields': 'status_code,status'}, 'GET')
        if s.get('status_code') == 'FINISHED':
            return
        if s.get('status_code') in ('ERROR', 'EXPIRED'):
            raise RuntimeError(f"container {cid}: {s.get('status')}")
        time.sleep(5)
    raise RuntimeError(f"container {cid} demorou demais")


def sobe_video(arquivo, extra):
    """Cria container de vídeo e envia o arquivo direto do Mac (upload resumable)."""
    r = api(f"{IG}/media", dict(extra, upload_type='resumable'))
    dados = open(arquivo, 'rb').read()
    req = urllib.request.Request(r['uri'], data=dados, headers={
        'Authorization': f'OAuth {TOKEN}', 'offset': '0', 'file_size': str(len(dados))})
    try:
        resp = json.load(urllib.request.urlopen(req, timeout=600))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"upload do video: {e.code} {e.read().decode()[:400]}")
    if not resp.get('success'):
        raise RuntimeError(f"upload falhou: {resp}")
    return r['id']


class Hospedagem:
    """Serve as imagens por um túnel temporário do Cloudflare (grátis, sem conta).
    O Instagram só aceita imagem por link público; o túnel existe só durante a postagem."""

    def __init__(self, pasta):
        self.pasta = pasta
        self.url = None

    def __enter__(self):
        s = socket.socket(); s.bind(('127.0.0.1', 0)); porta = s.getsockname()[1]; s.close()
        pasta = self.pasta

        class H(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *a, **k):
                super().__init__(*a, directory=pasta, **k)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(('127.0.0.1', porta), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.proc = subprocess.Popen([CLOUDFLARED, 'tunnel', '--no-autoupdate', '--url', f'http://127.0.0.1:{porta}'],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        t0 = time.time()
        while time.time() - t0 < 60:
            linha = self.proc.stdout.readline()
            m = re.search(r'https://[a-z0-9-]+\.trycloudflare\.com', linha)
            if m:
                self.url = m.group(0)
                break
        if not self.url:
            raise RuntimeError('túnel não subiu')
        # espera o DNS do túnel responder
        for _ in range(30):
            try:
                urllib.request.urlopen(self.url + '/', timeout=10)
                break
            except Exception:
                time.sleep(2)
        return self

    def link(self, arquivo):
        return f"{self.url}/{urllib.parse.quote(os.path.relpath(arquivo, self.pasta))}"

    def __exit__(self, *a):
        self.proc.terminate()
        self.srv.shutdown()


def com_rodape(legenda):
    """Texto fixo (oferta do consórcio) no fim da descrição de todos os vídeos."""
    rod = CFG.get('rodape_videos', '').strip()
    if not rod:
        return legenda
    # hashtags soltas da legenda vão para a linha de hashtags do fim, sem repetir
    so_tags = lambda l: l.strip() and all(w.startswith('#') for w in l.split())
    tags = [w for l in legenda.splitlines() if so_tags(l) for w in l.split()]
    legenda = re.sub(r'\n{3,}', '\n\n', '\n'.join(l for l in legenda.splitlines() if not so_tags(l))).strip()
    linhas = rod.splitlines()
    if linhas and so_tags(linhas[-1]):
        ult = linhas[-1].split()
        linhas[-1] = ' '.join(ult + [t for t in dict.fromkeys(tags) if t.lower() not in {u.lower() for u in ult}][:30 - len(ult)])
        rod = '\n'.join(linhas)
    elif tags:
        rod += '\n\n' + ' '.join(dict.fromkeys(tags))
    nova = legenda + '\n\n' + rod
    return nova if len(nova) <= 2200 else legenda.rstrip()[:2200 - len(rod) - 4].rstrip() + '…\n\n' + rod


def cria_com_collab(params, item):
    """Cria o container (imagem ou carrossel) com o convite de collab, se o item tiver colaboradores.
    Se o Instagram recusar o colaborador, cria sem ele para o post não ficar parado."""
    if item.get('colaboradores'):
        try:
            return api(f"{IG}/media", dict(params, collaborators=json.dumps(item['colaboradores'])))['id']
        except Exception as e:
            log(f"collab recusado em {item['id']} ({str(e)[:200]}); seguindo sem colaborador")
    return api(f"{IG}/media", params)['id']


def img_container(h, a, campos, item=None):
    """Cria o container da imagem pelo túnel; se o Instagram não conseguir baixar (túnel instável),
    tenta de novo e, por fim, usa o arquivo direto do repositório público no GitHub."""
    urls = [h.link(a), h.link(a)]
    rel = os.path.relpath(a, BASE)
    if not rel.startswith('..'):
        urls.append('https://raw.githubusercontent.com/leoscaldini-posts/postador/main/' + urllib.parse.quote(rel))
    erro = None
    for n, u in enumerate(urls):
        try:
            p = dict(campos, image_url=u)
            return cria_com_collab(p, item) if item is not None else api(f"{IG}/media", p)['id']
        except Exception as e:
            erro = e
            if '2207052' not in str(e):
                raise
            log(f"imagem não baixou ({u.split('/')[2]}), tentando outro link")
            time.sleep(8)
    raise erro


def publica(item, sem_cta=False):
    tipo, legenda = ('reel' if item['tipo'] == 'reel_teste' else item['tipo']), item.get('legenda', '')  # reel de teste sai como reel normal (o Instagram limita os testes pela API)
    cta = CFG.get('cta', {})
    if cta.get('ativo') and cta.get('legenda') and item.get('cta', True) and not sem_cta:
        legenda = legenda.rstrip() + '\n\n' + cta['legenda']  # chamada só no Instagram (o Facebook fica sem)
    if tipo in ('reel', 'reel_teste') and not item.get('sem_rodape'):  # sem_rodape: legenda exatamente como aprovada
        legenda = com_rodape(legenda)
    arqs = baixa(item['arquivos'])
    for a in arqs:
        if not os.path.exists(a):
            raise RuntimeError(f"arquivo não existe: {a}")

    if tipo in ('reel', 'reel_teste'):
        extra = {'media_type': 'REELS', 'caption': legenda, 'share_to_feed': 'true'}
        if tipo == 'reel_teste':
            # Reel de teste: só não seguidores veem; se for bem, o Instagram mostra aos seguidores sozinho
            extra['trial_params'] = json.dumps({'graduation_strategy': 'SS_PERFORMANCE'})
            extra.pop('share_to_feed')  # com share_to_feed=true o reel saiu normal no perfil
        if item.get('capa_ms') is not None:
            extra['thumb_offset'] = str(item['capa_ms'])
        if item.get('capa_url'):  # capa própria do reel (imagem pública)
            extra['cover_url'] = item['capa_url']
        if item.get('colaboradores'):  # convite de collab (a pessoa aceita no app dela)
            extra['collaborators'] = json.dumps(item['colaboradores'])
        chave_mus = 'pp_musica' if IG == CFG.get('pp', {}).get('ig_user_id') else 'musica'
        mus = None if item.get('sem_musica') else musica.escolhe(api, CFG, IG, item, chave_mus, log)
        if mus:
            extra['audio_configuration'] = musica.config_ig(CFG, mus)
        if tipo == 'reel_teste' or 'audio_configuration' in extra or item.get('por_link'):  # por_link: vídeo grande vai pelo link público (o upload direto falhou)
            # o upload direto (resumable) ignora o trial_params e a música; por link o Instagram respeita
            try:
                rel = os.path.relpath(arqs[0], BASE)
                link_pub = None
                if ('audio_configuration' in extra or item.get('por_link')) and not rel.startswith('..'):
                    # o túnel falhou com música (erro 2207077); o link público do GitHub funcionou
                    link_pub = 'https://raw.githubusercontent.com/leoscaldini-posts/postador/main/' + urllib.parse.quote(rel)
                    try:
                        urllib.request.urlopen(urllib.request.Request(link_pub, method='HEAD'), timeout=60)
                    except Exception:
                        link_pub = None
                if link_pub:
                    cid = api(f"{IG}/media", dict(extra, video_url=link_pub))['id']
                    espera_pronto(cid)
                else:
                    with Hospedagem(os.path.dirname(arqs[0])) as h:
                        cid = api(f"{IG}/media", dict(extra, video_url=h.link(arqs[0])))['id']
                        espera_pronto(cid)
            except Exception as e:
                if 'audio_configuration' not in extra or tipo == 'reel_teste':
                    raise
                log(f"musica: Instagram recusou o reel com música ({str(e)[:200]}); publicando sem música")
                extra.pop('audio_configuration')
                item.pop(chave_mus, None)
                cid = sobe_video(arqs[0], extra)
                espera_pronto(cid)
        else:
            try:
                cid = sobe_video(arqs[0], extra)
                espera_pronto(cid)
            except Exception as e:
                if 'audio_configuration' not in extra:
                    raise
                log(f"musica: Instagram recusou o reel com música ({str(e)[:200]}); publicando sem música")
                extra.pop('audio_configuration')
                item.pop(chave_mus, None)
                cid = sobe_video(arqs[0], extra)
                espera_pronto(cid)
    else:
        imagens = [a for a in arqs if not a.lower().endswith(('.mp4', '.mov'))]
        pasta = os.path.commonpath([os.path.dirname(a) for a in arqs])
        with Hospedagem(pasta) as h:
            if tipo == 'imagem':
                cid = img_container(h, arqs[0], {'caption': legenda}, item)
                espera_pronto(cid)
            else:  # carrossel
                filhos = []
                for a in arqs:
                    if a in imagens:
                        fid = img_container(h, a, {'is_carousel_item': 'true'})
                    else:
                        fid = sobe_video(a, {'media_type': 'VIDEO', 'is_carousel_item': 'true'})
                    filhos.append(fid)
                for fid in filhos:
                    espera_pronto(fid)
                cid = cria_com_collab({'media_type': 'CAROUSEL', 'children': ','.join(filhos), 'caption': legenda}, item)
                espera_pronto(cid)

    if SECO:
        return 'seco', 'container pronto, nao publicado'
    pub = api(f"{IG}/media_publish", {'creation_id': cid})
    info = api(pub['id'], {'fields': 'permalink'}, 'GET')
    if tipo in ('reel', 'reel_teste') and 'audio_configuration' in extra:
        try:
            tipo_audio = api(pub['id'], {'fields': 'media_audio_type'}, 'GET').get('media_audio_type')
            log(f"musica {item['id']}: Instagram registrou o áudio como {tipo_audio}")
        except Exception:
            pass
    return pub['id'], info.get('permalink')


def baixa_release(ref):
    """'release:<tag>/<arquivo>' -> baixa o anexo da release do GitHub para /tmp."""
    tag, nome = ref[len('release:'):].split('/', 1)
    destino = os.path.join('/tmp', 'rel-' + nome)
    if os.path.exists(destino):
        return destino
    tok = os.environ.get('GH_TOKEN') or open(os.path.expanduser('~/postador-ig/.gh_token')).read().strip()
    repo = os.environ.get('GITHUB_REPOSITORY', 'leoscaldini-posts/postador-ig')
    cab = {'Authorization': f'Bearer {tok}', 'Accept': 'application/vnd.github+json'}
    rel = json.load(urllib.request.urlopen(urllib.request.Request(
        f'https://api.github.com/repos/{repo}/releases/tags/{urllib.parse.quote(tag)}', headers=cab), timeout=60))
    pag, assets = 1, []
    while True:
        lote = json.load(urllib.request.urlopen(urllib.request.Request(
            f"https://api.github.com/repos/{repo}/releases/{rel['id']}/assets?per_page=100&page={pag}", headers=cab), timeout=60))
        assets += lote
        if len(lote) < 100: break
        pag += 1
    a = next(x for x in assets if x['name'] == nome)
    req = urllib.request.Request(a['url'], headers=dict(cab, Accept='application/octet-stream'))
    with urllib.request.urlopen(req, timeout=600) as r, open(destino, 'wb') as f:
        f.write(r.read())
    return destino


def baixa(arquivos):
    """Caminhos absolutos dos arquivos do item. Na nuvem os vídeos não vêm no checkout
    (seriam GBs a cada rodada); baixa só o vídeo da vez. Reels de teste ficam em releases."""
    if arquivos and arquivos[0].startswith('release:'):
        return [baixa_release(a) for a in arquivos]
    arqs = [a if os.path.isabs(a) else os.path.join(BASE, a) for a in arquivos]
    for rel, a in zip(arquivos, arqs):
        if not os.path.exists(a) and not os.path.isabs(rel):
            subprocess.run(['git', '-C', BASE, 'sparse-checkout', 'add', '/' + rel], check=False)
    return arqs


def carrega():
    return json.load(open(FILA)) if os.path.exists(FILA) else []


def salva(fila):
    tmp = FILA + '.tmp'
    json.dump(fila, open(tmp, 'w'), ensure_ascii=False, indent=1)
    os.replace(tmp, FILA)


def ja_publicado(item):
    """Trava contra repetição: se a mesma legenda já saiu no Instagram nos últimos 7 dias, devolve (id, link)."""
    ini = ' '.join((item.get('legenda') or '').split())[:120]
    if len(ini) < 30:
        return None
    lim = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%S')
    for m in api(f"{IG}/media", {'fields': 'id,caption,timestamp,permalink', 'limit': 50}, 'GET').get('data', []):
        if m.get('timestamp', '') < lim:
            break
        if ' '.join((m.get('caption') or '').split()).startswith(ini):
            return m['id'], m.get('permalink')
    return None


def executa(item, fila):
    log(f"publicando {item['id']} ({item['tipo']})")
    if not SECO:
        try:
            ja = ja_publicado(item)
        except Exception as e:  # sem conseguir conferir, não arrisca repetir
            log(f"não consegui conferir repetição de {item['id']} ({e}); fica para a próxima rodada")
            return
        if ja:
            item.update(status='publicado', post_id=ja[0], link=ja[1], fb_status=item.get('fb_status') or 'nao',
                        publicado_em=item.get('publicado_em') or datetime.datetime.now(TZ).isoformat(timespec='seconds'))
            salva(fila)
            log(f"{item['id']} já estava no Instagram ({ja[1]}); não publiquei de novo")
            return
    try:
        esperas = [30, 60]  # ~1,5 min; erro que não é passageiro não repete
        for tentativa in range(len(esperas) + 1):
            try:
                pid, link = publica(item)
                break
            except Exception as e:
                if tentativa == len(esperas) or '"is_transient":false' in str(e):
                    raise
                log(f"falhou ({e}); tentando de novo em {esperas[tentativa]} s")
                time.sleep(esperas[tentativa])
        if SECO:
            log(f"SECO ok {item['id']}: {link}")
            return
        item.update(status='publicado', post_id=pid, link=link,
                    fb_status='nao' if item['tipo'] == 'reel_teste' or item.get('so_instagram') else 'pendente',
                    publicado_em=datetime.datetime.now(TZ).isoformat(timespec='seconds'))
        salva(fila)
        log(f"ok {item['id']} -> {link}")
        if item.get('so_instagram'):  # ex.: historinha com "comente MÁQUINA": o direct automático só existe no Instagram
            item.update(fb_status='nao')
            for r in item.get('redes_depois', []):  # redes liberadas à parte (ex.: novelinha), saem no fim da rodada
                if item.get(f'{r}_status') in (None, 'nao'):
                    item[f'{r}_status'] = 'pendente'
            salva(fila)
        elif item['tipo'] != 'reel_teste':  # teste: sem impulsionar e sem Facebook
            try:
                import redes
                redes.marca_novo(item)  # TikTok e LinkedIn (se ligados) saem no fim da rodada
                salva(fila)
            except Exception as e:
                log(f"redes: ERRO marcar {str(e)[:200]}")
            impulsiona(item, fila)
            executa_fb(item, fila)
        avisa('Instagram: publicado', f"{item['id']} {item.get('titulo', '')}")
    except Exception as e:
        item['tentativas'] = item.get('tentativas', 0) + 1
        item['ultimo_erro'] = str(e)[:500]
        if item['tentativas'] >= 3 or '"is_transient":false' in str(e):
            item['status'] = 'erro'
        salva(fila)
        log(f"ERRO {item['id']}: {e}")
        avisa('Instagram: erro ao postar', f"{item['id']}: {str(e)[:120]}")


# ---------------- Facebook (Página conectada) ----------------
PAGE = CFG['page_id']


def multipart(url, campos, arquivo=None):
    b = uuid.uuid4().hex
    corpo = b''
    for k, v in campos.items():
        corpo += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    if arquivo:
        corpo += (f'--{b}\r\nContent-Disposition: form-data; name="source"; filename="{os.path.basename(arquivo)}"\r\n'
                  f'Content-Type: image/jpeg\r\n\r\n').encode() + open(arquivo, 'rb').read() + b'\r\n'
    corpo += f'--{b}--\r\n'.encode()
    req = urllib.request.Request(url, data=corpo, headers={'Content-Type': f'multipart/form-data; boundary={b}'})
    try:
        return json.load(urllib.request.urlopen(req, timeout=300))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()[:500])


def publica_fb(item, seco=False):
    tipo, legenda = item['tipo'], item.get('legenda', '')
    if tipo in ('reel', 'reel_teste') and not item.get('sem_rodape'):  # sem_rodape: legenda exatamente como aprovada
        legenda = com_rodape(legenda)
    arqs = baixa(item['arquivos'])
    if tipo == 'reel':
        video = arqs[0]
        pp = PAGE == CFG.get('pp', {}).get('pagina')
        ig_mus = CFG['pp']['ig_user_id'] if pp else CFG['ig_user_id']
        mus = item.get('pp_musica' if pp else 'musica') or musica.escolhe(api, CFG, ig_mus, item, 'pp_musica' if pp else 'musica', log)
        misturado = musica.mistura_fb(api, CFG, ig_mus, mus, video, log)
        if misturado:
            video = misturado
            log(f"musica FB {item['id']}: {mus.get('titulo')} misturada no vídeo")
        ini = api(f"{PAGE}/video_reels", {'upload_phase': 'start'})
        vid = ini['video_id']
        dados = open(video, 'rb').read()
        req = urllib.request.Request(f"https://rupload.facebook.com/video-upload/v21.0/{vid}", data=dados, headers={
            'Authorization': f'OAuth {TOKEN}', 'offset': '0', 'file_size': str(len(dados))})
        try:
            urllib.request.urlopen(req, timeout=600).read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"upload do video no Facebook: {e.code} {e.read().decode()[:300]}")
        api(f"{PAGE}/video_reels", {'upload_phase': 'finish', 'video_id': vid, 'description': legenda,
                                     'video_state': 'DRAFT' if seco else 'PUBLISHED'})
        return vid, f"https://www.facebook.com/reel/{vid}"
    if tipo == 'imagem':
        r = multipart(f"{G}/{PAGE}/photos", {'message': legenda, 'published': 'false' if seco else 'true',
                                              'access_token': TOKEN}, arqs[0])
        return r.get('post_id') or r['id'], f"https://www.facebook.com/{r.get('post_id') or r['id']}"
    fotos = [multipart(f"{G}/{PAGE}/photos", {'published': 'false', 'temporary': 'true' if seco else 'false',
                                               'access_token': TOKEN}, a)['id'] for a in arqs]
    campos = {'message': legenda, 'published': 'false' if seco else 'true'}
    for n, f in enumerate(fotos):
        campos[f'attached_media[{n}]'] = json.dumps({'media_fbid': f})
    r = api(f"{PAGE}/feed", campos)
    return r['id'], f"https://www.facebook.com/{r['id']}"


def executa_fb(item, fila, seco=False):
    log(f"facebook {item['id']} ({item['tipo']})")
    try:
        pid, link = publica_fb(item, seco)
        if seco:
            log(f"SECO FB ok {item['id']}: rascunho/nao publicado {pid}")
            return
        item.update(fb_status='publicado', fb_post_id=pid, fb_link=link)
        salva(fila)
        log(f"ok FB {item['id']} -> {link}")
    except Exception as e:
        if seco:
            log(f"SECO FB ERRO {item['id']}: {e}")
            return
        item['fb_tentativas'] = item.get('fb_tentativas', 0) + 1
        item['fb_erro'] = str(e)[:500]
        if item['fb_tentativas'] >= 3:
            item['fb_status'] = 'erro'
        salva(fila)
        log(f"ERRO FB {item['id']}: {e}")


# ---------------- Impulsionamento (Meta Ads) ----------------
ADS_TOKEN = os.environ.get('ADS_TOKEN') or CFG.get('ads_token')
ADS = CFG.get('ads', {})
GA = 'https://graph.facebook.com/v23.0'


def ads_api(path, campos=None, metodo='POST'):
    campos = dict(campos or {}, access_token=ADS_TOKEN)
    if metodo == 'GET':
        req = urllib.request.Request(f"{GA}/{path}?{urllib.parse.urlencode(campos)}")
    else:
        req = urllib.request.Request(f"{GA}/{path}", data=urllib.parse.urlencode(campos).encode())
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read().decode()[:600])


def gasto_do_mes(fila, mes):
    return sum(i['ads']['valor_centavos'] for i in fila
               if i.get('ads', {}).get('criado_em', '').startswith(mes) and i['ads'].get('status') == 'criado')


def impulsiona(item, fila, pausado=False):
    """Cria um impulsionamento de engajamento de 24h para o reel publicado."""
    if not ADS.get('ativo') or not ADS_TOKEN or item['tipo'] != 'reel' or item.get('impulsionar') is False or item.get('ads', {}).get('status') == 'criado':
        return
    agora = datetime.datetime.now(TZ)
    mes = agora.strftime('%Y-%m')
    valor = int(ADS['valor_reel_centavos'])
    try:  # confere também o gasto real na Meta (não depende da fila estar salva)
        real = sum(float(x.get('spend', 0)) for x in ads_api(f"{ADS['conta']}/insights", {'date_preset': 'this_month', 'fields': 'spend'}, 'GET').get('data', []))
        real = int(real * 100)
    except Exception as e:
        log(f"ADS: não consegui conferir o gasto real ({e}); sem impulsionar desta vez")
        return
    if max(gasto_do_mes(fila, mes), real) + valor > int(ADS['teto_mensal_centavos']):
        log(f"ADS: teto do mês atingido, {item['id']} não foi impulsionado")
        item['ads'] = {'status': 'teto', 'criado_em': agora.isoformat(timespec='seconds')}
        salva(fila)
        return
    conta = ADS['conta']
    status = 'PAUSED' if pausado else 'ACTIVE'
    try:
        camp = ADS.get('campanha_id')
        if not camp:
            camp = ads_api(f"{conta}/campaigns", {'name': 'Postador - Engajamento Reels', 'objective': 'OUTCOME_ENGAGEMENT',
                                                 'status': 'ACTIVE', 'special_ad_categories': '[]',
                                                 'is_adset_budget_sharing_enabled': 'false'})['id']
            ADS['campanha_id'] = camp
            log(f"ADS: campanha criada {camp} (anote em config.json)")
        ini = int(time.time()) + 60
        geo = ({'regions': [{'key': k} for k in ADS['regioes']], 'location_types': ['home', 'recent']}
               if ADS.get('regioes') else {'countries': ['BR']})
        alvo = {'geo_locations': geo, 'age_min': ADS.get('idade_min', 28), 'age_max': ADS.get('idade_max', 65),
                'targeting_automation': {'advantage_audience': 0}}
        conj = ads_api(f"{conta}/adsets", {
            'name': f"{item['id']} {item.get('titulo', '')}"[:100], 'campaign_id': camp, 'lifetime_budget': str(valor),
            'start_time': str(ini), 'end_time': str(ini + 24 * 3600), 'billing_event': 'IMPRESSIONS',
            'optimization_goal': 'POST_ENGAGEMENT', 'destination_type': 'ON_POST',
            'bid_strategy': 'LOWEST_COST_WITHOUT_CAP', 'targeting': json.dumps(alvo), 'status': status})['id']
        cri = ads_api(f"{conta}/adcreatives", {'name': f"{item['id']} reel", 'object_id': PAGE,
                                               'instagram_user_id': IG, 'source_instagram_media_id': item['post_id']})['id']
        ad = ads_api(f"{conta}/ads", {'name': f"{item['id']} reel", 'adset_id': conj,
                                      'creative': json.dumps({'creative_id': cri}), 'status': status})['id']
        item['ads'] = {'status': 'criado' if not pausado else 'teste_pausado', 'valor_centavos': valor,
                       'conjunto': conj, 'anuncio': ad, 'criado_em': agora.isoformat(timespec='seconds'),
                       'termina_em': datetime.datetime.fromtimestamp(ini + 86400, TZ).isoformat(timespec='seconds')}
        salva(fila)
        log(f"ADS ok {item['id']}: R$ {valor / 100:.2f} por 24h (conjunto {conj})")
    except Exception as e:
        item.setdefault('ads', {})
        item['ads'].update(status='erro', erro=str(e)[:500], tentativas=item['ads'].get('tentativas', 0) + 1)
        salva(fila)
        log(f"ADS ERRO {item['id']}: {e}")


def redes_rodada(fila):
    """TikTok e LinkedIn depois do Instagram (nunca atrasa o Instagram)."""
    if SECO:
        return
    try:
        import redes
        redes.roda(fila, salva, limite_tempo=12 * 60)
    except Exception as e:
        log(f"redes: ERRO {str(e)[:300]}")


# ---------------- Patrimônio Paralelo (@patrimonioparalelo) ----------------
# Repete no segundo perfil, com atraso de N dias (padrão 14), cada post normal que saiu no @leoscaldini.
# Mesmo arquivo e mesma legenda, sem a chamada "EU QUERO" (o direct automático só roda no @leoscaldini).
# Também sai na Página do Facebook ligada a ele (pp.pagina). Não vai para TikTok, LinkedIn nem impulsionamento. Um post por rodada, o mais antigo primeiro.
# Registro por item em fila.json: pp_status (publicado | erro) / pp_post_id / pp_link / pp_em / pp_erro / pp_tentativas.
PP = CFG.get('pp', {})
PP_TOKEN = os.environ.get('PP_PAGE_TOKEN') or os.environ.get('IG_PAGE_TOKEN')  # o acesso do app vale para as duas Páginas


def pp_elegivel(i):
    if i.get('status') != 'publicado' or not i.get('publicado_em') or i.get('pp_status') in ('publicado', 'erro', 'nao'):
        return False
    if i['tipo'] not in ('reel', 'carrossel', 'imagem', 'reel_teste'):
        return False
    if i['tipo'] == 'reel_teste' and i['publicado_em'] < PP.get('testes_desde', '2026-12-12'):
        return False  # antes de 12/12 os reels de teste só apareciam para não seguidores
    return i['publicado_em'] >= PP.get('desde', '2026-12-01')


def pp_vencidos(fila, agora=None):
    agora = agora or datetime.datetime.now(TZ)
    atraso = datetime.timedelta(days=PP.get('atraso_dias', 14))
    return sorted((i for i in fila if pp_elegivel(i)
                   and datetime.datetime.fromisoformat(i['publicado_em']) + atraso <= agora),
                  key=lambda i: i['publicado_em'])


def pp_publica(item, seco=False):
    global IG, TOKEN, SECO
    antes = IG, TOKEN, SECO
    IG, TOKEN, SECO = PP['ig_user_id'], PP_TOKEN, seco
    try:
        return publica(item, sem_cta=True)
    finally:
        IG, TOKEN, SECO = antes


_PP_FB_TOKEN = []


def pp_token_pagina():
    """PP_PAGE_TOKEN pode ser a chave da Página ou a chave de usuário estendida; com a de usuário,
    pega a chave da Página Léo Scaldini na hora (o Facebook só aceita post feito pela própria Página)."""
    if not _PP_FB_TOKEN:
        tok = os.environ.get('PP_PAGE_TOKEN')
        if not tok:
            raise RuntimeError('falta o segredo PP_PAGE_TOKEN (chave da Página Léo Scaldini)')
        global TOKEN
        antes, TOKEN = TOKEN, tok
        try:
            r = api(PP['pagina'], {'fields': 'access_token'}, 'GET')
        except Exception:
            r = {}
        finally:
            TOKEN = antes
        _PP_FB_TOKEN.append(r.get('access_token') or tok)
    return _PP_FB_TOKEN[0]


def pp_publica_fb(item, seco=False):
    global PAGE, TOKEN
    tok = pp_token_pagina()
    antes = PAGE, TOKEN
    PAGE, TOKEN = PP['pagina'], tok
    try:
        return publica_fb(item, seco)
    finally:
        PAGE, TOKEN = antes


def pp_fb(item, fila):
    """Facebook da Página ligada ao Patrimônio Paralelo, logo depois do Instagram do PP."""
    if not PP.get('pagina') or not PP.get('facebook', True):
        return
    try:
        pid, link = pp_publica_fb(item)
        item.update(pp_fb_status='publicado', pp_fb_post_id=pid, pp_fb_link=link)
        item.pop('pp_fb_erro', None)
        salva(fila)
        log(f"ok PP FB {item['id']} -> {link}")
    except Exception as e:
        item['pp_fb_tentativas'] = item.get('pp_fb_tentativas', 0) + 1
        item['pp_fb_erro'] = str(e)[:500]
        item['pp_fb_status'] = 'erro' if item['pp_fb_tentativas'] >= 3 else 'pendente'
        salva(fila)
        log(f"ERRO PP FB {item['id']}: {str(e)[:300]}")


def pp_checa():
    global TOKEN
    antes, TOKEN = TOKEN, PP_TOKEN
    try:
        eu = api('me', {'fields': 'id,name'}, 'GET')
        log('PP token de: ' + json.dumps(eu, ensure_ascii=False))
        ig = api(PP['ig_user_id'], {'fields': 'username,media_count,followers_count'}, 'GET')
        log('PP instagram: ' + json.dumps(ig, ensure_ascii=False))
    finally:
        TOKEN = antes


def pp_rodada(fila, seco_ids=None):
    if seco_ids:  # teste: monta o post no Patrimônio Paralelo sem publicar (Facebook vira rascunho)
        so_fb = seco_ids[0] == 'fb'
        for alvo in seco_ids[1:] if so_fb else seco_ids:
            item = next(i for i in fila if i['id'] == alvo)
            if not so_fb:
                try:
                    pp_publica(item, seco=True)
                    log(f"SECO PP ok {alvo}: container pronto, nao publicado")
                except Exception as e:
                    log(f"SECO PP ERRO {alvo}: {str(e)[:300]}")
            try:
                pid, _ = pp_publica_fb(item, seco=True)
                log(f"SECO PP FB ok {alvo}: rascunho/nao publicado {pid}")
            except Exception as e:
                log(f"SECO PP FB ERRO {alvo}: {str(e)[:300]}")
        return
    if SECO or not PP.get('ativo') or not PP_TOKEN or not PP.get('ig_user_id'):
        return
    atrasado = next((i for i in fila if i.get('pp_status') == 'publicado' and i.get('pp_fb_status') == 'pendente'), None)
    if atrasado:  # Facebook do PP que falhou antes
        pp_fb(atrasado, fila)
    fila_pp = pp_vencidos(fila)
    if not fila_pp:
        return
    item = fila_pp[0]
    log(f"patrimonio paralelo {item['id']} ({item['tipo']}), saiu no leoscaldini em {item['publicado_em'][:16]}")
    try:
        pid, link = pp_publica(item)
        item.update(pp_status='publicado', pp_post_id=pid, pp_link=link,
                    pp_em=datetime.datetime.now(TZ).isoformat(timespec='seconds'))
        item.pop('pp_erro', None)
        salva(fila)
        log(f"ok PP {item['id']} -> {link}")
        pp_fb(item, fila)
    except Exception as e:
        item['pp_tentativas'] = item.get('pp_tentativas', 0) + 1
        item['pp_erro'] = str(e)[:500]
        if item['pp_tentativas'] >= 3 or '"is_transient":false' in str(e):
            item['pp_status'] = 'erro'
        salva(fila)
        log(f"ERRO PP {item['id']}: {str(e)[:300]}")


def main():
    fila = carrega()
    if '--status' in sys.argv:
        for i in fila:
            print(f"{i['quando'][:16]}  {i['tipo']:9} {i['status']:10} {i.get('titulo', '')}")
        return
    if '--so-responder' in sys.argv:  # só atende quem comentou a palavra-chave, sem publicar nada
        import responder
        responder.roda()
        return
    if '--seco' in sys.argv and '--teste' not in sys.argv:
        for alvo in sys.argv[sys.argv.index('--seco') + 1:]:
            executa(next(i for i in fila if i['id'] == alvo), fila)
        return
    if '--seco-fb' in sys.argv:
        for alvo in sys.argv[sys.argv.index('--seco-fb') + 1:]:
            executa_fb(next(i for i in fila if i['id'] == alvo), fila, seco=True)
        return
    if '--checa' in sys.argv:
        log('IG: ' + api(IG, {'fields': 'username'}, 'GET')['username'])
        try:  # o direct automático (resposta privada a comentário) precisa da permissão de mensagens do Instagram
            api(f"{PAGE}/conversations", {'platform': 'instagram', 'limit': 1, 'fields': 'id'}, 'GET')
            log('DIRECT: permissão de mensagens do Instagram ok')
        except Exception as e:
            log(f'DIRECT: sem acesso às mensagens do Instagram ({str(e)[:200]})')
        try:
            log('ADS: ' + (ads_api(ADS['conta'], {'fields': 'name,account_status'}, 'GET')['name'] if ADS_TOKEN else 'SEM TOKEN'))
        except Exception as e:
            log(f'ADS: erro ({str(e)[:150]})')
        return
    if '--teste-ads' in sys.argv:
        alvo = sys.argv[sys.argv.index('--teste-ads') + 1]
        return impulsiona(next(i for i in fila if i['id'] == alvo), fila, pausado=True)
    if '--teste' in sys.argv:
        alvo = sys.argv[sys.argv.index('--teste') + 1]
        item = next(i for i in fila if i['id'] == alvo)
        return executa(item, fila)

    if '--pp-checa' in sys.argv:
        return pp_checa()
    if '--pp-seco' in sys.argv:
        return pp_rodada(fila, sys.argv[sys.argv.index('--pp-seco') + 1:])

    if '--autoriza-linkedin' in sys.argv:
        import redes
        redes.li_autoriza(os.environ['LINKEDIN_CODIGO'])
        return
    if '--autoriza-tiktok' in sys.argv:
        import redes
        return redes.tt_autoriza(os.environ['TIKTOK_CODIGO'])
    if '--rede-teste' in sys.argv:  # publica 1 item já postado no Instagram numa rede: --rede-teste tt|li ID
        import redes
        rede, alvo = sys.argv[sys.argv.index('--rede-teste') + 1:][:2]
        item = next(i for i in fila if i['id'] == alvo)
        if rede == 'ttleg':  # só manda por e-mail a legenda do rascunho do TikTok
            redes.manda_legenda_tt(item)
            return
        for r in rede.split(','):  # aceita várias redes de uma vez: yt,li,tt
            if item.get(f'{r}_status') in ('publicado', 'rascunho'):
                log(f'{r} {alvo}: já {item[f"{r}_status"]}, não reposta')
                continue
            redes.tenta(item, r, fila, salva)
            if r == 'tt' and item.get('tt_status') == 'rascunho':
                redes.manda_legenda_tt(item)
        redes.registro(fila)
        return

    # Quem comentou a palavra-chave: agora roda a cada 5 min no workflow responder.yml (não aqui,
    # para os dois não mandarem o mesmo direct duas vezes)

    # Testes por tese: a cada 48h promove a vencedora e mata a perdedora; reorganiza os horários
    try:
        import teses
        teses.roda(fila, api, log)
        salva(fila)
    except Exception as e:
        log(f"teses: ERRO {str(e)[:300]}")

    # Impulsionamento que falhou ou ficou de fora (reel publicado há menos de 12h)
    for i in fila:
        a = i.get('ads', {})
        if (i['tipo'] == 'reel' and i['status'] == 'publicado' and a.get('status') in (None, 'erro')
                and a.get('tentativas', 0) < 3 and i.get('publicado_em')
                and datetime.datetime.now(TZ) - datetime.datetime.fromisoformat(i['publicado_em']) < datetime.timedelta(hours=12)):
            impulsiona(i, fila)
            break

    # Facebook atrasado (falhou antes ou ficou de fora): tenta antes do próximo Instagram
    for i in fila:
        if i['status'] == 'publicado' and i.get('fb_status') == 'pendente':
            executa_fb(i, fila)
            break

    agora = datetime.datetime.now(TZ)
    vencidos = [i for i in fila if i['status'] == 'pendente'
                and datetime.datetime.fromisoformat(i['quando']) <= agora + datetime.timedelta(minutes=5)]
    if not vencidos:
        log('nada vencido na fila')
        redes_rodada(fila)
        pp_rodada(fila)
        return
    # um post por rodada: o normal mais antigo; sem normal vencido, o reel de teste mais antigo (sai como reel normal)
    normais = sorted((i for i in vencidos if i['tipo'] != 'reel_teste'), key=lambda i: i['quando'])
    testes = sorted((i for i in vencidos if i['tipo'] == 'reel_teste'), key=lambda i: i['quando'])
    for item in (normais + testes)[:1]:
        executa(item, fila)

    redes_rodada(fila)
    pp_rodada(fila)

    # aviso do acesso da Meta: precisa renovar o login antes de expirar
    expira = CFG.get('acesso_expira_em')
    if expira and time.time() > expira - 10 * 86400:
        avisa('Instagram: renovar acesso', 'O acesso da Meta expira em menos de 10 dias. Peça ao Claude para renovar.')


if __name__ == '__main__':
    main()

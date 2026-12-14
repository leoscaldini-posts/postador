#!/usr/bin/env python3
"""Envio das aulas para o YouTube (YouTube Data API v3, gratuita), rodando no GitHub Actions.

Nada secreto fica neste repositório público:
  - YT_CLIENT_ID e YT_CLIENT_SECRET ficam nos secrets do GitHub;
  - o refresh token fica cifrado (com o client secret) em tokens/youtube.enc;
  - o vídeo chega CIFRADO num ramo envio/NOME (feito por youtube/empacota.py com a chave pública
    youtube/chave_publica.pem); só esta rotina tem a chave privada (cifrada com o client secret em
    tokens/youtube_chave.enc), então ninguém que veja o repositório consegue assistir;
  - o resultado (link) volta cifrado para quem empacotou, no mesmo ramo; o log público não mostra o link.

Uso (pelo workflow "Enviar aula ao YouTube"):
  python3 youtube/envio.py --autoriza CODIGO     # uma vez: troca o código da tela do Google pelo token
  python3 youtube/envio.py --envia envio/NOME PASTA_DO_RAMO

Dentro do pacote vai meta.json: {"titulo": "...", "descricao": "...", "privacidade": "unlisted"}
Privacidade aceita: unlisted (padrão) ou private. Nunca público por aqui.
"""
import glob, json, os, shutil, subprocess, sys, tarfile, tempfile, time, urllib.parse
import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENC = os.path.join(BASE, 'tokens', 'youtube.enc')
CHAVE_ENC = os.path.join(BASE, 'tokens', 'youtube_chave.enc')
CHAVE_PUB = os.path.join(BASE, 'youtube', 'chave_publica.pem')
REDIRECT = 'http://localhost'
PEDACO = 16 * 1024 * 1024


def _openssl(dados, decifra=False):
    args = ['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-a', '-A', '-pass', 'env:YT_PASS']
    args.insert(3, '-d' if decifra else '-salt')
    r = subprocess.run(args, input=dados.encode(), capture_output=True, check=True,
                       env=dict(os.environ, YT_PASS=os.environ['YT_CLIENT_SECRET']))
    return r.stdout.decode()


def _cliente():
    cid, cs = os.environ.get('YT_CLIENT_ID'), os.environ.get('YT_CLIENT_SECRET')
    if not (cid and cs):
        sys.exit('Faltam os secrets YT_CLIENT_ID / YT_CLIENT_SECRET no GitHub.')
    return cid, cs


def autoriza(codigo):
    cid, cs = _cliente()
    codigo = codigo.strip()
    if codigo.startswith('http'):
        codigo = urllib.parse.parse_qs(urllib.parse.urlparse(codigo).query).get('code', [''])[0]
    r = requests.post('https://oauth2.googleapis.com/token', timeout=60, data={
        'code': codigo, 'client_id': cid, 'client_secret': cs,
        'redirect_uri': REDIRECT, 'grant_type': 'authorization_code'}).json()
    if 'refresh_token' not in r:
        sys.exit(f"Autorização recusada: {r.get('error')} {r.get('error_description', '')}")
    os.makedirs(os.path.dirname(ENC), exist_ok=True)
    open(ENC, 'w').write(_openssl(json.dumps({'refresh_token': r['refresh_token'],
                                              'em': time.strftime('%Y-%m-%dT%H:%M:%S%z')})))
    print('YouTube autorizado. Token guardado cifrado.')
    garante_chaves()


def garante_chaves():
    """Cria (uma vez) o par de chaves que protege os vídeos no caminho até aqui."""
    if os.path.exists(CHAVE_ENC) and os.path.exists(CHAVE_PUB):
        return
    os.makedirs(os.path.dirname(CHAVE_ENC), exist_ok=True)
    d = tempfile.mkdtemp()
    priv = os.path.join(d, 'priv.pem')
    subprocess.run(['openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:4096', '-out', priv],
                   check=True, capture_output=True)
    subprocess.run(['openssl', 'pkey', '-in', priv, '-pubout', '-out', CHAVE_PUB], check=True, capture_output=True)
    open(CHAVE_ENC, 'w').write(_openssl(open(priv).read()))
    shutil.rmtree(d)
    print('Chave dos vídeos criada.')


def _decifra_pacote(dir_pacote, priv_pem, saida):
    """chave.enc (RSA-OAEP) abre a chave do AES; partes .partNNN juntas = tar cifrado."""
    chave = os.path.join(dir_pacote, '_chave.bin')
    subprocess.run(['openssl', 'pkeyutl', '-decrypt', '-inkey', priv_pem, '-pkeyopt', 'rsa_padding_mode:oaep',
                    '-in', os.path.join(dir_pacote, 'chave.enc'), '-out', chave], check=True, capture_output=True)
    cifrado = os.path.join(dir_pacote, '_tudo.enc')
    with open(cifrado, 'wb') as out:
        for parte in sorted(glob.glob(os.path.join(dir_pacote, 'pacote.part*'))):
            with open(parte, 'rb') as f:
                shutil.copyfileobj(f, out)
    subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-pass', f'file:{chave}',
                    '-in', cifrado, '-out', saida], check=True, capture_output=True)
    os.remove(chave)
    os.remove(cifrado)


def _cifra_para(pub_pem, dados, destino_dir):
    """Cifra dados (bytes) para quem tem a chave privada de pub_pem: resultado.enc + resultado.chave."""
    chave = os.urandom(32).hex()
    kf = os.path.join(destino_dir, '_k')
    open(kf, 'w').write(chave)
    subprocess.run(['openssl', 'pkeyutl', '-encrypt', '-pubin', '-inkey', pub_pem, '-pkeyopt', 'rsa_padding_mode:oaep',
                    '-in', kf, '-out', os.path.join(destino_dir, 'resultado.chave')], check=True, capture_output=True)
    subprocess.run(['openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-salt', '-pass', f'file:{kf}',
                    '-out', os.path.join(destino_dir, 'resultado.enc')], input=dados, check=True, capture_output=True)
    os.remove(kf)


def token():
    cid, cs = _cliente()
    if not os.path.exists(ENC):
        sys.exit('YouTube ainda não autorizado.')
    rt = json.loads(_openssl(open(ENC).read(), decifra=True))['refresh_token']
    r = requests.post('https://oauth2.googleapis.com/token', timeout=60, data={
        'client_id': cid, 'client_secret': cs, 'refresh_token': rt, 'grant_type': 'refresh_token'}).json()
    if 'access_token' not in r:
        sys.exit(f"Token recusado: {r.get('error')} (se for invalid_grant, autorizar de novo)")
    return r['access_token']


def sobe_video(arquivo, meta):
    priv = meta.get('privacidade', 'unlisted')
    if priv not in ('unlisted', 'private', 'public'):
        priv = 'unlisted'
    corpo = {'snippet': {'title': meta['titulo'][:100], 'description': meta.get('descricao', '')[:5000],
                         'categoryId': str(meta.get('categoria', '27')),
                         'defaultLanguage': 'pt-BR', 'defaultAudioLanguage': 'pt-BR'},
             'status': {'privacyStatus': priv, 'selfDeclaredMadeForKids': False, 'embeddable': True}}
    if meta.get('tags'):
        corpo['snippet']['tags'] = meta['tags']
    tam = os.path.getsize(arquivo)
    tok = token()
    ini = requests.post('https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status',
                        json=corpo, timeout=60, headers={'Authorization': f'Bearer {tok}',
                                                         'X-Upload-Content-Type': 'video/*',
                                                         'X-Upload-Content-Length': str(tam)})
    if ini.status_code != 200:
        raise RuntimeError(f'início recusado ({ini.status_code}): {ini.text[:400]}')
    sessao, feito, falhas = ini.headers['Location'], 0, 0
    with open(arquivo, 'rb') as f:
        while True:
            f.seek(feito)
            dado = f.read(PEDACO)
            try:
                r = requests.put(sessao, data=dado, timeout=900, headers={
                    'Authorization': f'Bearer {tok}', 'Content-Range': f'bytes {feito}-{feito + len(dado) - 1}/{tam}'})
            except requests.RequestException:
                r = None
            if r is not None and r.status_code in (200, 201):
                return r.json(), priv
            if r is not None and r.status_code == 308:
                faixa = r.headers.get('Range')
                feito = int(faixa.split('-')[1]) + 1 if faixa else 0
                falhas = 0
                print(f'  {feito * 100 // tam}% enviado', flush=True)
                continue
            falhas += 1
            if falhas > 8 or (r is not None and r.status_code not in (401, 500, 502, 503, 504)):
                raise RuntimeError(f'envio falhou: {r.status_code if r is not None else "rede"} {r.text[:300] if r is not None else ""}')
            if r is not None and r.status_code == 401:
                tok = token()
            time.sleep(min(60, 2 ** falhas))
            q = requests.put(sessao, timeout=60, headers={'Authorization': f'Bearer {tok}', 'Content-Range': f'bytes */{tam}'})
            if q.status_code in (200, 201):
                return q.json(), priv
            faixa = q.headers.get('Range')
            feito = int(faixa.split('-')[1]) + 1 if faixa else 0


def _git(*args, cwd=None):
    return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def envia(ramo, pac):
    """pac = pasta onde o workflow já baixou o ramo envio/NOME (com permissão de push)."""
    if not ramo.startswith('envio/'):
        sys.exit('O ramo precisa começar com envio/.')
    _cliente()
    if not os.path.exists(CHAVE_ENC):
        sys.exit('Chave dos vídeos ainda não existe (autorize primeiro).')
    trab = tempfile.mkdtemp()
    if os.path.exists(os.path.join(pac, 'resultado.enc')):
        print('Esse pacote já foi enviado antes; nada a fazer.')
        return
    priv = os.path.join(trab, 'priv.pem')
    open(priv, 'w').write(_openssl(open(CHAVE_ENC).read(), decifra=True))
    tar = os.path.join(trab, 'pacote.tar')
    _decifra_pacote(pac, priv, tar)
    os.remove(priv)
    conteudo = os.path.join(trab, 'conteudo')
    with tarfile.open(tar) as t:
        for m in t.getmembers():
            if not m.isfile() or '/' in m.name or m.name.startswith('.'):
                sys.exit('Pacote com conteúdo inesperado.')
        t.extractall(conteudo)
    os.remove(tar)
    meta = json.load(open(os.path.join(conteudo, 'meta.json')))
    videos = [f for f in os.listdir(conteudo) if f.lower().endswith(('.mp4', '.mov', '.m4v', '.mkv', '.webm'))]
    if not videos:
        sys.exit('Pacote sem vídeo.')
    video = os.path.join(conteudo, videos[0])
    print(f"Vídeo aberto ({os.path.getsize(video) // 1024 // 1024} MB). Enviando ao YouTube...", flush=True)
    try:
        v, priv_pedida = sobe_video(video, meta)
        res = {'ok': True, 'id': v['id'], 'link': f"https://youtu.be/{v['id']}",
               'canal': v['snippet'].get('channelTitle'), 'titulo': v['snippet'].get('title'),
               'privacidade_pedida': priv_pedida,
               'privacidade_no_youtube': v['status'].get('privacyStatus'),
               'em': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        print('Enviado ao YouTube. Resultado devolvido cifrado no ramo.')
    except Exception as e:  # noqa
        res = {'ok': False, 'erro': str(e)[:800], 'em': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        print('Falhou; detalhe devolvido cifrado no ramo.')
    # troca o conteúdo do ramo pelo resultado cifrado (o vídeo cifrado sai do ramo)
    resp_pub = os.path.join(conteudo, 'resposta.pem')
    for f in os.listdir(pac):
        if f != '.git':
            os.remove(os.path.join(pac, f))
    _cifra_para(resp_pub, json.dumps(res, ensure_ascii=False).encode(), pac)
    _git('checkout', '--quiet', '--orphan', 'resultado', cwd=pac)
    _git('add', '-A', cwd=pac)
    _git('-c', 'user.name=postador', '-c', 'user.email=postador@users.noreply.github.com',
         'commit', '--quiet', '-m', 'youtube: resultado', cwd=pac)
    _git('push', '--quiet', '--force', 'origin', f'HEAD:refs/heads/{ramo}', cwd=pac)
    shutil.rmtree(trab)
    if not res['ok']:
        sys.exit(1)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--autoriza':
        autoriza(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == '--envia':
        envia(sys.argv[2], os.path.abspath(sys.argv[3]))
    else:
        sys.exit(__doc__)

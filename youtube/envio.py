#!/usr/bin/env python3
"""Envio das aulas para o YouTube (YouTube Data API v3, gratuita), rodando no GitHub Actions.

Nada secreto fica neste repositório público:
  - YT_CLIENT_ID e YT_CLIENT_SECRET ficam nos secrets do GitHub;
  - o refresh token fica cifrado (com o client secret) em tokens/youtube.enc;
  - o vídeo chega como anexo de um RASCUNHO de release (rascunho só é visível para quem tem acesso
    de escrita ao repositório) e é apagado depois do envio;
  - o link do vídeo não vai para o log público: fica no texto do próprio rascunho.

Uso (pelo workflow "Enviar aula ao YouTube"):
  python3 youtube/envio.py --autoriza CODIGO     # uma vez: troca o código da tela do Google pelo token
  python3 youtube/envio.py --envia NOME_DO_RASCUNHO

Texto do rascunho (JSON): {"titulo": "...", "descricao": "...", "privacidade": "unlisted"}
Privacidade aceita: unlisted (padrão) ou private. Nunca público por aqui.
"""
import json, os, subprocess, sys, time, urllib.parse
import requests

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENC = os.path.join(BASE, 'tokens', 'youtube.enc')
REDIRECT = 'http://localhost'
REPO = os.environ.get('GITHUB_REPOSITORY', 'leoscaldini-posts/postador')
GH = 'https://api.github.com'
PEDACO = 16 * 1024 * 1024


def gh_headers(extra=None):
    h = {'Authorization': f"Bearer {os.environ['GH_TOKEN']}", 'Accept': 'application/vnd.github+json'}
    h.update(extra or {})
    return h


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
    if priv not in ('unlisted', 'private'):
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


def envia(nome):
    rels = requests.get(f'{GH}/repos/{REPO}/releases?per_page=100', headers=gh_headers(), timeout=60).json()
    rel = next((r for r in rels if r.get('draft') and (r.get('name') == nome or r.get('tag_name') == nome)), None)
    if not rel:
        sys.exit(f'Rascunho "{nome}" não encontrado.')
    try:
        meta = json.loads(rel.get('body') or '{}')
    except json.JSONDecodeError:
        sys.exit('Texto do rascunho não é JSON válido.')
    if meta.get('resultado'):
        print('Esse rascunho já foi enviado antes; nada a fazer.')
        return
    videos = [a for a in rel.get('assets', []) if a['name'].lower().endswith(('.mp4', '.mov', '.m4v', '.mkv', '.webm'))]
    if not videos:
        sys.exit('Rascunho sem vídeo anexado.')
    a = videos[0]
    destino = f"/tmp/{a['name']}"
    with requests.get(a['url'], headers=gh_headers({'Accept': 'application/octet-stream'}), stream=True, timeout=900) as d:
        d.raise_for_status()
        with open(destino, 'wb') as f:
            for bloco in d.iter_content(1024 * 1024):
                f.write(bloco)
    print(f"Vídeo baixado ({os.path.getsize(destino) // 1024 // 1024} MB). Enviando ao YouTube...", flush=True)
    try:
        v, priv = sobe_video(destino, meta)
        meta['resultado'] = {'ok': True, 'id': v['id'], 'link': f"https://youtu.be/{v['id']}",
                             'canal': v['snippet'].get('channelTitle'), 'privacidade_pedida': priv,
                             'privacidade_no_youtube': v['status'].get('privacyStatus'),
                             'em': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        print('Enviado ao YouTube. Resultado guardado no rascunho.')
    except Exception as e:  # noqa
        meta['resultado'] = {'ok': False, 'erro': str(e)[:500], 'em': time.strftime('%Y-%m-%dT%H:%M:%S%z')}
        print('Falhou; detalhe guardado no rascunho.')
    requests.patch(f"{GH}/repos/{REPO}/releases/{rel['id']}", headers=gh_headers(), timeout=60,
                   json={'body': json.dumps(meta, ensure_ascii=False, indent=1)})
    if meta['resultado']['ok']:
        requests.delete(f"{GH}/repos/{REPO}/releases/assets/{a['id']}", headers=gh_headers(), timeout=60)
    else:
        sys.exit(1)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--autoriza':
        autoriza(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == '--envia':
        envia(sys.argv[2])
    else:
        sys.exit(__doc__)

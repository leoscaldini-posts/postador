#!/usr/bin/python3
"""Container de reel por link público, com e sem música. NÃO publica."""
import json, os, time, urllib.request, urllib.parse
CFG = json.load(open('config.json')); TOKEN = os.environ['IG_PAGE_TOKEN']; IG = CFG['ig_user_id']
def api(path, campos, metodo='GET'):
    campos = dict(campos, access_token=TOKEN); url = f"https://graph.facebook.com/v23.0/{path}"
    req = urllib.request.Request(url + '?' + urllib.parse.urlencode(campos)) if metodo == 'GET' else urllib.request.Request(url, data=urllib.parse.urlencode(campos).encode())
    try: return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e: return {'ERRO': e.read().decode()[:400]}
url = 'https://raw.githubusercontent.com/leoscaldini-posts/postador/main/videos/v2/aula5-compra-locacao/15-Cacapava-ou-Ubatuba.mp4'
print('link responde:', urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=60).status)
mus = json.dumps({'audio_id': '1579921342191993', 'audio_volume': 10, 'video_volume': 100})
for nome, extra in [('sem musica', {}), ('com musica', {'audio_configuration': mus}), ('com musica v21', {'audio_configuration': mus, '_v': 'v21'})]:
    extra.pop('_v', None)
    r = api(f'{IG}/media', dict({'media_type': 'REELS', 'share_to_feed': 'true', 'caption': 'teste', 'video_url': url}, **extra), 'POST')
    print(nome, 'criar:', r)
    if 'id' not in r: continue
    for _ in range(40):
        s = api(r['id'], {'fields': 'status_code,status'})
        if s.get('status_code') in ('FINISHED', 'ERROR', 'EXPIRED') or 'ERRO' in s: break
        time.sleep(8)
    print(nome, 'status:', s)
print('NADA FOI PUBLICADO.')

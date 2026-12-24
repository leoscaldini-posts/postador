"""Teste: o Instagram aceita música (audio_configuration) num carrossel? Não publica nada."""
import json, os, time, urllib.request, urllib.parse
CFG = json.load(open('config.json')); TOKEN = os.environ['IG_PAGE_TOKEN']; IG = CFG['ig_user_id']
G = 'https://graph.facebook.com/v21.0'
def api(path, campos=None, metodo='POST'):
    campos = dict(campos or {}); campos['access_token'] = TOKEN
    url = f"{G}/{path}"
    req = urllib.request.Request(url + '?' + urllib.parse.urlencode(campos)) if metodo == 'GET' else urllib.request.Request(url, data=urllib.parse.urlencode(campos).encode())
    try: return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e: return {'ERRO': e.read().decode()[:600]}
def espera(cid):
    for _ in range(40):
        s = api(cid, {'fields': 'status_code,status'}, 'GET'); print('  status', s)
        if s.get('status_code') in ('FINISHED', 'ERROR', 'EXPIRED') or 'ERRO' in s: return s
        time.sleep(5)
raw = 'https://raw.githubusercontent.com/leoscaldini-posts/postador/main/slides/historinha-festa-ou-casa/'
r = api('ig_audio', {'audio_type': 'music', 'user_id': IG, 'search_query': 'christmas'}, 'GET')
faixas = r.get('audio') or r.get('data') or []
print('busca christmas:', len(faixas), [(m.get('title'), m.get('display_artist'), m.get('audio_id'), m.get('duration_in_ms')) for m in faixas[:8]])
aid = str(faixas[0]['audio_id']) if faixas else None
filhos = []
for n in ('01', '02'):
    f = api(f"{IG}/media", {'image_url': raw + n + '.jpg', 'is_carousel_item': 'true'}); print('filho', n, f)
    if 'id' in f: espera(f['id']); filhos.append(f['id'])
ac = json.dumps({'audio_id': aid, 'audio_volume': 100, 'video_volume': 0})
for nome, extra in [('carrossel+audio', {'audio_configuration': ac}),
                    ('carrossel+audio+media_type REELS? (não)', None)]:
    if extra is None: continue
    c = api(f"{IG}/media", dict({'media_type': 'CAROUSEL', 'children': ','.join(filhos), 'caption': 'teste (não publicar)'}, **extra))
    print(nome, c)
    if 'id' in c:
        espera(c['id'])
        for campos in ('id,status_code,media_type', 'audio_configuration', 'media_audio_type', 'music_metadata'):
            print('  GET', campos, api(c['id'], {'fields': campos}, 'GET'))
# imagem única com áudio
i = api(f"{IG}/media", {'image_url': raw + '01.jpg', 'audio_configuration': ac, 'caption': 'teste'}); print('imagem+audio', i)
if 'id' in i: espera(i['id']); print('  GET', api(i['id'], {'fields': 'audio_configuration'}, 'GET'))
print('FIM: nada foi publicado')

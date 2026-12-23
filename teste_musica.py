#!/usr/bin/python3
"""Confere o reel publicado com música (só leitura)."""
import json, os, subprocess, urllib.request, urllib.parse
CFG = json.load(open('config.json')); TOKEN = os.environ['IG_PAGE_TOKEN']; IG = CFG['ig_user_id']
def api(path, campos):
    try:
        return json.load(urllib.request.urlopen(f"https://graph.facebook.com/v23.0/{path}?" + urllib.parse.urlencode(dict(campos, access_token=TOKEN)), timeout=120))
    except urllib.error.HTTPError as e:
        return {'ERRO': e.read().decode()[:400]}
r = api(f'{IG}/media', {'fields': 'id,permalink,media_product_type,media_audio_type', 'limit': 3})
for m in r.get('data', []): print('IG:', m.get('permalink'), m.get('media_audio_type'))
print('FB:', json.dumps(api('2408321859936249', {'fields': 'status,copyright_check_information'}))[:500])
voz = 'videos/v2/aula5-compra-locacao/14-Imovel-pagando-12-por-cento.mp4'
a = api('ig_audio', {'audio_type': 'music', 'user_id': IG, 'search_query': 'Luna Scott Dugdale'})
m = next((x for x in a.get('audio', []) if x.get('title') == 'Luna' and x.get('download_url')), None)
if not m:
    a = api('ig_audio', {'audio_type': 'music', 'user_id': IG, 'search_query': 'instrumental'})
    m = next((x for x in a.get('audio', []) if x.get('title') == 'Luna'), None)
urllib.request.urlretrieve(m['download_url'], '/tmp/m.m4a')
def vol(args):
    out = subprocess.run(['ffmpeg', '-v', 'info'] + args + ['-f', 'null', '-'], capture_output=True, text=True).stderr
    return [l.split('] ')[1] for l in out.splitlines() if 'mean_volume' in l or 'max_volume' in l]
print('voz:', vol(['-i', voz, '-af', 'volumedetect']))
print('musica cheia:', vol(['-i', '/tmp/m.m4a', '-t', '18', '-af', 'volumedetect']))
for v in (0.08, 0.05):
    f = (f"[0:a]asplit=2[voz][chave];[voz]anullsink;[1:a]volume={v},afade=t=in:d=1[m0];"
         "[m0][chave]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=500,volumedetect")
    print(f'musica no FB a {v} com a voz abaixando:', vol(['-i', voz, '-stream_loop', '-1', '-t', '18', '-i', '/tmp/m.m4a', '-filter_complex', f]))

#!/usr/bin/python3
"""Teste da música da biblioteca do Instagram (Audio API). NÃO publica nada:
busca músicas e cria um container de reel com música, sem chamar media_publish."""
import json, os, sys, time, urllib.request, urllib.parse

CFG = json.load(open('config.json'))
TOKEN = os.environ['IG_PAGE_TOKEN']
IG = CFG['ig_user_id']
PP = CFG.get('pp', {}).get('ig_user_id')


def api(path, campos=None, metodo='GET', v='v23.0'):
    campos = dict(campos or {}, access_token=TOKEN)
    url = f"https://graph.facebook.com/{v}/{path}"
    if metodo == 'GET':
        req = urllib.request.Request(url + '?' + urllib.parse.urlencode(campos))
    else:
        req = urllib.request.Request(url, data=urllib.parse.urlencode(campos).encode())
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        return {'ERRO': e.read().decode()[:600]}


def busca(user, q=None, v='v23.0'):
    c = {'audio_type': 'music', 'user_id': user}
    if q:
        c['search_query'] = q
    r = api('ig_audio', c, v=v)
    if 'ERRO' in r:
        print(f'  ERRO ({v}, {q}): {r["ERRO"]}')
        return []
    itens = r.get('data', [])
    print(f'  {len(itens)} músicas ({v}, busca={q!r})')
    for i in itens[:8]:
        print(f"   - {i.get('title')} | {i.get('display_artist')} | {int(i.get('duration_in_ms') or 0)//1000}s | id {i.get('audio_id') or i.get('id')}")
    return itens


print('== Respostas cruas ==')
for c in [{'audio_type':'music','user_id':IG},{'audio_type':'original_sound','user_id':IG},{'audio_type':'original_sound','user_id':IG,'search_query':'consorcio'},{'audio_type':'music','user_id':IG,'search_query':'Anitta'}]:
    for v in ('v23.0','v24.0'):
        print(v, c, '->', json.dumps(api('ig_audio', c, v=v), ensure_ascii=False)[:700])
print('debug token:', json.dumps(api('me', {'fields':'id,name'}), ensure_ascii=False)[:300])
print('== Músicas em alta (@leoscaldini) ==')
alta = busca(IG) or busca(IG, v='v21.0')
for q in ['motivacional', 'inspiring', 'corporate', 'piano', 'lofi', 'business']:
    busca(IG, q)
if PP:
    print('== Patrimônio Paralelo ==')
    busca(PP)

print('== Tipo de áudio dos últimos reels ==')
r = api(f'{IG}/media', {'fields': 'id,media_product_type,media_audio_type,timestamp', 'limit': 5})
print(json.dumps(r, ensure_ascii=False)[:800])

arq = sys.argv[1] if len(sys.argv) > 1 else ''
escolha = (busca(IG, 'inspiring') or alta)
if arq and escolha and False:
    aid = escolha[0].get('audio_id') or escolha[0].get('id')
    print(f'== Container de teste com música {aid} (sem publicar) ==')
    extra = {'media_type': 'REELS', 'share_to_feed': 'true', 'caption': 'teste (não publicado)',
             'audio_configuration': json.dumps({'audio_id': str(aid), 'audio_volume': 15, 'video_volume': 100}),
             'upload_type': 'resumable'}
    r = api(f'{IG}/media', extra, 'POST')
    print('criar:', json.dumps(r)[:600])
    if 'uri' in r:
        dados = open(arq, 'rb').read()
        req = urllib.request.Request(r['uri'], data=dados, headers={
            'Authorization': f'OAuth {TOKEN}', 'offset': '0', 'file_size': str(len(dados))})
        try:
            print('upload:', urllib.request.urlopen(req, timeout=600).read()[:200])
        except urllib.error.HTTPError as e:
            print('upload ERRO:', e.read().decode()[:400])
        for _ in range(60):
            s = api(r['id'], {'fields': 'status_code,status'})
            print('status:', s)
            if s.get('status_code') in ('FINISHED', 'ERROR', 'EXPIRED') or 'ERRO' in s:
                break
            time.sleep(10)
    print('NADA FOI PUBLICADO (media_publish não é chamado).')

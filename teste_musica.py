#!/usr/bin/python3
"""Teste 2: música da biblioteca embutida no vídeo do Facebook. NÃO publica nada:
sobe o reel no Facebook como RASCUNHO e lê a checagem de direitos autorais."""
import json, os, sys, time, subprocess, urllib.request, urllib.parse

CFG = json.load(open('config.json'))
TOKEN = os.environ['IG_PAGE_TOKEN']
IG, PAGE = CFG['ig_user_id'], CFG['page_id']


def api(path, campos=None, metodo='GET', v='v23.0'):
    campos = dict(campos or {}, access_token=TOKEN)
    url = f"https://graph.facebook.com/{v}/{path}"
    req = urllib.request.Request(url + '?' + urllib.parse.urlencode(campos)) if metodo == 'GET' else \
        urllib.request.Request(url, data=urllib.parse.urlencode(campos).encode())
    try:
        return json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e:
        return {'ERRO': e.read().decode()[:600]}


r = api('ig_audio', {'audio_type': 'music', 'user_id': IG, 'search_query': 'motivacional'})
musicas = r.get('audio') or []
print('campos de uma música:', sorted(musicas[0].keys()) if musicas else r)
m = next((x for x in musicas if x.get('download_url')), None)
if not m:
    print('nenhuma música com download_url'); sys.exit(0)
print('escolhida:', m['title'], '|', m.get('display_artist'), '|', m['duration_in_ms'] // 1000, 's')
urllib.request.urlretrieve(m['download_url'], '/tmp/musica.m4a')
print('duração do arquivo baixado:', subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', '/tmp/musica.m4a']).decode().strip(), 's')
video = sys.argv[1]
subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-stream_loop', '-1', '-i', '/tmp/musica.m4a',
                '-filter_complex', '[1:a]volume=0.12,afade=t=in:d=1[m];[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]',
                '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000', '-shortest', '/tmp/teste-fb.mp4'], check=True)
os.makedirs('saida', exist_ok=True)
subprocess.run(['cp', '/tmp/teste-fb.mp4', 'saida/teste-fb-com-musica.mp4'])

ini = api(f'{PAGE}/video_reels', {'upload_phase': 'start'}, 'POST')
print('fb start:', ini)
vid = ini['video_id']
dados = open('/tmp/teste-fb.mp4', 'rb').read()
req = urllib.request.Request(f'https://rupload.facebook.com/video-upload/v23.0/{vid}', data=dados, headers={
    'Authorization': f'OAuth {TOKEN}', 'offset': '0', 'file_size': str(len(dados))})
print('upload:', urllib.request.urlopen(req, timeout=600).read()[:200])
print('finish (RASCUNHO):', api(f'{PAGE}/video_reels', {'upload_phase': 'finish', 'video_id': vid, 'video_state': 'DRAFT',
                                                         'description': 'teste (rascunho, não publicado)'}, 'POST'))
for _ in range(30):
    time.sleep(20)
    c = api(vid, {'fields': 'status,copyright_check_information'})
    print('checagem:', json.dumps(c, ensure_ascii=False)[:900])
    cc = (c.get('copyright_check_information') or {}).get('status') or {}
    if cc.get('status') == 'complete' or 'ERRO' in c:
        break
print('NADA FOI PUBLICADO (rascunho no Facebook).')

#!/usr/bin/python3
"""Só leitura: métricas dos posts do Instagram desde uma data, impulsionamentos e o Short do YouTube.
python3 metricas.py 2026-12-19 [yt_id ...]  -> imprime JSON (não grava nada na fila)."""
import json, os, sys, datetime, urllib.request, urllib.parse
BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, 'config.json')))
TOKEN = os.environ.get('IG_PAGE_TOKEN')
ADS_TOKEN = os.environ.get('ADS_TOKEN')
IG = CFG['ig_user_id']
G = 'https://graph.facebook.com/v23.0'

def api(path, tok=None, **p):
    p['access_token'] = tok or TOKEN
    try:
        return json.load(urllib.request.urlopen(f"{G}/{path}?{urllib.parse.urlencode(p)}", timeout=60))
    except urllib.error.HTTPError as e:
        return {'erro': e.read().decode()[:300]}

desde = sys.argv[1]
out = {'lido_em': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).isoformat(timespec='seconds'), 'posts': [], 'ads': [], 'yt': {}}
url = f'{IG}/media'; params = dict(fields='id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count', limit=100)
r = api(url, **params); midias = []
while True:
    if 'erro' in r: out['erro_lista'] = r['erro']; break
    midias += r.get('data', [])
    if not r.get('data') or r['data'][-1]['timestamp'][:10] < desde or not r.get('paging', {}).get('next'): break
    r = json.load(urllib.request.urlopen(r['paging']['next'], timeout=60))
for m in midias:
    if m['timestamp'][:10] < desde: continue
    reel = m.get('media_product_type') == 'REELS'
    d = {k: m.get(k) for k in ('id', 'media_type', 'media_product_type', 'timestamp', 'permalink', 'like_count', 'comments_count')}
    d['caption'] = (m.get('caption') or '')[:70]
    sets = [('base', 'reach,views,likes,comments,saved,shares,total_interactions'), ('perfil', 'follows,profile_visits')]
    if reel:
        sets.append(('reel', 'ig_reels_avg_watch_time,ig_reels_video_view_total_time'))
    for nome, met in sets:
        x = api(f"{m['id']}/insights", metric=met)
        if 'erro' in x: d[f'erro_{nome}'] = x['erro'][:160]
        for it in x.get('data', []):
            d[it['name']] = (it.get('values') or [{}])[0].get('value', it.get('total_value', {}).get('value'))
    for met in ('reach', 'views'):
        x = api(f"{m['id']}/insights", metric=met, breakdown='follow_type')
        if 'erro' in x: d[f'erro_{met}_follow'] = x['erro'][:160]; continue
        for it in x.get('data', []):
            for b in it.get('total_value', {}).get('breakdowns', []):
                for res in b.get('results', []):
                    d[f"{met}_{'_'.join(res.get('dimension_values', []))}"] = res.get('value')
    b = api(m['id'], fields='boost_ads_list')
    d['boost'] = b.get('boost_ads_list', {}).get('data') if 'erro' not in b else ('erro: ' + b['erro'][:120])
    out['posts'].append(d)
for d in out['posts']:  # alcance pago de cada impulsionamento, com o token da página
    if isinstance(d.get('boost'), list):
        for b in d['boost']:
            for tok in (ADS_TOKEN, TOKEN):
                if not tok: continue
                ins = api(f"{b['ad_id']}/insights", tok, fields='reach,impressions,spend,actions', date_preset='maximum')
                b['insights'] = ins.get('data', ins)
                if 'erro' not in ins: break
conta = CFG.get('ads', {}).get('conta')
if ADS_TOKEN and conta:
    r = api(f'{conta}/ads', ADS_TOKEN, fields='id,name,created_time,effective_status,creative{effective_instagram_media_id,source_instagram_media_id,instagram_permalink_url}', limit=200,
            filtering=json.dumps([{'field': 'created_time', 'operator': 'GREATER_THAN', 'value': int(datetime.datetime.fromisoformat(desde).timestamp())}]))
    if 'erro' in r: out['erro_ads'] = r['erro']
    for a in r.get('data', []):
        ins = api(f"{a['id']}/insights", ADS_TOKEN, fields='reach,impressions,spend,video_play_actions', date_preset='maximum')
        out['ads'].append({'ad': a, 'insights': ins.get('data', ins)})
else:
    out['erro_ads'] = 'sem ADS_TOKEN ou conta'
try:
    sys.path.insert(0, os.path.join(BASE, 'youtube')); import envio, requests
    t = envio.token()
    for v in sys.argv[2:]:
        out['yt'][v] = requests.get('https://www.googleapis.com/youtube/v3/videos', params={'part': 'statistics', 'id': v},
                                    headers={'Authorization': f'Bearer {t}'}, timeout=60).json()
except BaseException as e:
    out['yt']['erro'] = str(e)[:300]
print('METRICAS_JSON_INICIO'); print(json.dumps(out, ensure_ascii=False)); print('METRICAS_JSON_FIM')

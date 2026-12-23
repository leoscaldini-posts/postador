"""Música nos reels.

Instagram: música da própria biblioteca do Instagram, pela API oficial de áudio
(audio_configuration no container do reel). O Instagram mostra o nome da música no reel.
Facebook: a API de reels do Facebook não aceita música da biblioteca. Então o postador baixa a
mesma música (só faixas livres de direitos da coleção da Meta, que vêm com download_url),
mistura bem baixinho por baixo da voz (e abaixa mais ainda enquanto ele fala) e sobe o vídeo já com a trilha.

Configuração em config.json, bloco "musica" (desligado por padrão):
  ativo           liga/desliga tudo
  facebook        mistura a música também no vídeo do Facebook
  buscas          termos usados para achar as faixas (instrumentais, nada de hit)
  volume_ig       volume da música no Instagram (1 a 100); voz fica em 100
  nivel_fb        nível da música no Facebook (LUFS; -34 fica ~22 dB abaixo da voz)
  sem_repetir     quantos reels seguidos sem repetir a mesma música
Grava no item: musica (perfil @leoscaldini) e pp_musica (Patrimônio Paralelo).
"""
import json, os, random, subprocess, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
PADRAO = {'ativo': False, 'facebook': True, 'volume_ig': 10, 'nivel_fb': -34, 'sem_repetir': 40,
          'buscas': ['motivacional', 'success', 'instrumental', 'piano', 'lofi', 'epic', 'inspiring', 'business']}


def conf(cfg):
    return dict(PADRAO, **(cfg.get('musica') or {}))


def _get(api, path, campos):
    return api(path, campos, 'GET')


def _usadas():
    try:
        fila = json.load(open(os.path.join(BASE, 'fila.json')))
    except Exception:
        return []
    fila.sort(key=lambda i: i.get('publicado_em') or i.get('quando') or '', reverse=True)
    ids = []
    for i in fila:
        for k in ('musica', 'pp_musica'):
            if isinstance(i.get(k), dict) and i[k].get('audio_id'):
                ids.append(i[k]['audio_id'])
    return ids


def escolhe(api, cfg, ig_user, item, chave, log=print):
    """Escolhe (e grava no item) uma faixa da biblioteca para este reel. Devolve o dict ou None."""
    c = conf(cfg)
    if not c['ativo']:
        return None
    if isinstance(item.get(chave), dict) and item[chave].get('audio_id'):
        return item[chave]  # já escolhida (ex.: nova tentativa)
    usadas = set(_usadas()[:c['sem_repetir']])
    buscas = list(c['buscas'])
    random.Random(f"{item['id']}-{chave}").shuffle(buscas)
    for q in buscas:
        try:
            r = _get(api, 'ig_audio', {'audio_type': 'music', 'user_id': ig_user, 'search_query': q})
        except Exception as e:
            log(f"musica: busca '{q}' falhou ({str(e)[:150]})")
            continue
        boas = [m for m in (r.get('audio') or r.get('data') or [])
                if m.get('download_url') and m.get('is_ads_eligible') is not False
                and m.get('audio_id') not in usadas and 20000 <= (m.get('duration_in_ms') or 0) <= 600000]
        if boas:
            m = random.Random(f"{item['id']}-{chave}-{q}").choice(boas[:10])
            item[chave] = {'audio_id': str(m['audio_id']), 'titulo': m.get('title'), 'artista': m.get('display_artist'), 'busca': q}
            log(f"musica {item['id']} ({chave}): {m.get('title')} - {m.get('display_artist')}")
            return item[chave]
    log(f"musica: nenhuma faixa achada para {item['id']}, segue sem música")
    return None


def config_ig(cfg, escolhida):
    """Parâmetro audio_configuration para o container do reel no Instagram."""
    c = conf(cfg)
    return json.dumps({'audio_id': escolhida['audio_id'], 'audio_volume': int(c['volume_ig']), 'video_volume': 100})


def mistura_fb(api, cfg, ig_user, escolhida, video, log=print):
    """Baixa a faixa escolhida e mistura baixinho por baixo da voz. Devolve o caminho do vídeo novo ou None."""
    c = conf(cfg)
    if not (c['ativo'] and c['facebook'] and escolhida):
        return None
    try:
        info = _get(api, escolhida['audio_id'], {'user_id': ig_user, 'fields': 'download_url,title'})
        url = info.get('download_url')
        if not url:
            log('musica FB: faixa sem arquivo para baixar, segue sem música')
            return None
        trilha = f"/tmp/musica-{escolhida['audio_id']}.m4a"
        urllib.request.urlretrieve(url, trilha)
        saida = f"/tmp/fb-musica-{os.path.basename(video)}"
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-stream_loop', '-1', '-i', trilha,
                        '-filter_complex', f"[0:a]asplit=2[voz][chave];[1:a]loudnorm=I={float(c['nivel_fb'])}:TP=-9:LRA=11,aresample=48000,afade=t=in:d=1[m0];"
                                           "[m0][chave]sidechaincompress=threshold=0.05:ratio=3:attack=30:release=600[m];"
                                           "[voz][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
                        '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '160k', '-ar', '48000',
                        '-shortest', saida], check=True, timeout=300)
        return saida
    except Exception as e:
        log(f"musica FB: não misturou ({str(e)[:200]}), segue sem música")
        return None

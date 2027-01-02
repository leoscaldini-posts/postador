"""Vigia dos posts: a cada olhada do vigia dos comentários (responder.yml), confere se há
post liberado (status 'pendente') cujo horário já chegou e, se houver, chama uma rodada
normal do postador (postar.yml). Não publica nada por conta própria.

Sem post em dobro:
- quem publica é sempre o postar.yml, que roda um por vez (concorrência 'postador') e
  começa lendo a fila mais nova do GitHub, já com o que a rodada anterior marcou como publicado;
- o vigia não chama se já houver rodada do postador na fila, rodando, ou começada há menos de
  10 minutos (tempo de a rodada salvar a fila).

Desligar: "vigia_posta": false no config.json.
Teste sem chamar nada: python3 vigia_posta.py --seco [--agora 2027-01-02T09:56:00-03:00]
"""
import datetime
import json
import subprocess
import sys

TZ = datetime.timezone(datetime.timedelta(hours=-3))
REPO = 'leoscaldini-posts/postador'
ESPERA_MIN = 10


def gh(*args):
    return subprocess.run(['gh', 'api', *args], capture_output=True, text=True, check=True).stdout


def main():
    seco = '--seco' in sys.argv
    agora = datetime.datetime.now(TZ)
    if '--agora' in sys.argv:
        agora = datetime.datetime.fromisoformat(sys.argv[sys.argv.index('--agora') + 1])
    if json.load(open('config.json')).get('vigia_posta', True) is False:
        print('vigia_posta: desligado no config.json')
        return
    fila = json.load(open('fila.json'))
    vencidos = sorted((i for i in fila if i.get('status') == 'pendente'
                       and datetime.datetime.fromisoformat(i['quando']) <= agora + datetime.timedelta(minutes=5)),
                      key=lambda i: i['quando'])
    if not vencidos:
        print(f'vigia_posta {agora:%H:%M}: nenhum post liberado no horário')
        return
    nomes = ', '.join(f"{i['id']} ({i['quando'][11:16]})" for i in vencidos)
    runs = json.loads(gh(f'repos/{REPO}/actions/workflows/postar.yml/runs?per_page=10'))['workflow_runs']
    ativos = [r for r in runs if r['status'] in ('queued', 'in_progress', 'waiting', 'requested', 'pending')]
    if ativos:
        print(f'vigia_posta: vencido {nomes}, mas o postador já está na fila ou rodando (run {ativos[0]["id"]})')
        return
    if runs:
        ultima = datetime.datetime.fromisoformat(runs[0]['created_at'].replace('Z', '+00:00'))
        if datetime.datetime.now(datetime.timezone.utc) - ultima < datetime.timedelta(minutes=ESPERA_MIN):
            print(f'vigia_posta: vencido {nomes}, mas o postador rodou há menos de {ESPERA_MIN} min; espera a próxima olhada')
            return
    if seco:
        print(f'vigia_posta (teste): chamaria o postador para {nomes}')
        return
    gh('-X', 'POST', f'repos/{REPO}/actions/workflows/postar.yml/dispatches', '-f', 'ref=main')
    print(f'vigia_posta: chamei o postador para {nomes}')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # nunca derruba o vigia dos comentários
        print(f'vigia_posta: erro {str(e)[:300]}')

#!/usr/bin/env python3
"""Prepara uma aula para o envio automático ao YouTube (roda do lado de quem edita, não no GitHub).

  python3 youtube/empacota.py VIDEO.mp4 --titulo "Aula 1" [--descricao "..."] [--privacidade unlisted] --nome aula-1
      -> cifra o vídeo com youtube/chave_publica.pem, sobe para o ramo envio/aula-1 e guarda,
         FORA do repositório (pasta ~/.youtube-respostas), a chave temporária que lê o resultado.
      Depois: rodar o workflow "Enviar aula ao YouTube" com envio = envio/aula-1.

  python3 youtube/empacota.py --resultado aula-1
      -> lê o resultado cifrado (link, privacidade no YouTube) e apaga o ramo.
"""
import argparse, json, os, shutil, subprocess, sys, tarfile, tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB = os.path.join(BASE, 'youtube', 'chave_publica.pem')
RESP = os.path.expanduser('~/.youtube-respostas')
PARTE = 90 * 1024 * 1024  # abaixo do limite de 100 MB por arquivo do GitHub


def sh(*a, **k):
    return subprocess.run(a, check=True, capture_output=True, text=True, **k).stdout


def empacota(video, titulo, descricao, privacidade, nome):
    if privacidade not in ('unlisted', 'private'):
        sys.exit('Privacidade só unlisted ou private.')
    if not os.path.exists(PUB):
        sys.exit('Falta youtube/chave_publica.pem (autorize o YouTube primeiro).')
    os.makedirs(RESP, mode=0o700, exist_ok=True)
    trab = tempfile.mkdtemp()
    resp_priv = os.path.join(RESP, f'{nome}.pem')
    sh('openssl', 'genpkey', '-algorithm', 'RSA', '-pkeyopt', 'rsa_keygen_bits:3072', '-out', resp_priv)
    os.chmod(resp_priv, 0o600)
    cont = os.path.join(trab, 'c')
    os.makedirs(cont)
    sh('openssl', 'pkey', '-in', resp_priv, '-pubout', '-out', os.path.join(cont, 'resposta.pem'))
    ext = os.path.splitext(video)[1].lower() or '.mp4'
    shutil.copy(video, os.path.join(cont, 'video' + ext))
    json.dump({'titulo': titulo, 'descricao': descricao, 'privacidade': privacidade},
              open(os.path.join(cont, 'meta.json'), 'w'), ensure_ascii=False)
    tar = os.path.join(trab, 'p.tar')
    with tarfile.open(tar, 'w') as t:
        for f in sorted(os.listdir(cont)):
            t.add(os.path.join(cont, f), arcname=f)
    shutil.rmtree(cont)
    rep = os.path.join(trab, 'ramo')
    os.makedirs(rep)
    kf = os.path.join(trab, 'k')
    open(kf, 'w').write(os.urandom(32).hex())
    sh('openssl', 'pkeyutl', '-encrypt', '-pubin', '-inkey', PUB, '-pkeyopt', 'rsa_padding_mode:oaep',
       '-in', kf, '-out', os.path.join(rep, 'chave.enc'))
    cif = os.path.join(trab, 'p.enc')
    sh('openssl', 'enc', '-aes-256-cbc', '-pbkdf2', '-salt', '-pass', f'file:{kf}', '-in', tar, '-out', cif)
    os.remove(kf)
    os.remove(tar)
    with open(cif, 'rb') as f:
        n = 0
        while True:
            b = f.read(PARTE)
            if not b:
                break
            open(os.path.join(rep, f'pacote.part{n:03d}'), 'wb').write(b)
            n += 1
    os.remove(cif)
    origem = sh('git', 'remote', 'get-url', 'origin', cwd=BASE).strip()
    sh('git', 'init', '-q', '-b', f'envio/{nome}', cwd=rep)
    sh('git', 'add', '-A', cwd=rep)
    sh('git', '-c', 'user.name=postador', '-c', 'user.email=postador@users.noreply.github.com',
       'commit', '-q', '-m', f'aula cifrada: {nome}', cwd=rep)
    sh('git', 'push', '-q', '--force', origem, f'HEAD:refs/heads/envio/{nome}', cwd=rep)
    shutil.rmtree(trab)
    print(f'Pronto: ramo envio/{nome} ({n} parte(s)). Rode o workflow com envio = envio/{nome}.')


def resultado(nome):
    priv = os.path.join(RESP, f'{nome}.pem')
    if not os.path.exists(priv):
        sys.exit('Chave de resposta não encontrada neste computador.')
    trab = tempfile.mkdtemp()
    origem = sh('git', 'remote', 'get-url', 'origin', cwd=BASE).strip()
    sh('git', 'clone', '-q', '--depth', '1', '--branch', f'envio/{nome}', origem, trab)
    if not os.path.exists(os.path.join(trab, 'resultado.enc')):
        sys.exit('Ainda sem resultado (o workflow não terminou ou falhou antes de responder).')
    kf = os.path.join(trab, '_k')
    sh('openssl', 'pkeyutl', '-decrypt', '-inkey', priv, '-pkeyopt', 'rsa_padding_mode:oaep',
       '-in', os.path.join(trab, 'resultado.chave'), '-out', kf)
    res = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-pbkdf2', '-pass', f'file:{kf}',
                          '-in', os.path.join(trab, 'resultado.enc')], check=True, capture_output=True).stdout
    shutil.rmtree(trab)
    print(res.decode())
    os.remove(priv)
    # o ramo agora só tem o resultado cifrado; a própria rotina apaga esses ramos depois de 1 dia
    subprocess.run(['git', 'push', '-q', origem, f':refs/heads/envio/{nome}'], cwd=BASE, capture_output=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('video', nargs='?')
    ap.add_argument('--titulo')
    ap.add_argument('--descricao', default='')
    ap.add_argument('--privacidade', default='unlisted')
    ap.add_argument('--nome')
    ap.add_argument('--resultado')
    a = ap.parse_args()
    if a.resultado:
        resultado(a.resultado)
    elif a.video and a.titulo and a.nome:
        empacota(a.video, a.titulo, a.descricao, a.privacidade, a.nome)
    else:
        sys.exit(__doc__)

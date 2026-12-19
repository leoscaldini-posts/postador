#!/usr/bin/python3
"""Manda o relatório (markdown) por e-mail pelo Gmail.

  GMAIL_APP_PASSWORD=... python3 envia_email.py insights/2026-12-04.md
Remetente e destinatário: config.json -> relatorio_email.
"""
import json, os, re, sys, smtplib, html
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(BASE, 'config.json')))
OURO, PRETO = '#D4A017', '#111111'


def inline(t):
    t = html.escape(t)
    t = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<a href="\2" style="color:%s">\1</a>' % OURO, t)
    t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
    t = re.sub(r'(?<![\w*])_(.+?)_(?!\w)', r'<i>\1</i>', t)
    return t.replace('▲', '<span style="color:#1a9e4b">▲</span>').replace('▼', '<span style="color:#d0342c">▼</span>')


def para_html(md):
    out, tabela = [], []

    def fecha_tabela():
        if not tabela:
            return
        linhas = [l for l in tabela if not re.match(r'^\|[-| ]+\|$', l)]
        h = ['<table style="border-collapse:collapse;width:100%;font-size:13px;margin:6px 0 14px">']
        for n, l in enumerate(linhas):
            cels = [c.strip() for c in l.strip('|').split('|')]
            tag = 'th' if n == 0 else 'td'
            est = (f'background:{PRETO};color:{OURO};text-align:left;padding:6px' if n == 0
                   else 'padding:6px;border-bottom:1px solid #eee' + (';background:#faf7ef' if n % 2 == 0 else ''))
            h.append('<tr>' + ''.join(f'<{tag} style="{est}">{inline(c)}</{tag}>' for c in cels) + '</tr>')
        h.append('</table>')
        out.append(''.join(h))
        tabela.clear()

    lista = False
    for l in md.splitlines():
        if l.startswith('|'):
            tabela.append(l)
            continue
        fecha_tabela()
        if l.startswith('- '):
            if not lista:
                out.append('<ul style="padding-left:18px;margin:6px 0 14px">')
                lista = True
            out.append(f'<li style="margin:4px 0">{inline(l[2:])}</li>')
            continue
        if lista:
            out.append('</ul>')
            lista = False
        if l.startswith('# '):
            out.append(f'<h1 style="background:{PRETO};color:{OURO};padding:14px 16px;font-size:20px;margin:0 0 12px">{inline(l[2:])}</h1>')
        elif l.startswith('## '):
            out.append(f'<h2 style="color:{PRETO};border-left:4px solid {OURO};padding-left:8px;font-size:16px;margin:18px 0 6px">{inline(l[3:])}</h2>')
        elif l.strip():
            out.append(f'<p style="margin:6px 0">{inline(l)}</p>')
    fecha_tabela()
    if lista:
        out.append('</ul>')
    return ('<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;color:#222;max-width:760px">'
            + '\n'.join(out) + '</div>')


def main():
    arq = sys.argv[1]
    md = open(arq).read()
    titulo = md.splitlines()[0].lstrip('# ').strip()
    envia('📊 ' + titulo, md, para_html(md))


def envia(assunto, texto, html_txt=None):
    para = CFG['relatorio_email']
    msg = MIMEMultipart('alternative')
    msg['Subject'] = assunto
    msg['From'] = f'Postador Instagram <{para}>'
    msg['To'] = para
    msg.attach(MIMEText(texto, 'plain', 'utf-8'))
    if html_txt:
        msg.attach(MIMEText(html_txt, 'html', 'utf-8'))
    senha = re.sub(r'\s', '', os.environ.get('GMAIL_APP_PASSWORD', ''))
    print(f'senha: {len(senha)} caracteres, só letras a-z: {senha.isascii() and senha.isalpha() and senha.islower()}')
    erro = None
    for modo in ('ssl', 'starttls'):
        try:
            if modo == 'ssl':
                s = smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=60)
            else:
                s = smtplib.SMTP('smtp.gmail.com', 587, timeout=60)
                s.ehlo(); s.starttls(); s.ehlo()
            s.login(para, senha)
            s.send_message(msg)
            s.quit()
            print('enviado para', para, 'via', modo)
            return
        except Exception as e:
            erro = e
            print(modo, 'falhou:', repr(e)[:300])
    raise SystemExit(f'e-mail não enviado: {erro!r}'[:400])


if __name__ == '__main__':
    if '--html' in sys.argv:  # prévia local
        print(para_html(open(sys.argv[1]).read()))
    else:
        main()

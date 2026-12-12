#!/usr/bin/python3
"""Um post estático de oferta de imóvel por dia às 12h30 (créditos de R$ 500 mil a R$ 1 milhão).

  monta_ofertas.py [--seco] [--ate AAAA-MM-DD]
"""
import json, os, sys, datetime, itertools
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gera_ofertas import valores, brl

BASE = os.path.dirname(os.path.abspath(__file__))
FILA = os.path.join(BASE, 'fila.json')
SECO = '--seco' in sys.argv
HORA = '12:30'  # mesmo horário do disparo exato "testes :30" do cron-job.org

fila = json.load(open(FILA))
fim = (datetime.date.fromisoformat(sys.argv[sys.argv.index('--ate') + 1]) if '--ate' in sys.argv
       else max(datetime.date.fromisoformat(i['quando'][:10]) for i in fila if i['tipo'] != 'reel_teste'))
ja = {i['id'] for i in fila}
dia = datetime.date.today() + datetime.timedelta(days=1)


def mil(c):
    return '1 milhão' if c == 1_000_000 else f"{c // 1000} mil"


DETALHE = [
    dict(kicker='Você que paga R$ 3 mil de aluguel...', titulo=['pra *morar*', 'ou pra *alugar*?'],
         sub='Com o crédito certo, você escolhe: sair do aluguel ou deixar o *inquilino pagar a maior parte* pra você.'),
    dict(kicker='Você que mora de aluguel...', titulo=['Seu imóvel', '*sem entrada*'],
         sub='Parcela reduzida até contemplar e *crédito pra comprar à vista*.'),
    dict(kicker='Você que quer imóvel de R$ 1 milhão...', titulo=['Imóvel de', '*alto padrão*'],
         sub='Crédito pra comprar, *arrematar em leilão*, reformar ou construir.'),
    dict(kicker='Você que quer renda de aluguel...', titulo=['O *inquilino*', 'paga por você'],
         sub='Compre pra alugar e use o aluguel pra *pagar a parcela*.'),
    dict(kicker='Você que ia financiar R$ 600 mil...', titulo=['Troque o', '*financiamento*'],
         sub='Custo efetivo de *1,76% ao ano* e nada de entrada.'),
    dict(kicker='Você que tem R$ 2 mil por mês...', titulo=['Seu próximo', '*imóvel*'],
         sub='Entre com parcela reduzida e *aumente o valor depois*.'),
]
TABELA = [
    dict(kicker='Você que quer imóvel de R$ 750 mil...', titulo=['Qual crédito', 'faz *sentido*', 'pra você?'],
         sub='Imóvel pra morar ou pra alugar. *Sem entrada e sem taxa de adesão.*'),
    dict(kicker='Você que paga aluguel há anos...', titulo=['Pare de pagar', 'o imóvel', '*dos outros*'],
         sub='Com o crédito certo, a parcela vira *patrimônio seu*. Sem entrada e sem adesão.'),
    dict(kicker='Você que ia financiar seu imóvel...', titulo=['Quanto custa', 'seu *imóvel*', 'por mês?'],
         sub='Parcela reduzida até contemplar. *Sem entrada, sem adesão.*'),
    dict(kicker='Você que não tem entrada...', titulo=['Escolha o', '*tamanho*', 'do seu sonho'],
         sub='De R$ 500 mil a R$ 1 milhão pra *morar, alugar ou construir*.'),
]
NUMERO = [
    dict(kicker='Você que quer imóvel de alto padrão...', titulo=['Um imóvel de']),
    dict(kicker='Você que paga R$ 4 mil de aluguel...', titulo=['Sua casa de']),
    dict(kicker='Você que quer viver de aluguel...', titulo=['Crédito de']),
    dict(kicker='Você que quer seu imóvel em 2027...', titulo=['Apartamento de']),
]
COMBOS = [[500000, 750000, 1000000], [600000, 800000, 1000000], [550000, 700000, 900000],
          [650000, 850000, 1000000], [500000, 650000, 800000], [700000, 850000, 1000000]]
CREDITOS = list(range(500000, 1000001, 50000))


def legenda_detalhe(c, k):
    v = valores(c)
    ganchos = [
        f"Você que paga aluguel e sonha com um imóvel de R$ {mil(c)}: olha a conta. 🏡",
        f"Você que acha que precisa de entrada pra um imóvel de R$ {mil(c)}... não precisa. 👇",
        f"Você que tem R$ {brl(v['reduzida'])} por mês: esse é o caminho pra um imóvel de R$ {mil(c)}. 🔑",
        f"Você que quer renda de aluguel: o inquilino pode pagar boa parte de um imóvel de R$ {mil(c)}. 📊",
        f"Você que ia financiar R$ {mil(c)} no banco: veja o consórcio na prática. 💡",
        f"Você que paga aluguel pros outros há anos: seu crédito de R$ {mil(c)}. 🏡",
    ]
    return (ganchos[k % len(ganchos)] + "\n\n"
            f"🔸 Crédito de R$ {brl(c)}\n"
            f"Parcela cheia de R$ {brl(v['cheia'])} por apenas R$ {brl(v['reduzida'])}/mês até contemplar\n"
            f"✅ Com lance embutido de 20%, libera R$ {brl(v['liberado'], False)} sem tirar dinheiro do bolso\n"
            f"✅ Depois de contemplar, a parcela fica R$ {brl(v['apos'])}\n\n"
            "Use o crédito pra comprar imóvel, arrematar em leilão, reformar ou construir.")


def legenda_tabela(cs, k):
    ganchos = [
        "Você que quer um imóvel acima de R$ 500 mil: separei 3 opções 👇",
        "Você que paga aluguel há anos: compara quanto fica a parcela 👇",
        "Você que ia financiar: antes, compara quanto fica por mês 👇",
        "Você que não tem entrada: escolha o tamanho do seu próximo imóvel 👇",
    ]
    linhas = '\n'.join(f"🔸 R$ {mil(c)}: de R$ {brl(valores(c)['cheia'])} por R$ {brl(valores(c)['reduzida'])}/mês até contemplar"
                       for c in cs)
    return (ganchos[k % len(ganchos)] + "\n\n" + linhas + "\n\n"
            "Com lance embutido de 20%, você libera o crédito sem tirar dinheiro do bolso.\n"
            "Pra morar, alugar, arrematar em leilão, reformar ou construir.")


def legenda_numero(c, k):
    v = valores(c)
    ganchos = [
        f"Você que quer um imóvel de R$ {mil(c)}: começa com uma decisão, não com uma entrada. 🏡",
        f"Você que não tem R$ {mil(c)} guardados: dá pra ter um imóvel de R$ {mil(c)} mesmo assim. 💡",
        f"Você que tem R$ {brl(v['reduzida'])} por mês: faz sentido pro seu bolso? 👇",
        f"Você que quer seu imóvel de R$ {mil(c)} em 2027: olha o caminho. 🔑",
    ]
    return (ganchos[k % len(ganchos)] + "\n\n"
            f"🔸 Crédito de R$ {brl(c)} por R$ {brl(v['reduzida'])}/mês até contemplar\n"
            f"✅ Lance embutido de 20% libera R$ {brl(v['liberado'], False)}\n"
            f"✅ Depois de contemplar, parcela de R$ {brl(v['apos'])}")


FIM = ("\n\n📌 Sem entrada e sem taxa de adesão\n📌 Custo efetivo de 1,76% ao ano\n📌 Prazo de 220 meses\n\n"
       "Comece agora e aumente o valor depois.\n"
       "👉 Me chama no WhatsApp: (12) 99707-8150 ou comenta \"IMÓVEL\" que eu te mando a simulação.\n\n"
       "#consorcio #consorcioimobiliario #ademicon #imovel #investimentoimobiliario #rendapassiva "
       "#alavancagempatrimonial #saojosedoscampos")

if not SECO:
    import gera_ofertas
modelos = itertools.cycle(['detalhe', 'tabela', 'detalhe', 'numero'])
cd, ct, cn = itertools.cycle(CREDITOS), itertools.cycle(COMBOS), itertools.cycle(CREDITOS[::-1])
k = novos = 0
km = {'detalhe': 0, 'tabela': 0, 'numero': 0}
while dia <= fim:
    pid = f"{dia.isoformat()}-13"
    if pid in ja:
        dia += datetime.timedelta(days=1); continue
    m = next(modelos); j = km[m]; km[m] += 1
    if m == 'detalhe':
        c = next(cd); d = dict(DETALHE[j % len(DETALHE)], modelo=m, creditos=[c]); leg = legenda_detalhe(c, j)
    elif m == 'tabela':
        cs = next(ct); d = dict(TABELA[j % len(TABELA)], modelo=m, creditos=cs); leg = legenda_tabela(cs, j)
    else:
        c = next(cn); d = dict(NUMERO[j % len(NUMERO)], modelo=m, creditos=[c]); leg = legenda_numero(c, j)
    oj = os.path.join(BASE, 'ofertas', pid + '.json')
    if SECO:
        slides = [f'slides/{pid}/01.jpg']
    else:
        json.dump(d, open(oj, 'w'), ensure_ascii=False, indent=1)
        slides = [os.path.relpath(s, BASE) for s in gera_ofertas.gera(oj)]
    fila.append(dict(id=pid, quando=f"{dia.isoformat()}T{HORA}:00-03:00", tipo='imagem', titulo=f"Oferta {m} {d['creditos']}",
                     arquivos=slides, legenda=leg + FIM, status='pendente', origem='oferta'))
    novos += 1; k += 1; dia += datetime.timedelta(days=1)

fila.sort(key=lambda i: i['quando'])
if not SECO:
    json.dump(fila, open(FILA, 'w'), ensure_ascii=False, indent=1)
print(f"{novos} ofertas {'seriam ' if SECO else ''}enfileiradas às {HORA} até {fim}")

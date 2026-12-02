"""Assistente virtual do AIB. Gera mensagens em português sobre uma cidade/região
escolhida pela pessoa. Não usa IA generativa nem serviço externo: o texto é montado
por regras a partir de (1) um cadastro de regiões e (2) os dados reais de solicitações
do próprio AIB nas proximidades da região.

Para incluir outra cidade, basta acrescentar uma entrada em REGIOES.
"""

from math import cos, radians

from django.db.models import Count, Q
from django.utils import timezone

from .models import Solicitacao, Voto


MESES = [
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
]


def _r(nome, fundacao, lat, lng, raio_km, historia=None):
    return {
        "nome": nome,
        "fundacao": fundacao,   # (dia, mês, ano) do núcleo principal
        "lat": lat,             # centro aproximado
        "lng": lng,
        "raio_km": raio_km,     # raio aproximado da área considerada
        "historia": historia,
    }


# Datas de fundação: tabela "Administrative regions of the Federal District (Brazil)" (Wikipedia),
# que as define como a data de estabelecimento do núcleo principal da região.
# Coordenadas e raios são aproximações para fins de demonstração.
REGIOES = {
    "plano-piloto": _r(
        "Plano Piloto (Brasília)", (21, 4, 1960), -15.7939, -47.8828, 7.0,
        "Brasília foi inaugurada em 21 de abril de 1960 e o Plano Piloto é o seu núcleo central, "
        "sede dos poderes federais.",
    ),
    "taguatinga": _r("Taguatinga", (5, 6, 1958), -15.8330, -48.0570, 5.0),
    "ceilandia": _r("Ceilândia", (27, 3, 1971), -15.8197, -48.1065, 7.0),
    "samambaia": _r("Samambaia", (25, 10, 1989), -15.8760, -48.0840, 6.0),
    "aguas-claras": _r("Águas Claras", (16, 12, 1992), -15.8390, -48.0270, 3.0),
    "guara": _r("Guará", (5, 5, 1969), -15.8340, -47.9780, 4.0),
    "gama": _r("Gama", (12, 10, 1960), -16.0200, -48.0650, 6.0),
    "sobradinho": _r("Sobradinho", (13, 5, 1960), -15.6540, -47.7900, 5.0),
    "planaltina": _r(
        "Planaltina", (19, 8, 1859), -15.6200, -47.6500, 6.0,
        "Planaltina teve seu núcleo principal fundado em 19 de agosto de 1859, "
        "mais de cem anos antes da inauguração de Brasília.",
    ),
    "brazlandia": _r("Brazlândia", (5, 6, 1933), -15.6710, -48.2000, 5.0),
    "paranoa": _r("Paranoá", (25, 10, 1957), -15.7740, -47.7790, 4.0),
    "nucleo-bandeirante": _r("Núcleo Bandeirante", (19, 12, 1956), -15.8700, -47.9690, 3.0),
    "santa-maria": _r("Santa Maria", (10, 2, 1991), -16.0160, -47.9860, 5.0),
    "recanto-das-emas": _r("Recanto das Emas", (28, 7, 1993), -15.9060, -48.0650, 5.0),
    "lago-sul": _r("Lago Sul", (30, 8, 1960), -15.8450, -47.8700, 5.0),
}


TEMAS = {
    "resumo": "Resumo da região",
    "problemas": "Problemas mais comuns",
    "melhorias": "Melhorias concluídas",
    "como_reportar": "Como reportar aqui",
    "graficos": "Gráficos da região",
}


def _pl(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def _data_extenso(fundacao):
    dia, mes, ano = fundacao
    return f"{dia} de {MESES[mes - 1]} de {ano}"


def solicitacoes_da_regiao(regiao):
    """Solicitações dentro de um quadrado aproximado em torno do centro da região."""
    dlat = regiao["raio_km"] / 111.0
    dlng = regiao["raio_km"] / (111.0 * cos(radians(regiao["lat"])))
    return Solicitacao.objects.filter(
        latitude__range=(regiao["lat"] - dlat, regiao["lat"] + dlat),
        longitude__range=(regiao["lng"] - dlng, regiao["lng"] + dlng),
    )


def _resumo(regiao, qs, nome):
    saudacao = f"Olá, {nome}!" if nome else "Olá!"
    paragrafos = [f"{saudacao} Aqui vai um resumo sobre {regiao['nome']}."]

    if regiao["historia"]:
        paragrafos.append(regiao["historia"])
    else:
        paragrafos.append(
            f"{regiao['nome']} é uma Região Administrativa do Distrito Federal. "
            f"Seu núcleo principal foi fundado em {_data_extenso(regiao['fundacao'])}."
        )

    total = qs.count()
    if total:
        resolvidas = qs.filter(status=Solicitacao.Status.RESOLVIDO).count()
        pct = round(100 * resolvidas / total)
        paragrafos.append(
            f"No AIB, há {_pl(total, 'solicitação registrada', 'solicitações registradas')} "
            f"nesta região, das quais {_pl(resolvidas, 'resolvida', 'resolvidas')} ({pct}%)."
        )
    else:
        paragrafos.append(
            "Ainda não há solicitações registradas no AIB nesta região. "
            "Você pode ser a primeira pessoa a fiscalizar o bairro."
        )

    paragrafos.append("Escolha um tema abaixo para saber mais.")
    return paragrafos


def _problemas(regiao, qs, nome):
    total = qs.count()
    if not total:
        return [
            f"Ainda não há solicitações registradas em {regiao['nome']}, então não há problemas "
            "para listar. Se você vir um buraco, uma lâmpada apagada, um bueiro entupido ou uma "
            "placa danificada, registre pelo botão “Reportar Problema”."
        ]

    rotulos = dict(Solicitacao.Categoria.choices)
    por_cat = dict(qs.order_by().values_list("categoria").annotate(n=Count("id")))
    ranking = sorted(por_cat.items(), key=lambda kv: (-kv[1], rotulos.get(kv[0], kv[0])))

    linhas = ", ".join(f"{rotulos.get(c, c)} ({n})" for c, n in ranking)
    paragrafos = [
        f"Em {regiao['nome']}, o tipo de problema mais registrado é "
        f"{rotulos.get(ranking[0][0], ranking[0][0]).lower()} ({ranking[0][1]} de {total}).",
        f"Distribuição por categoria: {linhas}.",
    ]

    abertas = qs.exclude(status=Solicitacao.Status.RESOLVIDO)
    n_abertas = abertas.count()
    if n_abertas:
        rot_status = dict(Solicitacao.Status.choices)
        por_status = dict(abertas.order_by().values_list("status").annotate(n=Count("id")))
        detalhe = ", ".join(
            f"{rot_status[s]} ({por_status[s]})" for s in rot_status if por_status.get(s)
        )
        paragrafos.append(f"Ainda em aberto: {n_abertas} — {detalhe}.")
    else:
        paragrafos.append("Todas as solicitações registradas nesta região já foram resolvidas.")

    return paragrafos


def _melhorias(regiao, qs, nome):
    resolvidas = qs.filter(status=Solicitacao.Status.RESOLVIDO)
    n = resolvidas.count()
    if not n:
        return [
            f"Ainda não há melhorias concluídas registradas em {regiao['nome']}. "
            "Quando uma solicitação for marcada como resolvida, ela aparece aqui e no mapa, "
            "e a vizinhança pode confirmar se foi realmente resolvida."
        ]

    paragrafos = [f"Em {regiao['nome']}, {_pl(n, 'melhoria foi concluída', 'melhorias foram concluídas')}."]

    rotulos = dict(Solicitacao.Categoria.choices)
    recentes = resolvidas.order_by("-data_criacao")[:3]
    paragrafos.append(
        "Mais recentes: "
        + "; ".join(
            f"{s.protocolo} ({rotulos.get(s.categoria, s.categoria)}, "
            f"registrada em {timezone.localtime(s.data_criacao):%d/%m/%Y})"
            for s in recentes
        )
        + "."
    )

    votos = Voto.objects.filter(solicitacao__in=resolvidas).aggregate(
        sim=Count("id", filter=Q(confirma=True)),
        nao=Count("id", filter=Q(confirma=False)),
    )
    if votos["sim"] or votos["nao"]:
        paragrafos.append(
            f"A vizinhança já votou: {_pl(votos['sim'], 'confirmação', 'confirmações')} de que "
            f"foi resolvido e {_pl(votos['nao'], 'contestação', 'contestações')}. "
            "Você também pode votar no mapa."
        )
    else:
        paragrafos.append("Ninguém votou ainda. No mapa, toque em um ponto verde e diga se foi realmente resolvido.")

    return paragrafos


def _como_reportar(regiao, qs, nome):
    return [
        f"Para reportar um problema em {regiao['nome']}:",
        "1) Toque em “Reportar Problema / Fiscalizar Bairro” na tela inicial.",
        "2) Autorize a câmera e a localização. A foto precisa ser tirada na hora; não é possível enviar da galeria.",
        "3) Enquadre o problema e evite rostos e placas de veículos.",
        "4) Escolha a categoria (Asfalto, Iluminação, Saneamento ou Sinalização), acrescente um comentário se quiser e envie.",
        "O local é definido pelo GPS do aparelho, então faça o registro estando perto do problema.",
        "Atenção: em caso de risco imediato à vida, ligue 190 (Polícia Militar), 192 (SAMU) ou 193 (Bombeiros). "
        "O AIB não substitui os serviços de emergência.",
    ]


def _graficos(regiao, qs, nome):
    total = qs.count()
    if not total:
        return [
            f"Ainda não há solicitações suficientes em {regiao['nome']} para gerar gráficos. "
            "Assim que os primeiros registros forem feitos, eles aparecerão aqui em formato visual."
        ]

    return [
        f"Confira abaixo a distribuição visual das {_pl(total, 'solicitação', 'solicitações')} "
        f"registradas em {regiao['nome']}."
    ]


def _dados_grafico(qs):
    """Prepara rótulos e valores para serem consumidos pelo Chart.js no front-end."""
    if not qs.exists():
        return None

    rot_cat = dict(Solicitacao.Categoria.choices)
    por_cat = dict(qs.order_by().values_list("categoria").annotate(n=Count("id")))
    categorias_labels = [rot_cat.get(c, c) for c in por_cat.keys()]
    categorias_valores = list(por_cat.values())

    rot_status = dict(Solicitacao.Status.choices)
    por_status = dict(qs.order_by().values_list("status").annotate(n=Count("id")))
    status_labels = [rot_status.get(s, s) for s in por_status.keys()]
    status_valores = list(por_status.values())

    return {
        "categorias": {"labels": categorias_labels, "valores": categorias_valores},
        "status": {"labels": status_labels, "valores": status_valores},
    }


_GERADORES = {
    "resumo": _resumo,
    "problemas": _problemas,
    "melhorias": _melhorias,
    "como_reportar": _como_reportar,
    "graficos": _graficos,
}
_GERADORES = {
    "resumo": _resumo,
    "problemas": _problemas,
    "melhorias": _melhorias,
    "como_reportar": _como_reportar,
    "graficos": _graficos,
}


def gerar_mensagem(slug, tema, nome=""):
    """Retorna {'regiao', 'titulo', 'paragrafos', 'grafico'} para a região (slug) e o tema escolhidos."""
    regiao = REGIOES[slug]
    qs = solicitacoes_da_regiao(regiao)
    return {
        "regiao": regiao["nome"],
        "titulo": TEMAS[tema],
        "paragrafos": _GERADORES[tema](regiao, qs, nome),
        "grafico": _dados_grafico(qs) if tema == "graficos" else None,
    }



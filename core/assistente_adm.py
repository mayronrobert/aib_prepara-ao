from django.db.models import Count, Q
from django.utils import timezone

from .models import Solicitacao


def _dados_grafico_categorias(qs):
    total = qs.count()
    contagem = dict(qs.values_list("categoria").annotate(n=Count("id")))
    cores = {
        Solicitacao.Categoria.ASFALTO: "bg-slate-700",
        Solicitacao.Categoria.ILUMINACAO: "bg-amber-500",
        Solicitacao.Categoria.SANEAMENTO: "bg-blue-600",
        Solicitacao.Categoria.SINALIZACAO: "bg-emerald-600",
    }
    itens = []
    for val, label in Solicitacao.Categoria.choices:
        qtd = contagem.get(val, 0)
        pct = round((qtd / total) * 100) if total else 0
        itens.append({"label": label, "qtd": qtd, "pct": pct, "cor": cores.get(val, "bg-aib")})
    return {"titulo": "Distribuição por Categoria", "total": total, "itens": itens}


def _dados_grafico_status(qs):
    total = qs.count()
    contagem = dict(qs.values_list("status").annotate(n=Count("id")))
    cores = {
        Solicitacao.Status.RECEBIDO: "bg-slate-500",
        Solicitacao.Status.EM_ANALISE: "bg-amber-500",
        Solicitacao.Status.EQUIPE_A_CAMINHO: "bg-blue-600",
        Solicitacao.Status.RESOLVIDO: "bg-emerald-600",
    }
    itens = []
    for val, label in Solicitacao.Status.choices:
        qtd = contagem.get(val, 0)
        pct = round((qtd / total) * 100) if total else 0
        itens.append({"label": label, "qtd": qtd, "pct": pct, "cor": cores.get(val, "bg-aib")})
    return {"titulo": "Ocorrências por Status", "total": total, "itens": itens}


def _resumo_executivo(qs, total, resolvidas, pendentes):
    taxa = round((resolvidas / total) * 100) if total else 0
    por_cat = qs.values("categoria").annotate(qtd=Count("id")).order_by("-qtd")
    nomes_cat = dict(Solicitacao.Categoria.choices)
    top_cat = (
        f"{nomes_cat.get(por_cat[0]['categoria'])} ({por_cat[0]['qtd']} registros)"
        if por_cat
        else "nenhuma categoria ainda"
    )
    return (
        f"📊 **Resumo Executivo da Operação**\n\n"
        f"• **Total de ocorrências:** {total}\n"
        f"• **Resolvidas:** {resolvidas} ({taxa}% de conclusão)\n"
        f"• **Em aberto / andamento:** {pendentes}\n"
        f"• **Maior demanda atual:** {top_cat}\n\n"
        f"💡 **Recomendação:** Priorize as ocorrências paradas em 'Recebido' para manter o tempo de resposta baixo."
    )
def _prioridades_urgentes(qs):
    abertas = qs.exclude(status=Solicitacao.Status.RESOLVIDO).order_by("data_criacao")[:5]
    if not abertas:
        return "✅ **Nenhuma pendência urgente!** Todas as solicitações registradas já foram resolvidas."

    agora = timezone.now()
    linhas = ["🚨 **Ocorrências Prioritárias (mais antigas em aberto):**\n"]
    for s in abertas:
        dias = (agora - s.data_criacao).days
        tempo = f"há {dias} dia(s)" if dias > 0 else "hoje"
        desc = (s.descricao[:65] + "…") if len(s.descricao) > 65 else (s.descricao or "Sem descrição")
        linhas.append(
            f"• **{s.protocolo}** [{s.get_categoria_display()}] — *{s.get_status_display()}* ({tempo})\n"
            f"  └ {desc}"
        )
    return "\n".join(linhas)


def _contestados_comunidade(qs):
    contestadas = (
        qs.filter(status=Solicitacao.Status.RESOLVIDO)
        .annotate(
            votos_nao=Count("votos", filter=Q(votos__confirma=False)),
            votos_sim=Count("votos", filter=Q(votos__confirma=True)),
        )
        .filter(votos_nao__gt=0)
        .order_by("-votos_nao")[:5]
    )
    if not contestadas:
        return "👍 **Nenhuma contestação encontrada!** Nenhum serviço marcado como 'Resolvido' recebeu votos negativos."

    linhas = ["⚠️ **Serviços Resolvidos Contestados pela Comunidade:**\n"]
    for s in contestadas:
        linhas.append(
            f"• **{s.protocolo}** ({s.get_categoria_display()}) — "
            f"{s.votos_nao} contestação(ões) vs {s.votos_sim} confirmação(ões).\n"
            f"  └ Sugestão: Reabrir para vistoria ou atualizar a foto do conserto."
        )
    return "\n".join(linhas)


def _gerar_ordem_servico(qs):
    pendentes = qs.exclude(status=Solicitacao.Status.RESOLVIDO).order_by("data_criacao")[:5]
    data_hoje = timezone.localtime(timezone.now()).strftime("%d/%m/%Y às %H:%M")

    if not pendentes:
        return f"📋 **ORDEM DE SERVIÇO — {data_hoje}**\n\nNão há ocorrências pendentes para despacho no momento."

    linhas = [
        "📋 **ORDEM DE SERVIÇO — EQUIPE DE CAMPO**",
        f"Data de emissão: {data_hoje}\n",
        "Solicito atendimento prioritário aos seguintes protocolos:\n",
    ]
    for i, s in enumerate(pendentes, start=1):
        local_info = s.descricao or "Local conforme registro fotográfico no sistema"
        linhas.append(
            f"{i}. **{s.protocolo}** | Categoria: {s.get_categoria_display()} | Status: {s.get_status_display()}\n"
            f"   Detalhes/Local: {local_info}"
        )
    linhas.append("\nFavor registrar foto após a conclusão para atualização no sistema AIB.")
    return "\n".join(linhas)


def responder_gestor(pergunta: str) -> dict:
    """Retorna {'resposta': str, 'graficos': list} com base nos dados reais do banco."""
    texto = (pergunta or "").strip().lower()
    qs = Solicitacao.objects.all()
    total = qs.count()
    resolvidas = qs.filter(status=Solicitacao.Status.RESOLVIDO).count()
    pendentes = total - resolvidas

    if any(p in texto for p in ("grafico", "gráfico", "chart", "visual", "estatistica", "estatística")):
        graficos = []
        if "status" in texto:
            graficos.append(_dados_grafico_status(qs))
        elif "categoria" in texto:
            graficos.append(_dados_grafico_categorias(qs))
        else:
            graficos.append(_dados_grafico_categorias(qs))
            graficos.append(_dados_grafico_status(qs))
        return {
            "resposta": f"📈 **Gráficos gerados em tempo real** com base nos **{total}** registros do sistema:",
            "graficos": graficos,
        }

    if any(p in texto for p in ("ordem", "os", "despacho", "equipe", "oficio", "ofício")):
        return {"resposta": _gerar_ordem_servico(qs), "graficos": []}

    if any(p in texto for p in ("contesta", "voto", "reclama", "vizinhan", "negativo")):
        return {"resposta": _contestados_comunidade(qs), "graficos": []}

    if any(p in texto for p in ("urgente", "prioridade", "atrasad", "antig", "pendente")):
        return {"resposta": _prioridades_urgentes(qs), "graficos": []}

    return {"resposta": _resumo_executivo(qs, total, resolvidas, pendentes), "graficos": []}

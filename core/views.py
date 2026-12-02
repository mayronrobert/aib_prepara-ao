import base64
import binascii
import io
import secrets
import time
import uuid
from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_POST
from PIL import Image, UnidentifiedImageError
from django.contrib.admin.views.decorators import staff_member_required

from .forms import CadastroForm, CodigoForm, LoginForm
from . import assistente_virtual, localidades
from .models import PerfilCidadao, Solicitacao, Voto

User = get_user_model()

SESSION_2FA_USER = "aib_2fa_user_id"
SESSION_2FA_CODE = "aib_2fa_code"
SESSION_2FA_EXPIRA = "aib_2fa_expira"
SESSION_2FA_TENTATIVAS = "aib_2fa_tentativas"
SESSION_2FA_NEXT = "aib_2fa_next"

# CPF fictício (válido pelo dígito verificador) usado na simulação do Gov.br.
GOVBR_DEMO_CPF = "11144477735"


# --------------------------------------------------------------------------- #
# Autenticação (Tela 1)
# --------------------------------------------------------------------------- #
def _proximo_destino(request):
    destino = request.POST.get("next") or request.GET.get("next") or ""
    if destino and url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return destino
    return ""


def _iniciar_2fa(request, user, destino=""):
    """Gera um código de 6 dígitos, guarda na sessão e 'envia' por e-mail (console em dev)."""
    codigo = f"{secrets.randbelow(10**6):06d}"
    request.session[SESSION_2FA_USER] = user.pk
    request.session[SESSION_2FA_CODE] = codigo
    request.session[SESSION_2FA_EXPIRA] = time.time() + settings.AIB_2FA_VALIDADE_SEGUNDOS
    request.session[SESSION_2FA_TENTATIVAS] = 0
    request.session[SESSION_2FA_NEXT] = destino
    send_mail(
        "Seu código de verificação AIB",
        f"Seu código de verificação é {codigo}. Ele vale por "
        f"{settings.AIB_2FA_VALIDADE_SEGUNDOS // 60} minutos.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
        fail_silently=True,
    )


def _limpar_2fa(request):
    for chave in (
        SESSION_2FA_USER,
        SESSION_2FA_CODE,
        SESSION_2FA_EXPIRA,
        SESSION_2FA_TENTATIVAS,
        SESSION_2FA_NEXT,
    ):
        request.session.pop(chave, None)


def auth_view(request):
    """Página única com 'Entrar com Gov.br', 'Criar conta AIB' e 'Já tenho conta'."""
    if request.user.is_authenticated:
        return redirect("core:dashboard")

    aba = "cadastro"
    cadastro_form = CadastroForm()
    login_form = LoginForm()
    next_url = _proximo_destino(request)

    if request.method == "POST":
        acao = request.POST.get("acao")

        if acao == "cadastro":
            cadastro_form = CadastroForm(request.POST)
            if cadastro_form.is_valid():
                dados = cadastro_form.cleaned_data
                with transaction.atomic():
                    user = User.objects.create_user(
                        username=dados["cpf"], email=dados["email"], password=dados["senha"]
                    )
                    PerfilCidadao.objects.create(user=user, cpf=dados["cpf"])
                _iniciar_2fa(request, user, next_url)
                return redirect("core:verificar")
            aba = "cadastro"

        elif acao == "login":
            aba = "login"
            login_form = LoginForm(request.POST)
            if login_form.is_valid():
                user = authenticate(
                    request,
                    username=login_form.cleaned_data["cpf"],
                    password=login_form.cleaned_data["senha"],
                )
                if user is None:
                    login_form.add_error(None, "CPF ou senha incorretos.")
                else:
                    perfil = getattr(user, "perfil", None)
                    if perfil is not None and not perfil.email_verificado:
                        _iniciar_2fa(request, user, next_url)
                        return redirect("core:verificar")
                    login(request, user)
                    return redirect(next_url or "core:dashboard")

    return render(
        request,
        "core/auth.html",
        {
            "aba": aba,
            "cadastro_form": cadastro_form,
            "login_form": login_form,
            "next": next_url,
        },
    )


@require_POST
def govbr_simulado(request):
    """Simula o retorno do Gov.br. Em produção, troque por OAuth2/OpenID do login único."""
    with transaction.atomic():
        user, criado = User.objects.get_or_create(
            username=GOVBR_DEMO_CPF,
            defaults={"email": "cidadao.govbr@example.com", "first_name": "Mariana"},
        )
        if criado:
            user.set_unusable_password()
            user.save()
        PerfilCidadao.objects.get_or_create(
            user=user,
            defaults={
                "cpf": GOVBR_DEMO_CPF,
                "origem": PerfilCidadao.Origem.GOVBR,
                "email_verificado": True,
            },
        )
    login(request, user)
    return redirect("core:dashboard")


def verificar_2fa(request):
    """Verificação em duas etapas simulada: código de 6 dígitos enviado ao e-mail."""
    user_id = request.session.get(SESSION_2FA_USER)
    if not user_id:
        return redirect("core:auth")
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        _limpar_2fa(request)
        return redirect("core:auth")

    form = CodigoForm()
    if request.method == "POST":
        if request.POST.get("acao") == "reenviar":
            _iniciar_2fa(request, user, request.session.get(SESSION_2FA_NEXT, ""))
            messages.info(request, "Enviamos um novo código para o seu e-mail.")
            return redirect("core:verificar")

        form = CodigoForm(request.POST)
        if form.is_valid():
            tentativas = request.session.get(SESSION_2FA_TENTATIVAS, 0) + 1
            request.session[SESSION_2FA_TENTATIVAS] = tentativas
            if time.time() > request.session.get(SESSION_2FA_EXPIRA, 0):
                form.add_error("codigo", "Código expirado. Peça um novo código.")
            elif tentativas > settings.AIB_2FA_MAX_TENTATIVAS:
                form.add_error("codigo", "Muitas tentativas. Peça um novo código.")
            elif secrets.compare_digest(
                form.cleaned_data["codigo"], request.session.get(SESSION_2FA_CODE, "")
            ):
                destino = request.session.get(SESSION_2FA_NEXT, "")
                PerfilCidadao.objects.filter(user=user).update(email_verificado=True)
                _limpar_2fa(request)
                login(request, user)
                return redirect(destino or "core:dashboard")
            else:
                form.add_error("codigo", "Código incorreto.")

    return render(
        request,
        "core/verificar.html",
        {
            "form": form,
            "email": user.email,
            "codigo_demo": request.session.get(SESSION_2FA_CODE)
            if settings.AIB_DEMO_MOSTRAR_CODIGO
            else None,
        },
    )


@require_POST
def sair(request):
    logout(request)
    return redirect("core:auth")


# --------------------------------------------------------------------------- #
# Dashboard (Tela 2)
# --------------------------------------------------------------------------- #
def _nome_exibicao(user):
    if user.first_name:
        return user.first_name
    return (user.email.split("@")[0] if user.email else user.get_username()).replace(".", " ").title()


def _contexto_localizacao(user):
    perfil = getattr(user, "perfil", None)
    return {
        "localizacao": perfil.localizacao if perfil else "",
        "loc_estado": perfil.estado if perfil else "",
        "loc_cidade": perfil.cidade if perfil else "",
        "loc_bairro": perfil.bairro if perfil else "",
        "ufs": localidades.UFS,
        "bairros_df": sorted(r["nome"] for r in assistente_virtual.REGIOES.values()),
    }


@login_required
def dashboard(request):
    minhas = request.user.solicitacoes.all()
    melhorias = (
        Solicitacao.objects.filter(status=Solicitacao.Status.RESOLVIDO)
        .exclude(foto_depois="")
        .exclude(foto_depois__isnull=True)[:3]
    )
    return render(
        request,
        "core/dashboard.html",
        {
            "nome": _nome_exibicao(request.user),
            "solicitacoes": minhas[:5],
            "total_solicitacoes": minhas.count(),
            "melhorias": melhorias,
            **_contexto_localizacao(request.user),
            "nav_ativo": "inicio",
        },
    )


# --------------------------------------------------------------------------- #
# Câmera com GPS (Tela 3)
# --------------------------------------------------------------------------- #
@login_required
def camera(request):
    return render(request, "core/camera.html")


# --------------------------------------------------------------------------- #
# Revisão e envio (Tela 4)
# --------------------------------------------------------------------------- #
MAX_FOTO_BYTES = 6 * 1024 * 1024


def _decodificar_foto(foto_base64):
    """Converte o data URL em um JPEG normalizado. Lança ValueError se for inválido."""
    if not foto_base64 or "," not in foto_base64:
        raise ValueError("Foto não encontrada. Tire uma nova foto.")
    cabecalho, dados = foto_base64.split(",", 1)
    if not cabecalho.startswith("data:image/"):
        raise ValueError("Formato de foto inválido.")
    try:
        bruto = base64.b64decode(dados, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("Foto corrompida. Tire uma nova foto.")
    if len(bruto) > MAX_FOTO_BYTES:
        raise ValueError("Foto muito grande. Tire uma nova foto.")
    try:
        imagem = Image.open(io.BytesIO(bruto))
        imagem.load()
    except (UnidentifiedImageError, OSError):
        raise ValueError("Arquivo de imagem inválido.")
    saida = io.BytesIO()
    imagem.convert("RGB").save(saida, format="JPEG", quality=85)
    return ContentFile(saida.getvalue(), name=f"{uuid.uuid4().hex}.jpg")


def _validar_envio(post):
    """Valida o POST da revisão. Retorna (dados, erros)."""
    erros = []
    dados = {}

    try:
        dados["foto"] = _decodificar_foto(post.get("foto_base64", ""))
    except ValueError as exc:
        erros.append(str(exc))

    try:
        lat = float(post.get("latitude", ""))
        lng = float(post.get("longitude", ""))
        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            raise ValueError
        dados["latitude"], dados["longitude"] = lat, lng
    except ValueError:
        erros.append("Localização GPS ausente ou inválida. Tire uma nova foto.")

    capturada = parse_datetime(post.get("capturada_em", "") or "")
    agora = timezone.now()
    if capturada is None or timezone.is_naive(capturada):
        erros.append("Horário da captura ausente. Tire uma nova foto.")
    else:
        idade = agora - capturada
        limite = timedelta(minutes=settings.AIB_FOTO_IDADE_MAXIMA_MIN)
        if idade < timedelta(minutes=-2) or idade > limite:
            erros.append("A foto expirou. Tire uma nova foto para enviar.")
        dados["capturada_em"] = capturada

    categoria = post.get("categoria", "")
    if categoria not in Solicitacao.Categoria.values:
        erros.append("Escolha a categoria do problema.")
    dados["categoria"] = categoria
    dados["descricao"] = (post.get("descricao", "") or "").strip()[:280]
    return dados, erros


@login_required
def revisao(request):
    erros = []
    categoria = ""
    descricao = ""

    if request.method == "POST":
        dados, erros = _validar_envio(request.POST)
        categoria, descricao = dados.get("categoria", ""), dados.get("descricao", "")
        if not erros:
            Solicitacao.objects.create(usuario=request.user, **dados)
            messages.success(request, "Solicitação enviada! Você pode acompanhar o andamento abaixo.")
            return redirect("core:dashboard")

    return render(
        request,
        "core/revisao.html",
        {
            "erros": erros,
            "categorias": Solicitacao.Categoria.choices,
            "categoria_selecionada": categoria,
            "descricao": descricao,
        },
    )


# --------------------------------------------------------------------------- #
# Mapa, Transparência e Perfil (barra de navegação)
# --------------------------------------------------------------------------- #
def _nome_voto(confirma):
    return None if confirma is None else ("sim" if confirma else "nao")


def _resumo_votos(solicitacao, usuario):
    contagem = solicitacao.votos.aggregate(
        sim=Count("id", filter=Q(confirma=True)), nao=Count("id", filter=Q(confirma=False))
    )
    meu = solicitacao.votos.filter(usuario=usuario).values_list("confirma", flat=True).first()
    return {"votos_sim": contagem["sim"], "votos_nao": contagem["nao"], "meu_voto": _nome_voto(meu)}


@login_required
@require_POST
def votar(request, pk):
    """Registra, troca ou remove (tocar de novo no mesmo botão) o voto do usuário numa melhoria resolvida."""
    solicitacao = get_object_or_404(Solicitacao, pk=pk)
    if solicitacao.status != Solicitacao.Status.RESOLVIDO:
        return JsonResponse({"erro": "Só é possível votar em solicitações resolvidas."}, status=400)
    escolha = request.POST.get("voto")
    if escolha not in ("sim", "nao"):
        return JsonResponse({"erro": "Voto inválido."}, status=400)

    confirma = escolha == "sim"
    existente = Voto.objects.filter(solicitacao=solicitacao, usuario=request.user).first()
    if existente and existente.confirma == confirma:
        existente.delete()
    else:
        Voto.objects.update_or_create(
            solicitacao=solicitacao, usuario=request.user, defaults={"confirma": confirma}
        )
    return JsonResponse(_resumo_votos(solicitacao, request.user))


@login_required
def mapa(request):
    """Mapa público das solicitações. Não expõe nenhum dado pessoal (usuário, CPF, e-mail)."""
    pontos = []
    solicitacoes = Solicitacao.objects.annotate(
        votos_sim=Count("votos", filter=Q(votos__confirma=True)),
        votos_nao=Count("votos", filter=Q(votos__confirma=False)),
    )[:500]
    meus_votos = dict(Voto.objects.filter(usuario=request.user).values_list("solicitacao_id", "confirma"))
    for s in solicitacoes:
        resolvida = s.status == Solicitacao.Status.RESOLVIDO
        ponto = {
            "lat": s.latitude,
            "lng": s.longitude,
            "protocolo": s.protocolo,
            "categoria": s.get_categoria_display(),
            "status": s.get_status_display(),
            "resolvida": resolvida,
            "data": s.data_criacao.strftime("%d/%m/%Y"),
            "id": s.pk,
            "votos_sim": s.votos_sim,
            "votos_nao": s.votos_nao,
            "meu_voto": _nome_voto(meus_votos.get(s.pk)),
        }
        if resolvida and s.foto_depois:
            ponto["antes"] = s.foto.url
            ponto["depois"] = s.foto_depois.url
        pontos.append(ponto)
    return render(request, "core/mapa.html", {"pontos": pontos, "nav_ativo": "mapa"})


def _linhas(contagem, opcoes, total):
    """Monta as linhas (rótulo, quantidade, porcentagem) de um gráfico de barras simples."""
    return [
        {"label": rotulo, "n": contagem.get(valor, 0), "pct": round(100 * contagem.get(valor, 0) / total) if total else 0}
        for valor, rotulo in opcoes
    ]


@login_required
def transparencia(request):
    """Números agregados de todas as solicitações (sem dados pessoais)."""
    total = Solicitacao.objects.count()
    por_status = dict(Solicitacao.objects.values_list("status").annotate(n=Count("id")))
    por_categoria = dict(Solicitacao.objects.values_list("categoria").annotate(n=Count("id")))
    resolvidas = por_status.get(Solicitacao.Status.RESOLVIDO, 0)
    return render(
        request,
        "core/transparencia.html",
        {
            "total": total,
            "resolvidas": resolvidas,
            "em_andamento": total - resolvidas,
            "taxa_resolucao": round(100 * resolvidas / total) if total else 0,
            "linhas_status": _linhas(por_status, Solicitacao.Status.choices, total),
            "linhas_categoria": _linhas(por_categoria, Solicitacao.Categoria.choices, total),
            "nav_ativo": "transparencia",
        },
    )


@login_required
def perfil(request):
    user = request.user
    perfil_cidadao = getattr(user, "perfil", None)
    cpf = perfil_cidadao.cpf if perfil_cidadao else ""
    minhas = user.solicitacoes.all()
    return render(
        request,
        "core/perfil.html",
        {
            "nome": _nome_exibicao(user),
            "email": user.email,
            "perfil": perfil_cidadao,
            "cpf_mascarado": f"***.{cpf[3:6]}.{cpf[6:9]}-**" if len(cpf) == 11 else "",
            "total": minhas.count(),
            "resolvidas": minhas.filter(status=Solicitacao.Status.RESOLVIDO).count(),
            "nav_ativo": "perfil",
        },
    )


# --------------------------------------------------------------------------- #
# Assistente virtual
# --------------------------------------------------------------------------- #
def _regiao_padrao(perfil):
    """Região do assistente que corresponde ao bairro/cidade do perfil (senão, Plano Piloto)."""
    if perfil is not None:
        buscados = [perfil.bairro.lower(), perfil.cidade.lower()]
        for slug, r in assistente_virtual.REGIOES.items():
            if r["nome"].split(" (")[0].lower() in buscados:
                return slug
    return "plano-piloto"


@login_required
def assistente(request):
    regioes = sorted(
        ((slug, r["nome"]) for slug, r in assistente_virtual.REGIOES.items()), key=lambda x: x[1]
    )
    return render(
        request,
        "core/assistente.html",
        {
            "regioes": regioes,
            "temas": list(assistente_virtual.TEMAS.items()),
            "padrao": _regiao_padrao(getattr(request.user, "perfil", None)),
            "nav_ativo": "inicio",
        },
    )


@login_required
@require_GET
def assistente_mensagem(request):
    """Devolve a mensagem do assistente (JSON) para ?regiao=<slug>&tema=<tema>."""
    regiao = request.GET.get("regiao", "")
    tema = request.GET.get("tema", "resumo")
    if regiao not in assistente_virtual.REGIOES:
        return JsonResponse({"erro": "Cidade ou região não encontrada."}, status=400)
    if tema not in assistente_virtual.TEMAS:
        return JsonResponse({"erro": "Tema inválido."}, status=400)
    return JsonResponse(assistente_virtual.gerar_mensagem(regiao, tema, _nome_exibicao(request.user)))


@login_required
@require_POST
def definir_localizacao(request):
    """Salva estado, cidade e bairro escolhidos no perfil. Hierarquia: bairro exige cidade, cidade exige estado."""
    destino = _proximo_destino(request) or "core:dashboard"
    perfil = getattr(request.user, "perfil", None)
    if perfil is None:
        messages.error(request, "Esta conta não tem perfil de cidadão para guardar a localização.")
        return redirect(destino)

    estado = request.POST.get("estado", "").strip().upper()
    cidade = " ".join(request.POST.get("cidade", "").split())[:100]
    bairro = " ".join(request.POST.get("bairro", "").split())[:100]

    if estado and estado not in localidades.UF_NOMES:
        erro = "Estado inválido."
    elif cidade and not estado:
        erro = "Escolha o estado antes da cidade."
    elif bairro and not cidade:
        erro = "Informe a cidade antes do bairro."
    else:
        erro = None
    if erro:
        messages.error(request, erro)
        return redirect(destino)

    perfil.estado, perfil.cidade, perfil.bairro = estado, cidade, bairro
    perfil.save(update_fields=["estado", "cidade", "bairro"])
    messages.success(request, "Localização atualizada." if estado else "Localização removida.")
    return redirect(destino)


@staff_member_required(login_url="core:auth")
def painel_adm(request):
    if request.method == "POST":
        acao = request.POST.get("acao")
        solicitacao_id = request.POST.get("solicitacao_id")
        solicitacao = get_object_or_404(Solicitacao, pk=solicitacao_id)

        if acao == "atualizar":
            novo_status = request.POST.get("status")
            if novo_status in Solicitacao.Status.values:
                solicitacao.status = novo_status
            if "foto_depois" in request.FILES:
                solicitacao.foto_depois = request.FILES["foto_depois"]
            solicitacao.save()
            messages.success(request, f"Protocolo {solicitacao.protocolo} atualizado com sucesso!")

        elif acao == "excluir":
            proto = solicitacao.protocolo
            solicitacao.delete()
            messages.warning(request, f"Registro {proto} removido.")

        return redirect("core:painel_adm")

    status_filtro = request.GET.get("status", "")
    categoria_filtro = request.GET.get("categoria", "")
    busca = request.GET.get("q", "").strip()

    qs = Solicitacao.objects.select_related("usuario", "usuario__perfil").annotate(
        votos_sim=Count("votos", filter=Q(votos__confirma=True)),
        votos_nao=Count("votos", filter=Q(votos__confirma=False)),
    )

    if status_filtro:
        qs = qs.filter(status=status_filtro)
    if categoria_filtro:
        qs = qs.filter(categoria=categoria_filtro)
    if busca:
        filtro_q = Q(descricao__icontains=busca) | Q(usuario__username__icontains=busca)
        num_proto = busca.upper().replace("AIB-", "").split("-")[-1]
        if num_proto.isdigit():
            filtro_q |= Q(pk=int(num_proto))
        qs = qs.filter(filtro_q)

    todas = Solicitacao.objects.all()
    contadores = {
        "total": todas.count(),
        "recebido": todas.filter(status=Solicitacao.Status.RECEBIDO).count(),
        "em_analise": todas.filter(status=Solicitacao.Status.EM_ANALISE).count(),
        "equipe_a_caminho": todas.filter(status=Solicitacao.Status.EQUIPE_A_CAMINHO).count(),
        "resolvido": todas.filter(status=Solicitacao.Status.RESOLVIDO).count(),
    }

    return render(
        request,
        "core/painel_adm.html",
        {
            "solicitacoes": qs,
            "contadores": contadores,
            "status_choices": Solicitacao.Status.choices,
            "categoria_choices": Solicitacao.Categoria.choices,
            "status_filtro": status_filtro,
            "categoria_filtro": categoria_filtro,
            "busca": busca,
        },
    ) 
@staff_member_required(login_url="core:auth")
def painel_adm_assistente(request):
    from . import assistente_adm

    pergunta = request.GET.get("q", "")
    resultado = assistente_adm.responder_gestor(pergunta)
    return JsonResponse(resultado)


def faq(request):
    return render(request, "core/faq.html")

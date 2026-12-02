from django.conf import settings
from django.db import models

from .localidades import UF_NOMES


class PerfilCidadao(models.Model):
    """Extensão do User: guarda o CPF (somente dígitos) e o estado da verificação por 2FA."""

    class Origem(models.TextChoices):
        LOCAL = "local", "Conta AIB"
        GOVBR = "govbr", "Gov.br (simulado)"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil"
    )
    cpf = models.CharField("CPF", max_length=11, unique=True)
    origem = models.CharField(max_length=10, choices=Origem.choices, default=Origem.LOCAL)
    email_verificado = models.BooleanField(default=False)
    # Localização escolhida pelo cidadão (opcional). Hierarquia: estado > cidade > bairro.
    estado = models.CharField("estado (UF)", max_length=2, blank=True)
    cidade = models.CharField(max_length=100, blank=True)
    bairro = models.CharField("bairro / região", max_length=100, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "perfil do cidadão"
        verbose_name_plural = "perfis de cidadãos"

    @property
    def localizacao(self):
        """Rótulo curto para o topo da tela: 'Bairro, Cidade' (ou só a cidade / o estado)."""
        base = self.cidade or UF_NOMES.get(self.estado, "")
        return ", ".join(p for p in (self.bairro, base) if p)

    @property
    def cpf_formatado(self):
        c = self.cpf
        return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else c

    def __str__(self):
        return f"{self.user.get_username()} ({self.cpf_formatado})"


class Solicitacao(models.Model):
    class Categoria(models.TextChoices):
        ASFALTO = "asfalto", "Asfalto"
        ILUMINACAO = "iluminacao", "Iluminação"
        SANEAMENTO = "saneamento", "Saneamento"
        SINALIZACAO = "sinalizacao", "Sinalização"

    class Status(models.TextChoices):
        RECEBIDO = "recebido", "Recebido"
        EM_ANALISE = "em_analise", "Em Análise"
        EQUIPE_A_CAMINHO = "equipe_a_caminho", "Equipe a Caminho"
        RESOLVIDO = "resolvido", "Resolvido"

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="solicitacoes"
    )
    categoria = models.CharField(max_length=20, choices=Categoria.choices)
    descricao = models.TextField("descrição", max_length=280, blank=True)
    foto = models.ImageField(upload_to="solicitacoes/%Y/%m/")
    foto_depois = models.ImageField(
        "foto depois (resolvido)", upload_to="solicitacoes/depois/%Y/%m/", null=True, blank=True
    )
    latitude = models.FloatField()
    longitude = models.FloatField()
    capturada_em = models.DateTimeField(
        "capturada em", null=True, blank=True, help_text="Horário da foto informado pelo dispositivo."
    )
    data_criacao = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RECEBIDO)

    class Meta:
        ordering = ["-data_criacao"]
        verbose_name = "solicitação"
        verbose_name_plural = "solicitações"

    # Classes Tailwind de cada badge de status (o CDN gera o CSS a partir do DOM).
    _BADGES = {
        Status.RECEBIDO: "bg-slate-100 text-slate-600",
        Status.EM_ANALISE: "bg-amber-50 text-amber-700",
        Status.EQUIPE_A_CAMINHO: "bg-blue-50 text-blue-700",
        Status.RESOLVIDO: "bg-emerald-50 text-emerald-700",
    }

    @property
    def protocolo(self):
        ano = self.data_criacao.year if self.data_criacao else "----"
        return f"AIB-{ano}-{self.pk or 0:04d}"

    @property
    def badge_classes(self):
        return self._BADGES.get(self.status, self._BADGES[self.Status.RECEBIDO])

    def __str__(self):
        return f"{self.protocolo} · {self.get_categoria_display()}"


class Voto(models.Model):
    """Confirmação da vizinhança sobre uma melhoria: 'Realmente resolvido?' (Sim/Não). Um voto por usuário."""

    solicitacao = models.ForeignKey(Solicitacao, on_delete=models.CASCADE, related_name="votos")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="votos")
    confirma = models.BooleanField(help_text="True = confirma que foi resolvido; False = contesta.")
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["solicitacao", "usuario"], name="um_voto_por_usuario")
        ]
        verbose_name = "voto"
        verbose_name_plural = "votos"

    def __str__(self):
        return f"{self.solicitacao.protocolo}: {'Sim' if self.confirma else 'Não'}"

"""Cria dados de demonstração no Distrito Federal: usuária, solicitações e antes/depois."""
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone
from PIL import Image, ImageDraw

from core.models import PerfilCidadao, Solicitacao

User = get_user_model()
C, S = Solicitacao.Categoria, Solicitacao.Status

# (categoria, descrição, status, latitude, longitude, tem foto "depois")
EXEMPLOS = [
    (C.ASFALTO, "Buraco na via (exemplo)", S.RESOLVIDO, -15.8335, -48.0560, True),   # Taguatinga
    (C.ILUMINACAO, "Poste apagado (exemplo)", S.EM_ANALISE, -15.8310, -48.0590, False),
    (C.SANEAMENTO, "Bueiro obstruído (exemplo)", S.RECEBIDO, -15.8200, -48.1050, False),  # Ceilândia
    (C.SINALIZACAO, "Placa danificada (exemplo)", S.EQUIPE_A_CAMINHO, -15.8180, -48.1090, False),
    (C.ILUMINACAO, "Lâmpada queimada (exemplo)", S.RESOLVIDO, -15.7950, -47.8830, True),  # Plano Piloto
    (C.ASFALTO, "Asfalto afundado (exemplo)", S.EM_ANALISE, -15.8750, -48.0850, False),  # Samambaia
    (C.SINALIZACAO, "Faixa de pedestre apagada (exemplo)", S.RECEBIDO, -15.8395, -48.0265, False),  # Águas Claras
]


def imagem(texto, cor):
    """Gera uma imagem simples (placeholder) em JPEG."""
    img = Image.new("RGB", (640, 480), cor)
    ImageDraw.Draw(img).text((24, 24), texto, fill=(255, 255, 255))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=80)
    return ContentFile(buf.getvalue())


class Command(BaseCommand):
    help = "Cria o usuário demo (CPF 529.982.247-25 / senha aib12345) e solicitações de exemplo no DF."

    def handle(self, *args, **options):
        user, criado = User.objects.get_or_create(
            username="52998224725",
            defaults={"first_name": "Mariana", "email": "mariana@example.com"},
        )
        if criado:
            user.set_password("aib12345")
            user.save()
        PerfilCidadao.objects.get_or_create(
            user=user,
            defaults={"cpf": "52998224725", "email_verificado": True, "estado": "DF", "cidade": "Brasília", "bairro": "Taguatinga"},
        )

        if user.solicitacoes.exists():
            self.stdout.write("Solicitações de demonstração já existem; nada a criar.")
        else:
            for cat, desc, status, lat, lng, depois in EXEMPLOS:
                s = Solicitacao(
                    usuario=user, categoria=cat, descricao=desc, status=status,
                    latitude=lat, longitude=lng, capturada_em=timezone.now(),
                )
                s.foto.save("demo.jpg", imagem(f"ANTES · {desc}", (110, 100, 90)), save=False)
                if depois:
                    s.foto_depois.save("demo_depois.jpg", imagem(f"DEPOIS · {desc}", (50, 60, 70)), save=False)
                s.save()

        self.stdout.write(self.style.SUCCESS("Dados de demonstração prontos. Login: CPF 529.982.247-25 / senha aib12345"))

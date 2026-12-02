import random
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from core.assistente_virtual import REGIOES
from core.models import PerfilCidadao, Solicitacao, Voto

User = get_user_model()


class Command(BaseCommand):
    help = "Cria solicitações e votos de teste no DF sem precisar de webcam."

    def handle(self, *args, **options):
        user, _ = User.objects.get_or_create(
            username="cidadao_teste",
            defaults={"first_name": "Morador Teste", "email": "teste@aib.gov.br"},
        )
        PerfilCidadao.objects.get_or_create(
            user=user,
            defaults={"cpf": "12345678901", "email_verificado": True, "estado": "DF", "cidade": "Brasília"},
        )

        categorias = [c[0] for c in Solicitacao.Categoria.choices]
        status_lista = [s[0] for s in Solicitacao.Status.choices]
        exemplos_desc = [
            "Buraco grande na via principal atrapalhando o trânsito.",
            "Poste com lâmpada queimada há vários dias.",
            "Bueiro entupido acumulando água da chuva.",
            "Placa de pare caída na esquina.",
        ]

        criadas = 0
        for regiao in REGIOES.values():
            for _ in range(4):
                lat = regiao["lat"] + random.uniform(-0.015, 0.015)
                lng = regiao["lng"] + random.uniform(-0.015, 0.015)
                status = random.choice(status_lista)

                sol = Solicitacao.objects.create(
                    usuario=user,
                    categoria=random.choice(categorias),
                    descricao=random.choice(exemplos_desc),
                    foto="core/img/antes.jpg",
                    latitude=lat,
                    longitude=lng,
                    status=status,
                )
                criadas += 1

                if status == Solicitacao.Status.RESOLVIDO:
                    Voto.objects.get_or_create(
                        solicitacao=sol,
                        usuario=user,
                        defaults={"confirma": random.choice([True, True, False])},
                    )

        self.stdout.write(self.style.SUCCESS(f"Sucesso! {criadas} solicitações criadas em Brasília."))

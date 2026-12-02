import base64
import io
import shutil
import tempfile
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from .forms import cpf_valido
from .models import PerfilCidadao, Solicitacao, Voto

User = get_user_model()
MEDIA_TMP = tempfile.mkdtemp()


def foto_data_url():
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "gray").save(buf, "JPEG")
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class CpfTests(TestCase):
    def test_cpf_valido(self):
        self.assertTrue(cpf_valido("11144477735"))
        self.assertFalse(cpf_valido("11144477736"))
        self.assertFalse(cpf_valido("11111111111"))
        self.assertFalse(cpf_valido("123"))


class AutenticacaoTests(TestCase):
    def test_cadastro_exige_2fa_antes_do_login(self):
        resp = self.client.post(
            reverse("core:auth"),
            {"acao": "cadastro", "cpf": "111.444.777-35", "email": "ana@exemplo.com", "senha": "senha1234"},
        )
        self.assertRedirects(resp, reverse("core:verificar"))
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertFalse(PerfilCidadao.objects.get(cpf="11144477735").email_verificado)

        errado = self.client.post(reverse("core:verificar"), {"codigo": "000000"})
        self.assertEqual(errado.status_code, 200)  # reexibe o formulário com erro

        codigo = self.client.session["aib_2fa_code"]
        ok = self.client.post(reverse("core:verificar"), {"codigo": codigo})
        self.assertRedirects(ok, reverse("core:dashboard"))
        self.assertTrue(PerfilCidadao.objects.get(cpf="11144477735").email_verificado)

    def test_senha_fraca_e_cpf_invalido(self):
        resp = self.client.post(
            reverse("core:auth"),
            {"acao": "cadastro", "cpf": "123", "email": "a@b.com", "senha": "somenteletras"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_dashboard_exige_login(self):
        resp = self.client.get(reverse("core:dashboard"))
        self.assertEqual(resp.status_code, 302)

    def test_govbr_simulado(self):
        resp = self.client.post(reverse("core:govbr"))
        self.assertRedirects(resp, reverse("core:dashboard"), fetch_redirect_response=False)


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class EnvioTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user("11144477735", "a@b.com", "senha1234")
        PerfilCidadao.objects.create(user=self.user, cpf="11144477735", email_verificado=True)
        self.client.force_login(self.user)

    def payload(self, **extra):
        dados = {
            "foto_base64": foto_data_url(),
            "latitude": "-23.5877",
            "longitude": "-46.6440",
            "capturada_em": timezone.now().isoformat(),
            "categoria": "asfalto",
            "descricao": "Buraco perto da faixa",
        }
        dados.update(extra)
        return dados

    def test_envio_valido_salva_e_redireciona(self):
        resp = self.client.post(reverse("core:revisao"), self.payload())
        self.assertRedirects(resp, reverse("core:dashboard"))
        s = Solicitacao.objects.get()
        self.assertEqual(s.usuario, self.user)
        self.assertEqual(s.status, Solicitacao.Status.RECEBIDO)
        self.assertTrue(s.foto.name.endswith(".jpg"))
        self.assertTrue(s.protocolo.startswith("AIB-"))

    def test_foto_antiga_e_rejeitada(self):
        antiga = (timezone.now() - timedelta(hours=3)).isoformat()
        resp = self.client.post(reverse("core:revisao"), self.payload(capturada_em=antiga))
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Solicitacao.objects.exists())

    def test_foto_invalida_e_categoria_invalida(self):
        resp = self.client.post(
            reverse("core:revisao"),
            self.payload(foto_base64="data:image/jpeg;base64,AAAA", categoria="outra"),
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Solicitacao.objects.exists())

    def test_dashboard_lista_solicitacoes(self):
        self.client.post(reverse("core:revisao"), self.payload())
        resp = self.client.get(reverse("core:dashboard"))
        self.assertContains(resp, "Recebido")


class NavegacaoTests(TestCase):
    """Mapa, Transparência e Perfil: exigem login, abrem e não vazam dados pessoais."""

    def setUp(self):
        self.user = User.objects.create_user("11144477735", "ana@example.com", "senha1234")
        PerfilCidadao.objects.create(user=self.user, cpf="11144477735", email_verificado=True)
        Solicitacao.objects.create(
            usuario=self.user, categoria="asfalto", foto="x.jpg", latitude=-23.58, longitude=-46.64,
            status=Solicitacao.Status.RESOLVIDO,
        )
        Solicitacao.objects.create(
            usuario=self.user, categoria="iluminacao", foto="y.jpg", latitude=-23.59, longitude=-46.65,
        )

    def test_paginas_exigem_login(self):
        for nome in ("mapa", "transparencia", "perfil"):
            self.assertEqual(self.client.get(reverse(f"core:{nome}")).status_code, 302, nome)

    def test_paginas_abrem_e_a_barra_tem_links(self):
        self.client.force_login(self.user)
        for nome in ("dashboard", "mapa", "transparencia", "perfil"):
            resp = self.client.get(reverse(f"core:{nome}"))
            self.assertEqual(resp.status_code, 200, nome)
            for destino in ("mapa", "transparencia", "perfil"):
                self.assertContains(resp, reverse(f"core:{destino}"))

    def test_transparencia_conta_corretamente(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("core:transparencia"))
        self.assertEqual(resp.context["total"], 2)
        self.assertEqual(resp.context["resolvidas"], 1)
        self.assertEqual(resp.context["taxa_resolucao"], 50)

    def test_perfil_mascara_cpf(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("core:perfil"))
        self.assertContains(resp, "***.444.777-**")
        self.assertNotContains(resp, "111.444.777-35")

    def test_mapa_nao_expoe_dados_pessoais(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("core:mapa"))
        self.assertEqual(len(resp.context["pontos"]), 2)
        self.assertNotContains(resp, "ana@example.com")
        self.assertNotContains(resp, "11144477735")


class VotoTests(TestCase):
    def setUp(self):
        self.dono = User.objects.create_user("11144477735", "a@b.com", "senha1234")
        self.vizinho = User.objects.create_user("52998224725", "v@b.com", "senha1234")
        self.resolvida = Solicitacao.objects.create(
            usuario=self.dono, categoria="asfalto", foto="x.jpg", latitude=-23.5, longitude=-46.6,
            status=Solicitacao.Status.RESOLVIDO,
        )
        self.aberta = Solicitacao.objects.create(
            usuario=self.dono, categoria="asfalto", foto="y.jpg", latitude=-23.5, longitude=-46.6,
        )

    def votar(self, solicitacao, voto):
        return self.client.post(reverse("core:votar", args=[solicitacao.pk]), {"voto": voto})

    def test_exige_login_e_post(self):
        self.assertEqual(self.votar(self.resolvida, "sim").status_code, 302)
        self.client.force_login(self.vizinho)
        self.assertEqual(self.client.get(reverse("core:votar", args=[self.resolvida.pk])).status_code, 405)

    def test_vota_troca_e_remove(self):
        self.client.force_login(self.vizinho)
        r = self.votar(self.resolvida, "sim")
        self.assertEqual(r.json(), {"votos_sim": 1, "votos_nao": 0, "meu_voto": "sim"})
        r = self.votar(self.resolvida, "nao")  # troca
        self.assertEqual(r.json(), {"votos_sim": 0, "votos_nao": 1, "meu_voto": "nao"})
        self.assertEqual(Voto.objects.count(), 1)
        r = self.votar(self.resolvida, "nao")  # mesmo botão de novo remove
        self.assertEqual(r.json(), {"votos_sim": 0, "votos_nao": 0, "meu_voto": None})
        self.assertEqual(Voto.objects.count(), 0)

    def test_um_voto_por_usuario_somam_varios_usuarios(self):
        self.client.force_login(self.vizinho)
        self.votar(self.resolvida, "sim")
        self.client.force_login(self.dono)
        r = self.votar(self.resolvida, "nao")
        self.assertEqual(r.json()["votos_sim"], 1)
        self.assertEqual(r.json()["votos_nao"], 1)

    def test_rejeita_nao_resolvida_e_voto_invalido(self):
        self.client.force_login(self.vizinho)
        self.assertEqual(self.votar(self.aberta, "sim").status_code, 400)
        self.assertEqual(self.votar(self.resolvida, "talvez").status_code, 400)
        self.assertEqual(Voto.objects.count(), 0)

    def test_mapa_traz_contagem_e_meu_voto(self):
        self.client.force_login(self.vizinho)
        self.votar(self.resolvida, "sim")
        pontos = {p["id"]: p for p in self.client.get(reverse("core:mapa")).context["pontos"]}
        self.assertEqual(pontos[self.resolvida.pk]["votos_sim"], 1)
        self.assertEqual(pontos[self.resolvida.pk]["meu_voto"], "sim")
        self.assertIsNone(pontos[self.aberta.pk]["meu_voto"])


class AssistenteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("11144477735", "ana@example.com", "senha1234", first_name="Ana")
        PerfilCidadao.objects.create(user=self.user, cpf="11144477735", email_verificado=True)
        # Duas em Taguatinga (uma resolvida) e uma em São Paulo (fora da região).
        Solicitacao.objects.create(
            usuario=self.user, categoria="asfalto", foto="a.jpg", latitude=-15.8335, longitude=-48.0560,
            status=Solicitacao.Status.RESOLVIDO,
        )
        Solicitacao.objects.create(
            usuario=self.user, categoria="iluminacao", foto="b.jpg", latitude=-15.8310, longitude=-48.0590,
        )
        Solicitacao.objects.create(
            usuario=self.user, categoria="asfalto", foto="c.jpg", latitude=-23.5887, longitude=-46.6340,
        )

    def msg(self, regiao="taguatinga", tema="resumo"):
        return self.client.get(reverse("core:assistente_mensagem"), {"regiao": regiao, "tema": tema})

    def texto(self, resp):
        return " ".join(resp.json()["paragrafos"])

    def test_exige_login(self):
        self.assertEqual(self.client.get(reverse("core:assistente")).status_code, 302)
        self.assertEqual(self.msg().status_code, 302)

    def test_pagina_abre_com_regioes_do_df(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("core:assistente"))
        self.assertContains(resp, "Taguatinga")
        self.assertContains(resp, "Ceilândia")

    def test_resumo_usa_apenas_dados_da_regiao(self):
        self.client.force_login(self.user)
        t = self.texto(self.msg())
        self.assertIn("Olá, Ana!", t)
        self.assertIn("5 de junho de 1958", t)
        self.assertIn("2 solicitações registradas", t)
        self.assertIn("1 resolvida (50%)", t)

    def test_regiao_sem_dados_e_outros_temas(self):
        self.client.force_login(self.user)
        self.assertIn("Ainda não há solicitações", self.texto(self.msg("ceilandia")))
        self.assertIn("Asfalto (1)", self.texto(self.msg(tema="problemas")))
        self.assertIn("1 melhoria foi concluída", self.texto(self.msg(tema="melhorias")))
        self.assertIn("190", self.texto(self.msg(tema="como_reportar")))

    def test_parametros_invalidos(self):
        self.client.force_login(self.user)
        self.assertEqual(self.msg("atlantida").status_code, 400)
        self.assertEqual(self.msg(tema="xyz").status_code, 400)

    def test_nao_expoe_dados_pessoais(self):
        self.client.force_login(self.user)
        for tema in ("resumo", "problemas", "melhorias", "como_reportar"):
            t = self.texto(self.msg(tema=tema))
            self.assertNotIn("11144477735", t)
            self.assertNotIn("ana@example.com", t)


class LocalizacaoTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("11144477735", "ana@example.com", "senha1234", first_name="Ana")
        self.perfil = PerfilCidadao.objects.create(user=self.user, cpf="11144477735", email_verificado=True)
        self.client.force_login(self.user)
        self.url = reverse("core:localizacao")

    def salvar(self, **dados):
        return self.client.post(self.url, dados, follow=True)

    def test_exige_login_e_post(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.url, {"estado": "DF"}).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).status_code, 405)

    def test_salva_estado_cidade_bairro_e_mostra_no_topo(self):
        resp = self.salvar(estado="DF", cidade="Brasília", bairro="Taguatinga", next=reverse("core:dashboard"))
        self.perfil.refresh_from_db()
        self.assertEqual((self.perfil.estado, self.perfil.cidade, self.perfil.bairro), ("DF", "Brasília", "Taguatinga"))
        self.assertContains(resp, "Taguatinga, Brasília")

    def test_so_estado_mostra_nome_do_estado(self):
        self.salvar(estado="SP")
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.localizacao, "São Paulo")

    def test_hierarquia_e_estado_invalido_nao_salvam(self):
        self.salvar(estado="DF", cidade="Brasília", bairro="Gama")
        for dados in ({"estado": "XX"}, {"cidade": "Brasília"}, {"estado": "DF", "bairro": "Gama"}):
            self.salvar(**dados)
            self.perfil.refresh_from_db()
            self.assertEqual((self.perfil.estado, self.perfil.cidade, self.perfil.bairro), ("DF", "Brasília", "Gama"))

    def test_em_branco_remove_e_limita_tamanho(self):
        self.salvar(estado="DF", cidade="  Brasília   ", bairro="x" * 300)
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.cidade, "Brasília")
        self.assertEqual(len(self.perfil.bairro), 100)
        self.salvar(estado="", cidade="", bairro="")
        self.perfil.refresh_from_db()
        self.assertEqual(self.perfil.localizacao, "")

    def test_next_externo_e_ignorado(self):
        resp = self.client.post(self.url, {"estado": "DF", "next": "https://evil.example/"})
        self.assertRedirects(resp, reverse("core:dashboard"), fetch_redirect_response=False)

    def test_assistente_preseleciona_o_bairro_do_perfil(self):
        self.salvar(estado="DF", cidade="Brasília", bairro="Taguatinga")
        resp = self.client.get(reverse("core:assistente"))
        self.assertEqual(resp.context["padrao"], "taguatinga")


class CepNoSeletorTests(TestCase):
    def test_dialogo_tem_campo_cep_que_nao_e_enviado(self):
        user = User.objects.create_user("11144477735", "ana@example.com", "senha1234")
        PerfilCidadao.objects.create(user=user, cpf="11144477735", email_verificado=True)
        self.client.force_login(user)
        resp = self.client.get(reverse("core:dashboard"))
        self.assertContains(resp, 'id="f-cep"')
        self.assertContains(resp, "viacep.com.br")
        self.assertNotContains(resp, 'name="cep"')  # o CEP não é enviado nem salvo

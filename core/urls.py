from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("entrar/", views.auth_view, name="auth"),
    path("entrar/govbr/", views.govbr_simulado, name="govbr"),
    path("verificar/", views.verificar_2fa, name="verificar"),
    path("sair/", views.sair, name="sair"),
    path("reportar/", views.camera, name="camera"),
    path("reportar/revisar/", views.revisao, name="revisao"),
    path("mapa/", views.mapa, name="mapa"),
    path("solicitacoes/<int:pk>/votar/", views.votar, name="votar"),
    path("transparencia/", views.transparencia, name="transparencia"),
    path("perfil/", views.perfil, name="perfil"),
    path("localizacao/", views.definir_localizacao, name="localizacao"),
    path("assistente/", views.assistente, name="assistente"),
    path("assistente/mensagem/", views.assistente_mensagem, name="assistente_mensagem"),
    path("painel-adm/", views.painel_adm, name="painel_adm"),
    path("painel-adm/assistente/", views.painel_adm_assistente, name="painel_adm_assistente"), 
        path("faq/", views.faq, name="faq"),

]

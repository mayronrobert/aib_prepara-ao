from django.contrib import admin

from .models import PerfilCidadao, Solicitacao, Voto


@admin.register(PerfilCidadao)
class PerfilCidadaoAdmin(admin.ModelAdmin):
    list_display = ("user", "cpf_formatado", "origem", "email_verificado", "criado_em")
    search_fields = ("cpf", "user__email")
    list_filter = ("origem", "email_verificado")


@admin.register(Solicitacao)
class SolicitacaoAdmin(admin.ModelAdmin):
    list_display = ("protocolo", "categoria", "status", "usuario", "data_criacao")
    list_filter = ("status", "categoria")
    list_editable = ("status",)
    search_fields = ("descricao", "usuario__email")
    readonly_fields = ("data_criacao",)


@admin.register(Voto)
class VotoAdmin(admin.ModelAdmin):
    list_display = ("solicitacao", "usuario", "confirma", "criado_em")
    list_filter = ("confirma",)

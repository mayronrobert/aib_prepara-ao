import re

from django import forms
from django.contrib.auth import get_user_model


def somente_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def cpf_valido(cpf: str) -> bool:
    """Valida CPF (11 dígitos, não repetidos, dígitos verificadores corretos)."""
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


class CadastroForm(forms.Form):
    cpf = forms.CharField(max_length=14)
    email = forms.EmailField()
    senha = forms.CharField(widget=forms.PasswordInput, min_length=8, max_length=128)

    def clean_cpf(self):
        cpf = somente_digitos(self.cleaned_data["cpf"])
        if not cpf_valido(cpf):
            raise forms.ValidationError("Informe um CPF válido.")
        from .models import PerfilCidadao

        if PerfilCidadao.objects.filter(cpf=cpf).exists():
            raise forms.ValidationError("Este CPF já possui cadastro. Use \"Já tenho conta\".")
        return cpf

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Este e-mail já está em uso.")
        return email

    def clean_senha(self):
        senha = self.cleaned_data["senha"]
        if not (re.search(r"[A-Za-z]", senha) and re.search(r"\d", senha)):
            raise forms.ValidationError("Use letras e números na senha.")
        return senha


class LoginForm(forms.Form):
    cpf = forms.CharField(max_length=14)
    senha = forms.CharField(widget=forms.PasswordInput, max_length=128)

    def clean_cpf(self):
        cpf = somente_digitos(self.cleaned_data["cpf"])
        if not cpf_valido(cpf):
            raise forms.ValidationError("Informe um CPF válido.")
        return cpf


class CodigoForm(forms.Form):
    codigo = forms.CharField(max_length=6, min_length=6)

    def clean_codigo(self):
        codigo = somente_digitos(self.cleaned_data["codigo"])
        if len(codigo) != 6:
            raise forms.ValidationError("Digite os 6 dígitos do código.")
        return codigo

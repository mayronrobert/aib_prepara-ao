import re

from django.core.exceptions import ValidationError


def limpar_cpf(valor):
    """Remove tudo que não for dígito."""
    return re.sub(r"\D", "", valor or "")


def validar_cpf(valor):
    """Valida CPF pelos dois dígitos verificadores."""
    cpf = limpar_cpf(valor)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        raise ValidationError("CPF inválido.")
    for n in (9, 10):
        soma = sum(int(cpf[i]) * (n + 1 - i) for i in range(n))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[n]):
            raise ValidationError("CPF inválido.")

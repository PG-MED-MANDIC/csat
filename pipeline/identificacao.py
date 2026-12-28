"""Protege o campo de identificação dos comentários quando o aluno escreve outra coisa no lugar do
nome. O painel nunca mostra e-mail, CPF ou telefone."""
from __future__ import annotations

import re

_EMAIL = re.compile(r"[\w.+-]*@[\w.-]*")
# Sequência longa de dígitos, com ou sem pontuação: CPF, telefone, documento.
_NUMERO = re.compile(r"\+?\(?\d[\d\s().\-/]{6,}\d")
_SOBRA = " \t-–—,;:|/()<>[]."
_TRECHO = 6


def _parece_nome(texto: str) -> bool:
    palavras = texto.split()
    if len(palavras) < 2 or any(c.isdigit() for c in texto):
        return False
    return not any(p.casefold().strip(_SOBRA) in {"email", "e-mail", "cpf", "telefone", "celular"}
                   for p in palavras)


def limpar_nome(nome) -> str:
    texto = " ".join(str(nome or "").split())
    email = _EMAIL.search(texto)
    if not email and not _NUMERO.search(texto):
        return texto
    resto = " ".join(_NUMERO.sub(" ", _EMAIL.sub(" ", texto)).split()).strip(_SOBRA)
    if _parece_nome(resto):
        return resto
    if not email:
        return ""
    # Só o começo do que foi escrito, sem chegar ao "@" nem mostrar o usuário inteiro do e-mail.
    arroba = texto.index("@")
    trecho = _NUMERO.sub("", texto[:min(_TRECHO, max(1, arroba - 2))]).strip(_SOBRA)
    return f"{trecho}..." if trecho else ""


def limpar_identificacao(data_feedback: list[dict]) -> tuple[list[dict], int]:
    """Aplica a regra ao nome e tira e-mail escrito dentro do comentário. Devolve também quantos
    registros mudaram (só a contagem, sem dado pessoal)."""
    saida, mudou = [], 0
    for r in data_feedback:
        novo = dict(r)
        if novo.get("nome"):
            novo["nome"] = limpar_nome(novo["nome"])
        if "@" in str(novo.get("feedback") or ""):
            novo["feedback"] = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]*\w", "[e-mail removido]", novo["feedback"])
        mudou += novo != r
        saida.append(novo)
    return saida, mudou

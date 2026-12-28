"""Deixa no painel só as respostas de cursos da Pós-Médica (Posmed).

A pesquisa do Typeform também chega de outras áreas (ex.: odontologia) e a resposta não traz
nenhum campo dizendo se é Pós-Med, então o critério é o nome do curso (`habilitacao`).

Curso novo da Pós-Med: acrescentar em CURSOS_POSMED (o log da atualização lista o que foi descartado).
A lista veio das habilitações da base de alunos da Pós-Med em 28/12/2026.
"""
from __future__ import annotations

import unicodedata
from collections import Counter
from urllib.parse import unquote

CURSOS_POSMED = (
    "Academia Docente",
    "AceleraMed",
    "Cardiologia",
    "Dermatologia",
    "Dermatologia Cirúrgica",
    "Dermatologia Clínica",
    "Dermatologia Estética",
    "Dermatologia One",
    "Endocrinologia",
    "Endocrinologia Clínica",
    "Endocrinologia Digital",
    "Estética Íntima e Longevidade Feminina",
    "Fundamentos da Dermatologia",
    "Fundamentos da Endocrinologia",
    "Fundamentos da Oftalmologia",
    "Fundamentos da Psiquiatria",
    "Geriatria e Longevidade",
    "Gestão de Clínicas e Consultórios",
    "Ginecologia Ambulatorial e Saúde da Mulher",
    "Ginecologia e Estética Íntima Avançada e Regenerativa",
    "Ginecologia, Obstetrícia e Mastologia",
    # Tem "Odontologia" no nome, mas está na base de alunos da Pós-Med.
    "Influência Digital e Empreendedorismo na Odontologia",
    "Medicina de Emergência",
    "Medicina de Urgência e Emergência",
    "Medicina do Esporte",
    "Medicina do Trabalho Digital",
    "Neuropediatria",
    "Neuropediatria Digital",
    "Nutrologia",
    "Nutrologia Digital",
    "Oftalmologia",
    "Pediatria",
    "Pediatria Aplicada ao Consultório",
    "Pediatria Digital",
    "Psiquiatria",
    "Psiquiatria Clínica",
    "Psiquiatria Infantil",
    "Psiquiatria da Infância e Adolescência",
    "Tricologia",
)


def normalizar(nome) -> str:
    """Sem acento, sem diferença de maiúsculas/espaços e sem "%20"."""
    texto = unicodedata.normalize("NFKD", unquote(str(nome if nome is not None else "")))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.split()).casefold()


_ACEITOS = frozenset(normalizar(c) for c in CURSOS_POSMED)


def eh_posmed(habilitacao) -> bool:
    return normalizar(habilitacao) in _ACEITOS


def filtrar_posmed(
    data_geral: list[dict], data_itens: list[dict], data_feedback: list[dict]
) -> tuple[list[dict], list[dict], list[dict], Counter]:
    """Remove respostas de fora da Pós-Med, com seus itens e comentários. Devolve também a
    contagem de respostas removidas por curso (só nome do curso, sem dado pessoal)."""
    geral, fora, ids_fora = [], Counter(), set()
    for r in data_geral:
        if eh_posmed(r.get("habilitacao")):
            geral.append(r)
        else:
            fora[" ".join(str(r.get("habilitacao") or "").split()) or "(sem curso)"] += 1
            ids_fora.add(str(r.get("db-id")))
    itens = [r for r in data_itens if str(r.get("db-id")) not in ids_fora]
    feedback = [
        r for r in data_feedback
        if str(r.get("db_id")) not in ids_fora and eh_posmed(r.get("hab"))
    ]
    return geral, itens, feedback, fora

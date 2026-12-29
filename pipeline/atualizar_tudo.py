"""Orquestra a atualização do dataset "CSAT por item" do dashboard: obtém a
planilha da pesquisa no Indecx e regrava DATA_GERAL/DATA_ITENS/
DATA_FEEDBACK/DATA_TURMAS em ../data.js (index.html só recebe o timestamp de
"última atualização"). Um comando só:

    python pipeline/atualizar_tudo.py

Antes de chamar a API, reaproveita a planilha de hoje se ela já tiver sido
baixada (evita gerar uma segunda exportação sem querer, se rodar duas vezes
no mesmo dia). Se quiser forçar um download novo, apague a planilha do dia
em dados-fonte/ antes de rodar.

Lê e grava data.enc (criptografado, ver protecao.py) -- data.js aberto só
existe localmente/no runner, nunca é versionado (tem nome de aluno).

NÃO mexe no dataset "NPS Pós-Médica" (DATA_NPS/DATA_FEEDBACK_FULL) -- ver
README.md > "O que este pipeline NÃO faz". Esse continua sendo atualizado
manualmente, fora deste pipeline, até decidirmos o que fazer com ele.

Não faz git add/commit/push -- isso continua manual de propósito (ver
README.md), pra sempre ter uma revisão humana antes de publicar no
repositório público. O resumo (console e pipeline/atualizacoes.log) só
contém contagens agregadas -- nunca nome, comentário completo ou qualquer
dado identificável de aluno.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from engajamento_novo import NOVO_DESDE_PADRAO, carregar_convites, construir
from config import DADOS_FONTE_DIR, DATA_ENC_PATH, DATA_JS_PATH, INDEX_HTML_PATH, PIPELINE_DIR
from fetch_indecx import fetch_and_save
from indecx_client import IndecxConfigurationError
from protecao import cifrar_arquivo, decifrar_arquivo, obter_senha
from filtro_posmed import filtrar_posmed
from identificacao import limpar_identificacao
from fonte_typeform import carregar_linhas as carregar_linhas_typeform
from fonte_typeform import rows_do_typeform
from mesclar import mesclar_por_id, rotular_pendentes
from render_index import (
    carregar_mapa_turmas,
    read_const,
    read_di_turma_map,
    upsert_all,
    upsert_di_turma_map,
    upsert_engajamento,
    upsert_last_update,
)

# Desde a migração pro GitHub Actions (2026-09-21), o runner roda em UTC --
# sem fuso explícito, "última atualização" saía 3h atrasada (hora de
# Brasília não observa horário de verão desde 2019, sempre UTC-3).
FUSO_BR = ZoneInfo("America/Sao_Paulo")
from transform_csat import (
    build_data_feedback,
    build_data_geral,
    build_data_itens,
    build_data_turmas,
    melt_raw_export,
)

LOG_PATH = PIPELINE_DIR / "atualizacoes.log"


def _log(lines: list[str]) -> None:
    text = "\n".join(lines) + "\n"
    print(text)
    with LOG_PATH.open("a", encoding="utf-8") as f:
        f.write(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} =====\n")
        f.write(text)


def _planilha_de_hoje() -> Path | None:
    path = DADOS_FONTE_DIR / f"export_indecx_csat_{date.today():%y_%m_%d}.xlsx"
    return path if path.exists() else None



def _engajamento_novo_se_ligado(antigo: dict, data_geral: list[dict], report: list[str]) -> dict:
    """Calcula o engajamento pelo método NOVO (Book + checklist, ver engajamento_novo.py) e registra a
    comparação com o antigo no relatório. Só SUBSTITUI o antigo quando ENGAJAMENTO_METODO=novo (padrão desde 16/11/2026;
    ENGAJAMENTO_METODO=antigo volta ao método do BigQuery). Qualquer erro cai de volta no antigo, sem quebrar."""
    try:
        convites = carregar_convites(DADOS_FONTE_DIR, DADOS_FONTE_DIR.parent / "automacao-dashboard" / "dados-fonte")
        if convites is None:
            report.append("OK -- Engajamento (método novo): convites_turma_modulo.json não encontrado -- seguindo no método antigo.")
            return antigo
        novo, linhas = construir(
            convites, data_geral, antigo, datetime.now(FUSO_BR).date(),
            novo_desde=os.getenv("ENGAJAMENTO_NOVO_DESDE") or NOVO_DESDE_PADRAO,
        )
        report.extend(linhas)
        if (os.getenv("ENGAJAMENTO_METODO") or "novo").lower() == "novo":
            report.append("OK -- Engajamento: usando o método NOVO (ENGAJAMENTO_METODO=novo).")
            return novo
        report.append("OK -- Engajamento: método NOVO só calculado e comparado; publicado segue o antigo (ENGAJAMENTO_METODO=antigo).")
    except Exception:
        report.append("OK -- Engajamento (método novo): ERRO ao calcular -- seguindo no método antigo. Detalhes:")
        report.append(traceback.format_exc())
    return antigo

def main() -> int:
    report: list[str] = []

    # O repositório só tem data.enc -- decifra antes de mexer e cifra de novo
    # no fim. Senha: env CSAT_SENHA (secret do Actions) ou digitada.
    try:
        senha = obter_senha()
        if DATA_ENC_PATH.exists():
            decifrar_arquivo(DATA_ENC_PATH, DATA_JS_PATH, senha)
        elif not DATA_JS_PATH.exists():
            raise RuntimeError(f"nem {DATA_ENC_PATH.name} nem {DATA_JS_PATH.name} encontrados")
    except Exception as e:
        report.append(f"FALHOU ao decifrar data.enc (senha errada ou ausente?): {type(e).__name__} {e}")
        _log(report)
        return 1

    # Fonte Typeform (webhook -> n8n -> typeform_respostas.json, ver fonte_typeform.py). Sem o
    # arquivo, tudo roda exatamente como antes (só Indecx). Com ele, o Indecx passa a ser opcional:
    # se cair ou for desligado, a atualização segue só com o Typeform, e o resultado é MESCLADO ao
    # que já está em data.js (o histórico nunca é apagado).
    linhas_typeform = carregar_linhas_typeform(
        DADOS_FONTE_DIR, DADOS_FONTE_DIR.parent / "automacao-dashboard" / "dados-fonte"
    )

    report.append("PASSO 1/2 -- obter a planilha da pesquisa CSAT por item no Indecx")
    output_path: Path | None = None
    existing = _planilha_de_hoje()
    if existing is not None:
        output_path = existing
        report.append(
            f"  Reaproveitando planilha já baixada hoje: "
            f"{output_path.relative_to(DADOS_FONTE_DIR.parent)} "
            "(evita baixar a mesma base de novo)."
        )
    else:
        try:
            output_path = fetch_and_save()
        except (IndecxConfigurationError, RuntimeError) as e:
            report.append(f"  FALHOU: {e}")
            if not linhas_typeform:
                _log(report)
                return 1
            report.append("  Indecx indisponível -- seguindo só com o Typeform.")
        except Exception:
            report.append("  FALHOU: erro inesperado ao buscar na API. Detalhes:")
            report.append(traceback.format_exc())
            if not linhas_typeform:
                _log(report)
                return 1
            report.append("  Indecx indisponível -- seguindo só com o Typeform.")
        else:
            if output_path is None:
                if not linhas_typeform:
                    report.append("  --dry-run ou exportação vazia -- index.html não foi alterado.")
                    _log(report)
                    return 0
                report.append("  Sem planilha do Indecx hoje -- seguindo só com o Typeform.")
            else:
                report.append(f"  OK -- planilha salva em {output_path.relative_to(DADOS_FONTE_DIR.parent)}.")

    report.append("\nPASSO 2/2 -- recalcular DATA_GERAL/DATA_ITENS/DATA_FEEDBACK/DATA_TURMAS")
    try:
        melt_warnings: list[str] = []
        rows: list[dict] = []
        if output_path is not None:
            rows += melt_raw_export(pd.read_excel(output_path), warnings=melt_warnings)
        if linhas_typeform:
            rows_tf, resumo_tf = rows_do_typeform(linhas_typeform, warnings=melt_warnings)
            report.append(f"  Typeform: {resumo_tf}.")
            rows += rows_tf
        di_turma_map = read_di_turma_map(DATA_JS_PATH)

        # Turmas novas / correções vindas de mapa_turmas.json (gerado LOCAL por
        # automacao-dashboard/atualizar_mapa_turmas.py, sem dado pessoal). Se não
        # existir, o DI_TURMA_MAP segue como está. Em CI, DADOS_FONTE_DIR já é
        # automacao-dashboard/dados-fonte; local, cai na 2ª pasta.
        extra_turmas = carregar_mapa_turmas(
            DADOS_FONTE_DIR, DADOS_FONTE_DIR.parent / "automacao-dashboard" / "dados-fonte"
        )
        if extra_turmas:
            n_novas = sum(1 for k in extra_turmas if k not in di_turma_map)
            n_corrigidas = sum(1 for k, v in extra_turmas.items() if k in di_turma_map and di_turma_map[k] != v)
            di_turma_map = {**di_turma_map, **extra_turmas}
            upsert_di_turma_map(DATA_JS_PATH, di_turma_map)
            report.append(
                f"  Mapa de turmas: +{n_novas} novas, {n_corrigidas} corrigidas (de mapa_turmas.json)."
            )
        else:
            report.append("  Mapa de turmas: mapa_turmas.json não encontrado -- DI_TURMA_MAP mantido.")

        data_geral = build_data_geral(rows, di_turma_map)
        data_itens = build_data_itens(rows)
        data_feedback = build_data_feedback(rows, di_turma_map)
        # Mescla incremental SEMPRE, com ou sem Typeform: mantém o histórico de data.js, substitui o que
        # veio de novo (por db-id) e atualiza rótulos de turma antigos que estavam no nome de reserva.
        # A exportação do Indecx só traz os últimos 365 dias: sem a mescla, o que é mais antigo se perde.
        ant_geral = read_const(DATA_JS_PATH, "DATA_GERAL")
        ant_itens = read_const(DATA_JS_PATH, "DATA_ITENS")
        ant_feedback = read_const(DATA_JS_PATH, "DATA_FEEDBACK")
        n_rot = rotular_pendentes(ant_geral, di_turma_map) + rotular_pendentes(ant_feedback, di_turma_map)
        data_geral = mesclar_por_id(ant_geral, data_geral, "db-id")
        data_itens = mesclar_por_id(ant_itens, data_itens, "db-id")
        data_feedback = mesclar_por_id(ant_feedback, data_feedback, "db_id")
        report.append(
            f"  Mescla: histórico mantido ({len(ant_geral)} respostas já gravadas); "
            f"{n_rot} rótulo(s) de turma atualizado(s)."
        )
        # Só Pós-Med: aplicado DEPOIS da mescla, para limpar também o histórico já gravado.
        data_geral, data_itens, data_feedback, fora = filtrar_posmed(data_geral, data_itens, data_feedback)
        if fora:
            cursos = ", ".join(f"{n}x {c}" for c, n in sorted(fora.items()))
            report.append(f"  Filtro Pós-Med: {sum(fora.values())} resposta(s) removida(s): {cursos}.")
        data_feedback, protegidos = limpar_identificacao(data_feedback)
        if protegidos:
            report.append(f"  Identificação: {protegidos} comentário(s) com e-mail/CPF/telefone protegido(s).")
        data = {
            "DATA_GERAL": data_geral,
            "DATA_ITENS": data_itens,
            "DATA_FEEDBACK": data_feedback,
            "DATA_TURMAS": build_data_turmas(data_geral),
        }
        upsert_all(DATA_JS_PATH, data)

        # Engajamento (adesão) do datalake -- publicado por um script LOCAL,
        # fora deste repo público (automacao-dashboard/atualizar_engajamento.py,
        # ver [[engajamento_csat_pipeline]] na memória do projeto: a query cita
        # nome de tabela interno do datalake, não pode entrar aqui). Só lê o
        # JSON já agregado, nunca a query. Se o arquivo não existir (script
        # local não rodou ainda hoje, ex. PC desligado), não falha -- mantém o
        # DATA_ENGAJAMENTO que já estava, igual o checklist-captacao.
        engajamento_path = DADOS_FONTE_DIR / "engajamento_mensal.json"
        if engajamento_path.exists():
            engajamento_dados = json.loads(engajamento_path.read_text(encoding="utf-8"))
            engajamento_dados = _engajamento_novo_se_ligado(engajamento_dados, data_geral, report)
            upsert_engajamento(DATA_JS_PATH, engajamento_dados)
            n_mes = len(engajamento_dados.get("mensal", []))
            n_unid = len(engajamento_dados.get("por_unidade", []))
            n_hab = len(engajamento_dados.get("por_habilitacao", []))
            report.append(f"  Engajamento: {n_mes} mês(es), {n_unid} unidade(s), {n_hab} habilitação(ões) (de {engajamento_path.name}).")
        else:
            report.append("  Engajamento: engajamento_mensal.json não encontrado -- mantendo o que já estava.")

        cifrar_arquivo(DATA_JS_PATH, DATA_ENC_PATH, senha)
        upsert_last_update(INDEX_HTML_PATH, f"{datetime.now(FUSO_BR):%d/%m/%Y %H:%M}")
    except Exception:
        report.append("  FALHOU: erro ao processar/gravar os dados. Detalhes:")
        report.append(traceback.format_exc())
        _log(report)
        return 1

    report.append(
        f"  OK -- {len(data['DATA_GERAL'])} respostas · {len(data['DATA_ITENS'])} avaliações de item · "
        f"{len(data['DATA_FEEDBACK'])} comentários · {len(data['DATA_TURMAS'])} combinações turma/mês."
    )
    if melt_warnings:
        report.append("  Avisos (revisar manualmente):")
        for w in melt_warnings:
            report.append(f"    - {w}")

    report.append(
        "\nTudo certo. Próximos passos (revise antes de publicar):\n"
        "  git status\n"
        "  git add index.html data.enc\n"
        '  git commit -m "Atualiza dados do dashboard (CSAT por item)"\n'
        "  git push"
    )
    _log(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Traz de volta respostas antigas que saíram do data.enc, usando as versões dele guardadas no git.

    python pipeline/recuperar_historico.py            # só mostra o que achou
    python pipeline/recuperar_historico.py --gravar   # regrava o data.enc local

Pede a senha no terminal (ou usa CSAT_SENHA). Lê todas as versões, da mais nova para a mais antiga,
junta as respostas anteriores a `--antes-de` (padrão 2026) que faltam hoje e mostra quando sumiram.
Não faz commit nem push. Só imprime contagens, nunca dado de aluno.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from config import DATA_ENC_PATH, PROJECT_DIR
from filtro_posmed import eh_posmed
from identificacao import limpar_identificacao
from protecao import cifrar_arquivo, decifrar_texto, obter_senha
from render_index import read_const, upsert_all
from transform_csat import build_data_turmas


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=PROJECT_DIR, check=True, capture_output=True, encoding="utf-8").stdout


def ids_que_faltam(atual: list[dict], antiga: list[dict], antes_de: int) -> set[str]:
    """Respostas da versão antiga, anteriores a `antes_de` e da Pós-Med, que não estão na atual."""
    tem = {str(r.get("db-id")) for r in atual}
    return {
        str(r.get("db-id")) for r in antiga
        if (r.get("ano_resposta") or antes_de) < antes_de
        and eh_posmed(r.get("habilitacao")) and str(r.get("db-id")) not in tem
    }


def main(argv: list[str]) -> int:
    gravar = "--gravar" in argv
    antes_de = int(argv[argv.index("--antes-de") + 1]) if "--antes-de" in argv else 2026
    senha = obter_senha()

    with tempfile.TemporaryDirectory() as tmp:
        aberto = Path(tmp) / "data.js"

        def abrir(pacote: str) -> None:
            aberto.write_bytes(decifrar_texto(pacote, senha).encode("utf-8"))

        abrir(DATA_ENC_PATH.read_text(encoding="ascii"))
        texto_atual = aberto.read_bytes()
        atual = {n: read_const(aberto, n) for n in ("DATA_GERAL", "DATA_ITENS", "DATA_FEEDBACK")}

        versoes = _git("log", "--format=%h|%ad|%s", "--date=format:%d/%m/%Y %H:%M", "--", "data.enc").splitlines()
        # As respostas saem aos poucos (a janela do Indecx anda um dia por vez), então é preciso olhar
        # TODAS as versões. Para cada resposta vale a cópia da versão mais nova que ainda a tinha.
        voltam, itens_volta, com_volta = [], [], []
        achados: set[str] = set()
        sumicos: Counter = Counter()
        mais_nova = "versão local"
        print(f"Lendo {len(versoes)} versões do data.enc, pode demorar alguns minutos...")
        for n, linha in enumerate(versoes, 1):
            commit, quando = linha.split("|")[:2]
            if n % 25 == 0:
                print(f"  {n}/{len(versoes)}", flush=True)
            try:
                abrir(_git("show", f"{commit}:data.enc"))
            except Exception:  # senha antiga ou formato anterior à criptografia
                continue
            antiga = {nome: read_const(aberto, nome) for nome in atual}
            faltam = ids_que_faltam(atual["DATA_GERAL"], antiga["DATA_GERAL"], antes_de) - achados
            if faltam:
                achados |= faltam
                sumicos[mais_nova] += len(faltam)
                voltam += [r for r in antiga["DATA_GERAL"] if str(r.get("db-id")) in faltam]
                itens_volta += [r for r in antiga["DATA_ITENS"] if str(r.get("db-id")) in faltam]
                com_volta += [r for r in antiga["DATA_FEEDBACK"] if str(r.get("db_id")) in faltam]
            mais_nova = quando

        if not voltam:
            print(f"Nenhuma versão do data.enc tem respostas anteriores a {antes_de} que faltem hoje.")
            return 0
        print(f"Respostas a recuperar: {len(voltam)}")
        for mes, n in sorted(Counter(str(r.get("mes_label")) for r in voltam).items()):
            print(f"  {mes}: {n}")
        print("Quando sumiram (data da versão que já não tinha):")
        for quando, n in sumicos.items():
            print(f"  {quando}: {n}")
        if not gravar:
            print("Nada foi alterado. Para gravar, rode de novo com --gravar.")
            return 0

        geral = voltam + atual["DATA_GERAL"]
        itens = itens_volta + atual["DATA_ITENS"]
        comentarios, _ = limpar_identificacao(com_volta)
        aberto.write_bytes(texto_atual)
        upsert_all(aberto, {
            "DATA_GERAL": geral,
            "DATA_ITENS": itens,
            "DATA_FEEDBACK": comentarios + atual["DATA_FEEDBACK"],
            "DATA_TURMAS": build_data_turmas(geral),
        })
        cifrar_arquivo(aberto, DATA_ENC_PATH, senha)
        print(f"OK -- data.enc local regravado com {len(geral)} respostas. Revise antes do commit.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

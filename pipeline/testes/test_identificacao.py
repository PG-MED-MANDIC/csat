import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from identificacao import limpar_identificacao, limpar_nome  # noqa: E402


class TestIdentificacao(unittest.TestCase):
    def test_nome_normal_nao_muda(self):
        self.assertEqual(limpar_nome("Fulana de Teste"), "Fulana de Teste")

    def test_so_email_vira_comeco_cortado(self):
        self.assertEqual(limpar_nome("fulanodeteste@exemplo.com"), "fulano...")
        self.assertEqual(limpar_nome("ana@exemplo.com"), "a...")

    def test_nome_junto_do_email(self):
        self.assertEqual(limpar_nome("Fulana de Teste - fulana@exemplo.com"), "Fulana de Teste")

    def test_cpf_ou_telefone(self):
        self.assertEqual(limpar_nome("000.000.000-00"), "")
        self.assertEqual(limpar_nome("(11) 90000-0000"), "")
        self.assertEqual(limpar_nome("Fulana de Teste 11900000000"), "Fulana de Teste")

    def test_email_no_comentario_e_contagem(self):
        dados = [{"nome": "Fulana de Teste", "feedback": "fale em x@exemplo.com."},
                 {"nome": "", "feedback": "bom"}]
        saida, mudou = limpar_identificacao(dados)
        self.assertEqual(saida[0]["feedback"], "fale em [e-mail removido].")
        self.assertEqual(mudou, 1)


if __name__ == "__main__":
    unittest.main()

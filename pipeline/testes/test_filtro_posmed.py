"""Testes do filtro Pós-Med. Só dados FICTÍCIOS.

Rodar (de csat/pipeline): python -m unittest discover -s testes -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from filtro_posmed import eh_posmed, filtrar_posmed  # noqa: E402


class FiltroPosmed(unittest.TestCase):
    def test_aceita_variacoes_de_escrita(self):
        for nome in ("Dermatologia", "Psiquiatria ", "ENDOCRINOLOGIA CLINICA", "Dermatologia%20Cirúrgica"):
            self.assertTrue(eh_posmed(nome), nome)

    def test_recusa_odonto_e_lixo(self):
        for nome in ("Odontopediatria", "Harmonização Orofacial", "Endodontia", "1798", "", None):
            self.assertFalse(eh_posmed(nome), nome)

    def test_remove_resposta_itens_e_comentario(self):
        geral = [{"db-id": "a", "habilitacao": "Pediatria"}, {"db-id": "b", "habilitacao": "Ortodontia"}]
        itens = [{"db-id": "a"}, {"db-id": "b"}]
        feedback = [{"db_id": "a", "hab": "Pediatria"}, {"db_id": "b", "hab": "Ortodontia"}]
        g, i, f, fora = filtrar_posmed(geral, itens, feedback)
        self.assertEqual([r["db-id"] for r in g], ["a"])
        self.assertEqual([r["db-id"] for r in i], ["a"])
        self.assertEqual([r["db_id"] for r in f], ["a"])
        self.assertEqual(dict(fora), {"Ortodontia": 1})


if __name__ == "__main__":
    unittest.main()

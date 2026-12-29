import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import build_checker_cases as b  # noqa: E402
from common import attribution, scrub  # noqa: E402

TABLE = """| # | Tempo | Na tela | Narração (Antonio) |
| --- | --- | --- | --- |
| 1 | 0–3 s | **US$ 700 MILHÕES** | Setecentos milhões de dólares por uma fábrica. |
| 2 | 3–9 s | Robô na linha | A fábrica usa o robô na linha de montagem hoje. |
| 3 | 9–14 s | **Olimach** grande | Eu sou o Olimáqui, e agente bom deixa rastro. |
| 4 | 14–17 s | **Comente ZENITY e receba o link na DM** | Comenta ZENITY aqui embaixo que eu te mando o link na DM. |"""

QUOTED = """1. **0–3 s.** Tela: "US$ 500 MILHÕES".
   "Meio bilhão de dólares para a fábrica do futuro."
2. **3–9 s.** Tela: "Olimach".
   "Eu sou o Olimáqui, e agente bom acha a informação."
3. **9–12 s.** Tela: "Comente EXA e receba o link na DM".
   "Comenta EXA aqui embaixo que eu te mando o link na DM." """


def sb(text):
    return {"summary": "- Voz Antonio, velocidade normal.", "storyboard": text,
            "prompt": "Personagem: corpo redondo, tela laranja, armadura branco e azul."}


class Segments(unittest.TestCase):
    def test_table_narration_column(self):
        segs = b.narration_segments(TABLE)
        self.assertEqual(len(segs), 4)
        self.assertTrue(segs[0].text.startswith("Setecentos"))
        self.assertEqual(TABLE[segs[0].start:segs[0].end], segs[0].text)

    def test_quoted_lines(self):
        segs = b.narration_segments(QUOTED)
        self.assertTrue(any(s.text.startswith("Meio bilhão") for s in segs))


class Operators(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(1)

    def test_each_operator_changes_exactly_what_it_claims(self):
        for fmt in (TABLE, QUOTED):
            base = sb(fmt)
            for code, name, fn in b.OPERATORS:
                res = fn(base, self.rng)
                if res is None:
                    continue
                mutated, desc = res
                self.assertNotEqual(b.render(mutated), b.render(base), f"{name} did not change anything")
                self.assertTrue(desc)

    def test_spoken_name(self):
        m, _ = b.op_pronunciation(sb(TABLE), self.rng)
        self.assertIn("Eu sou o Olimach,", m["storyboard"])
        self.assertNotIn("Eu sou o Olimáqui", m["storyboard"])

    def test_screen_name(self):
        m, _ = b.op_screen_name(sb(QUOTED), self.rng)
        self.assertIn('Tela: "OLIMÁQUI"', m["storyboard"])

    def test_omission_keeps_the_table_shape(self):
        m, _ = b.op_omission(sb(TABLE), self.rng)
        self.assertNotIn("Eu sou o Olimáqui", m["storyboard"])
        self.assertEqual(len(m["storyboard"].splitlines()), len(TABLE.splitlines()))

    def test_character_stops_at_cell_boundary(self):
        base = sb(TABLE)
        base["prompt"] = "| Personagem | Olimach (robô redondo, tela laranja), idêntico |"
        m, _ = b.op_character(base, self.rng)
        self.assertTrue(m["prompt"].endswith("), idêntico |"))

    def test_not_applicable_returns_none(self):
        self.assertIsNone(b.op_cta(sb("sem chamada"), self.rng))


class Common(unittest.TestCase):
    def test_scrub(self):
        s = scrub("pasta /srv/data/x/videos/a e https://drive.google.com/drive/folders/abc, mail a@b.com")
        self.assertNotIn("/srv/", s)
        self.assertNotIn("drive.google", s)
        self.assertNotIn("a@b.com", s)

    def test_scrub_keeps_numbers(self):
        self.assertEqual(scrub("US$ 10,9 bi em 2026 e 1.170 por dia"), "US$ 10,9 bi em 2026 e 1.170 por dia")

    def test_attribution(self):
        self.assertEqual(attribution(["VERBATIM"]), "producer")
        self.assertEqual(attribution(["VERBATIM", "INPUT_TRUNCATED"]), "mixed")
        self.assertEqual(attribution(["INPUT_TRUNCATED"]), "pipeline")
        self.assertEqual(attribution(["RULE_CHANGE"]), "reviewer")


if __name__ == "__main__":
    unittest.main()

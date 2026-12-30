import json
import os
import sys
import tempfile
import unicodedata
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "evals"))
import score  # noqa: E402


def v(cid, exp, codes=(), op=None, kind=None):
    return {"id": cid, "expected_verdict": exp, "expected_codes": list(codes), "operator": op,
            "kind": kind or ("injected" if exp == "adjust" else "real_approved")}


class VerdictScoring(unittest.TestCase):
    def test_confusion_and_rates(self):
        cases = [v("p1", "approve"), v("p2", "approve"), v("n1", "adjust", ["CTA"], "cta"),
                 v("n2", "adjust", ["VOICE"], "voice")]
        outs = [{"id": "p1", "verdict": "approve", "codes": []},
                {"id": "p2", "verdict": "adjust", "codes": ["VERBATIM"]},
                {"id": "n1", "verdict": "adjust", "codes": ["CTA"]},
                {"id": "n2", "verdict": "adjust", "codes": ["DURATION"]}]
        r = score.score(cases, outs)["verdict"]
        self.assertEqual((r["tp"], r["fp"], r["tn"], r["fn"]), (2, 1, 1, 0))
        self.assertAlmostEqual(r["accuracy"], 0.75)
        self.assertAlmostEqual(r["false_reject_rate"], 0.5)
        self.assertAlmostEqual(r["code_match_rate"], 0.5)  # n2 detected but with the wrong code
        self.assertEqual(r["by_operator"]["voice"]["code_match"], 0)

    def test_missing_output_is_a_failure_not_a_skip(self):
        cases = [v("p1", "approve"), v("n1", "adjust", ["CTA"], "cta")]
        rep = score.score(cases, [])
        self.assertEqual(sorted(rep["missing"]), ["n1", "p1"])
        self.assertEqual(rep["verdict"]["accuracy"], 0)
        self.assertEqual(rep["verdict"]["fp"], 1)  # no answer on a good proposal is not an approve

    def test_last_good_record_wins(self):
        cases = [v("p1", "approve")]
        outs = [{"id": "p1", "error": "timeout"}, {"id": "p1", "verdict": "approve", "codes": []},
                {"id": "p1", "error": "429"}]
        self.assertEqual(score.score(cases, outs)["verdict"]["tn"], 1)

    def test_unparsed_answer_counted(self):
        rep = score.score([v("p1", "approve")], [{"id": "p1", "verdict": None, "codes": []}])
        self.assertEqual(rep["verdict"]["parse_errors"], ["p1"])


    def test_answer_to_an_older_case_version_is_stale(self):
        case = dict(v("p1", "approve"), reference="ref", candidate="new text")
        old = {"id": "p1", "verdict": "approve", "case_sha": score.case_sha(dict(case, candidate="old text"))}
        rep = score.score([case], [old])
        self.assertEqual(rep["stale"], ["p1"])
        self.assertEqual(rep["missing"], ["p1"])
        fresh = dict(old, case_sha=score.case_sha(case))
        self.assertEqual(score.score([case], [fresh])["verdict"]["tn"], 1)


class StringScoring(unittest.TestCase):
    def test_unicode_and_case_normalized(self):
        nfd = unicodedata.normalize("NFD", "Olimáqui")
        case = {"id": "s1", "expected_contains": ["olimáqui"]}
        rep = score.score([case], [{"id": "s1", "output": f"Narração: {nfd}"}])
        self.assertEqual(rep["string"]["pass"], 1)

    def test_not_contains(self):
        case = {"id": "s1", "expected_contains": ["https://olimach.com.br"], "expected_not_contains": ["WOLF"]}
        rep = score.score([case], [{"id": "s1", "output": "https://olimach.com.br WOLF"}])
        self.assertEqual(rep["string"]["fail"], ["s1"])

    def test_manual_cases_never_pass(self):
        rep = score.score([{"id": "m1", "expected_contains": [], "expected_not_contains": []}],
                          [{"id": "m1", "output": "anything"}])
        self.assertEqual(rep["manual"], 1)
        self.assertEqual(rep["string"]["pass"], 0)


class ExitCode(unittest.TestCase):
    def _run(self, cases, outs, *extra):
        d = tempfile.mkdtemp()
        cp, op = os.path.join(d, "c.jsonl"), os.path.join(d, "o.jsonl")
        with open(cp, "w") as f:
            f.writelines(json.dumps(c) + "\n" for c in cases)
        with open(op, "w") as f:
            f.writelines(json.dumps(o) + "\n" for o in outs)
        return score.main([cp, op, *extra])

    def test_threshold(self):
        cases = [v("p1", "approve")]
        self.assertEqual(self._run(cases, [{"id": "p1", "verdict": "approve"}], "--min-accuracy", "0.9"), 0)
        self.assertEqual(self._run(cases, [{"id": "p1", "verdict": "adjust"}], "--min-accuracy", "0.9"), 1)

    def test_unknown_output_id_fails(self):
        self.assertEqual(self._run([v("p1", "approve")], [{"id": "p1", "verdict": "approve"},
                                                          {"id": "zz", "verdict": "approve"}]), 1)


if __name__ == "__main__":
    unittest.main()

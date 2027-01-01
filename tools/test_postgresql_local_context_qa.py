# Dosya Yolu: REPO_ROOT/tools/test_postgresql_local_context_qa.py
# Amac: Acik yerel model QA soru ve cevap kontrolu regresyonu.
# Modul - Python Test | BURAK DEV STANDARD
import unittest

from services.web_workspace_chat import _validate_turn
from tools.postgresql_local_context_qa import QUESTION, GENERATION, context_turn, exact_codeword


class ContextQaTurnTests(unittest.TestCase):
    def test_explicit_extraction_without_answer_in_question(self):
        first = context_turn("a"*32,"smollm2:135m")
        self.assertIn("CODEWORD IS ____",QUESTION)
        self.assertNotIn("lantern",QUESTION.lower())
        self.assertEqual(first["messages"],[{"role":"user","content":QUESTION}])
        self.assertEqual(first["generation_options"],{"temperature":0,"num_predict":128})
        self.assertNotIn("knowledge_selection",first)
        _validate_turn(first,"smollm2:135m",allow_reason=True)
        changed={**first,"generation_options":{"temperature":.8,"num_predict":128}}
        self.assertNotEqual(_validate_turn(first,"smollm2:135m",allow_reason=True)[2],
                            _validate_turn(changed,"smollm2:135m",allow_reason=True)[2])
        first["generation_options"]["temperature"]=1
        self.assertEqual(GENERATION["temperature"],0)

    def test_codeword_assertion_not_relaxed(self):
        for value in (None,"","unknown","lanternfish","LANTERNISH","codeword"):
            with self.subTest(value=value):
                self.assertFalse(exact_codeword(value))
        for value in ("LANTERN","Lantern.","The word is lantern."):
            self.assertTrue(exact_codeword(value))


if __name__=="__main__":
    unittest.main()

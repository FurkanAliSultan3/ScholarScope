import unittest
from types import SimpleNamespace

from agent.agent import _finish_result


class FinishResultCitationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.source_one = {"ref": "S1", "paper_title": "Paper one"}
        self.source_two = {"ref": "S2", "paper_title": "Paper two"}
        self.context = SimpleNamespace(
            sources={"S1": self.source_one, "S2": self.source_two}
        )

    def test_full_width_citation_attaches_its_source(self) -> None:
        result = _finish_result(
            self.context,
            "The paper reports this result 【S1】.",
            [],
            None,
        )

        self.assertEqual(result.sources, [self.source_one])

    def test_ascii_and_structured_citations_are_normalized(self) -> None:
        result = _finish_result(
            self.context,
            "A result is reported [S1].",
            [],
            {"evidence": "【S2】"},
        )

        self.assertEqual(result.sources, [self.source_one, self.source_two])


if __name__ == "__main__":
    unittest.main()

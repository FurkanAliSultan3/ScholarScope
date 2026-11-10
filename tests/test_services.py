import unittest
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.services import (
    GeminiAnswerError,
    answer_evidence,
    compare_papers_with_evidence,
    deduplicate_papers,
    evaluate_theory_with_evidence,
    make_chunks,
    retrieve,
    search_openalex,
    search_scholarly_sources,
    search_semantic_scholar,
    classify_theory,
)


class ServiceTests(unittest.TestCase):
    def test_chunks_keep_page_metadata(self):
        chunks = make_chunks([{"page": 2, "text": "research " * 50}])
        self.assertTrue(chunks)
        self.assertTrue(all(c["page"] == 2 for c in chunks))

    def test_retrieval_returns_relevant_chunk(self):
        chunks = [
            {"page": 1, "text": "Agricultural disease detection uses convolutional neural networks."},
            {"page": 2, "text": "A weather station records rainfall and temperature."},
        ]
        results = retrieve("convolutional neural networks for disease detection", chunks)
        self.assertTrue(results)
        self.assertEqual(results[0]["page"], 1)

    def test_theory_without_evidence_is_not_supported(self):
        result = classify_theory("A new model improves accuracy", [])
        self.assertEqual(result, "NOT TESTABLE FROM CURRENT PAPERS")

    def test_answer_without_retrieved_evidence_abstains_without_calling_gemini(self):
        with patch("app.services.requests.post") as post:
            answer = answer_evidence("What is the result?", [])

        self.assertTrue(answer["insufficient_evidence"])
        self.assertEqual(answer["claims"], [])
        post.assert_not_called()

    @patch.dict("os.environ", {"GEMINI_API_KEY": ""})
    @patch("app.services.requests.post")
    def test_answer_uses_only_valid_retrieved_citation_ids(self, post):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "claims": [{
                                "text": "The paper evaluates a convolutional network.",
                                "evidence_ids": ["chunk-4", "invented-id"],
                            }],
                            "insufficient_evidence": False,
                            "reason": "",
                        })
                    }]
                }
            }]
        }
        post.return_value = response
        evidence = [{
            "citation_id": "chunk-4",
            "page": 2,
            "text": "The paper evaluates a convolutional network.",
        }]

        answer = answer_evidence("What method is evaluated?", evidence, api_key="test-key")

        self.assertEqual(answer["claims"], [{
            "text": "The paper evaluates a convolutional network.",
            "evidence_ids": ["chunk-4"],
        }])
        request = post.call_args.kwargs
        self.assertEqual(request["headers"]["x-goog-api-key"], "test-key")
        self.assertIn("chunk-4", request["json"]["contents"][0]["parts"][0]["text"])

    def test_answer_without_valid_citation_abstains(self):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "claims": [{
                                "text": "Unsupported claim.",
                                "evidence_ids": ["made-up-id"],
                            }],
                            "insufficient_evidence": False,
                            "reason": "",
                        })
                    }]
                }
            }]
        }
        with patch("app.services.requests.post", return_value=response):
            answer = answer_evidence(
                "What does this paper say?",
                [{"citation_id": "chunk-1", "text": "Retrieved passage."}],
                api_key="test-key",
            )

        self.assertTrue(answer["insufficient_evidence"])
        self.assertEqual(answer["claims"], [])

    def test_missing_gemini_key_is_explicit(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            with self.assertRaisesRegex(GeminiAnswerError, "GEMINI_API_KEY"):
                answer_evidence("Question", [{"text": "Evidence."}])

    def test_gemini_rate_limit_is_reported_without_raw_response(self):
        response = Mock()
        response.ok = False
        response.status_code = 429
        with patch("app.services.requests.post", return_value=response):
            with self.assertRaisesRegex(GeminiAnswerError, "rate limit"):
                answer_evidence(
                    "Question",
                    [{"citation_id": "chunk-1", "text": "Evidence."}],
                    api_key="test-key",
                )

    def test_comparison_discards_citation_from_another_paper(self):
        papers = [
            SimpleNamespace(id=1, title="Paper A", year="2024"),
            SimpleNamespace(id=2, title="Paper B", year="2023"),
        ]
        chunks = [
            SimpleNamespace(
                id=11, paper_id=1, page=2, section="Methods",
                text="The study uses a CNN model and evaluates accuracy on an image dataset.",
            ),
            SimpleNamespace(
                id=22, paper_id=2, page=4, section="Results",
                text="The study reports precision and recall on a separate clinical dataset.",
            ),
        ]
        fields = {
            field: {"value": "Not found in the retrieved evidence.", "evidence_ids": []}
            for field in ("method", "dataset", "metrics", "findings", "limitations")
        }
        fields["method"] = {"value": "CNN model", "evidence_ids": ["chunk-11", "chunk-22"]}
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "papers": [
                                {"paper_id": "1", "fields": fields},
                                {"paper_id": "2", "fields": {
                                    field: {"value": "Not found in the retrieved evidence.", "evidence_ids": []}
                                    for field in fields
                                }},
                            ]
                        })
                    }]
                }
            }]
        }
        with patch("app.services.requests.post", return_value=response):
            comparison = compare_papers_with_evidence(papers, chunks, api_key="test-key")

        self.assertEqual(comparison[0]["fields"]["method"]["evidence_ids"], ["chunk-11"])
        self.assertEqual(comparison[1]["fields"]["method"]["value"], "Not found in the retrieved evidence.")

    def test_comparison_without_any_indexed_evidence_does_not_call_gemini(self):
        paper = SimpleNamespace(id=1, title="Paper", year="2024")
        with patch("app.services.requests.post") as post:
            comparison = compare_papers_with_evidence([paper], [], api_key="test-key")

        self.assertEqual(comparison[0]["fields"]["method"]["evidence_ids"], [])
        self.assertIn("Not found", comparison[0]["fields"]["method"]["value"])
        post.assert_not_called()

    def test_theory_assessment_keeps_only_valid_evidence_ids(self):
        response = Mock()
        response.ok = True
        response.json.return_value = {
            "candidates": [{
                "content": {
                    "parts": [{
                        "text": json.dumps({
                            "summary": "Evidence is mixed and limited.",
                            "supporting_evidence": [{
                                "text": "The results align with one part of the theory.",
                                "evidence_ids": ["chunk-1", "made-up"],
                            }],
                            "contradicting_evidence": [],
                            "unknowns": ["Different datasets were used."],
                            "insufficient_evidence": False,
                        })
                    }]
                }
            }]
        }
        with patch("app.services.requests.post", return_value=response):
            assessment = evaluate_theory_with_evidence(
                "The proposed theory",
                [{"citation_id": "chunk-1", "page": 1, "text": "Supporting passage."}],
                api_key="test-key",
            )

        self.assertEqual(
            assessment["supporting_evidence"][0]["evidence_ids"],
            ["chunk-1"],
        )
        self.assertEqual(assessment["unknowns"], ["Different datasets were used."])

    def test_theory_without_evidence_abstains_without_gemini(self):
        with patch("app.services.requests.post") as post:
            assessment = evaluate_theory_with_evidence("Theory", [])

        self.assertTrue(assessment["insufficient_evidence"])
        post.assert_not_called()

    @patch("app.services.requests.get")
    def test_openalex_normalizes_result_metadata(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": "https://openalex.org/W1",
                "display_name": "A paper",
                "publication_year": 2024,
                "primary_location": {"source": {"display_name": "Test Journal"}},
                "authorships": [{"author": {"display_name": "A. Author"}}],
                "doi": "https://doi.org/10.1000/test",
                "abstract_inverted_index": {"Evidence": [1], "Research": [0]},
            }]
        }
        get.return_value = response

        papers = search_openalex("research", 2020, 2025)

        self.assertEqual(papers[0]["source"], "OpenAlex")
        self.assertEqual(papers[0]["abstract"], "Research Evidence")
        self.assertEqual(papers[0]["authors"], "A. Author")
        self.assertEqual(get.call_args.kwargs["params"]["filter"], "from_publication_date:2020-01-01,to_publication_date:2025-12-31")

    @patch("app.services.requests.get")
    def test_semantic_scholar_normalizes_result_metadata(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "data": [{
                "paperId": "paper-1",
                "title": "A paper",
                "year": 2022,
                "venue": "A Conference",
                "authors": [{"name": "B. Author"}],
                "abstract": "An abstract",
                "externalIds": {"DOI": "10.1000/paper"},
                "openAccessPdf": {"url": "https://example.test/paper.pdf"},
                "url": "https://www.semanticscholar.org/paper/paper-1",
            }]
        }
        get.return_value = response

        papers = search_semantic_scholar("research", 2020, 2024, api_key="test-key")

        self.assertEqual(papers[0]["source"], "Semantic Scholar")
        self.assertEqual(papers[0]["doi"], "10.1000/paper")
        self.assertEqual(get.call_args.kwargs["headers"]["x-api-key"], "test-key")
        self.assertEqual(get.call_args.kwargs["params"]["year"], "2020-2024")
        self.assertEqual(get.call_args.kwargs["params"]["offset"], 0)

    def test_search_deduplicates_by_doi_and_normalized_title_year(self):
        papers = [
            {"title": "Same paper", "year": "2024", "doi": "https://doi.org/10.1000/A", "source": "OpenAlex"},
            {"title": "Same paper", "year": "2024", "doi": "10.1000/a", "source": "Semantic Scholar"},
            {"title": "A different paper", "year": "2023", "doi": "", "source": "OpenAlex"},
            {"title": "A DIFFERENT paper!", "year": "2023", "doi": "", "source": "Semantic Scholar"},
        ]
        unique = deduplicate_papers(papers)

        self.assertEqual(len(unique), 2)
        self.assertEqual(unique[0]["source"], "OpenAlex")

    def test_paper_identity_handles_missing_doi_using_title_and_year(self):
        from app.services import same_paper

        self.assertTrue(same_paper(
            {"title": "A research paper!", "year": "2024", "doi": ""},
            {"title": "A Research Paper", "year": "2024", "doi": ""},
        ))
        self.assertFalse(same_paper(
            {"title": "A research paper", "year": "2024", "doi": ""},
            {"title": "A research paper", "year": "2023", "doi": ""},
        ))

    @patch("app.services.search_semantic_scholar", return_value=[
        {"title": "Paper", "year": "2024", "doi": "10.1000/x", "external_id": "s1", "source": "Semantic Scholar"}
    ])
    @patch("app.services.search_openalex", side_effect=__import__("requests").RequestException())
    def test_multi_source_search_returns_partial_success_and_safe_error(self, openalex, semantic):
        results, errors, succeeded = search_scholarly_sources(
            "research",
            ["OpenAlex", "Semantic Scholar"],
        )

        self.assertEqual(len(results), 1)
        self.assertEqual(succeeded, ["Semantic Scholar"])
        self.assertEqual(errors, ["OpenAlex: search service is temporarily unavailable"])

    @patch("app.services.requests.get")
    def test_semantic_scholar_pagination_is_forwarded(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"data": []}
        get.return_value = response

        search_semantic_scholar("research", per_page=20, page=3)

        self.assertEqual(get.call_args.kwargs["params"]["offset"], 40)


if __name__ == "__main__":
    unittest.main()

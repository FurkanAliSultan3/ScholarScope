import unittest

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, Paper, Project, SearchHistory


class ResearchWorkspaceDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(self.engine)
        self.session = sessionmaker(bind=self.engine)()

    def tearDown(self):
        self.session.close()
        self.engine.dispose()

    def test_search_history_is_scoped_to_owner_and_project(self):
        project = Project(owner_id="user-1", name="My research")
        self.session.add(project)
        self.session.flush()
        history = SearchHistory(
            owner_id="user-1",
            project_id=project.id,
            query="transformer research",
            year_from=2020,
            year_to=2025,
            page=2,
            sources='["OpenAlex"]',
            result_count=20,
        )
        self.session.add(history)
        self.session.commit()

        stored = self.session.scalars(
            select(SearchHistory).where(
                SearchHistory.owner_id == "user-1",
                SearchHistory.project_id == project.id,
            )
        ).one()
        self.assertEqual(stored.query, "transformer research")
        self.assertEqual(stored.page, 2)

    def test_paper_library_has_tags_and_notes_fields(self):
        columns = {column["name"] for column in inspect(self.engine).get_columns("papers")}
        self.assertTrue({"tags", "notes"}.issubset(columns))


if __name__ == "__main__":
    unittest.main()

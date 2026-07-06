import os
import sys
import uuid
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Setup import path for test execution
sys.path.append(os.path.abspath(os.path.dirname(__file__)))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "interview-analysis-agent")))

from main import app, get_db, UPLOAD_DIR
from database import Base
from models import Project, Interview, InterviewChunk, Transcript, Extraction, Quote, Theme, Embedding
from tasks import process_interview_task
from celery_app import celery_app

# Use an in-memory SQLite database for testing
SQLALCHEMY_DATABASE_URL = "sqlite://"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# In SQLite, pgvector is not available, so we mock or dynamically alter the schema for SQLite
# Since SQLite does not have Vector type, we can map Vector to Text or mock it
from sqlalchemy.types import UserDefinedType
class MockVector(UserDefinedType):
    def get_col_spec(self, **kw):
        return "TEXT"

import pgvector.sqlalchemy
pgvector.sqlalchemy.Vector = MockVector

# Re-create tables in the SQLite test database
Base.metadata.create_all(bind=engine)

import tasks
tasks.SessionLocal = TestingSessionLocal


def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_teardown():
    # Setup: Ensure tables are clean
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Eager mode for Celery tasks
    celery_app.conf.update(task_always_eager=True)
    yield
    # Teardown: clean up uploaded test files
    if os.path.exists(UPLOAD_DIR):
        for f in os.listdir(UPLOAD_DIR):
            os.remove(os.path.join(UPLOAD_DIR, f))

def test_upload_file():
    # Test file upload route
    file_content = b"Mock interview audio bytes"
    response = client.post(
        "/api/upload",
        files={"file": ("test_search_interview.wav", file_content, "audio/wav")}
    )
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["filename"] == "test_search_interview.wav"
    assert data["status"] == "completed"  # Completed because Celery was run in eager mode!

    # Verify database entry
    db = TestingSessionLocal()
    interview = db.query(Interview).filter(Interview.id == uuid.UUID(data["id"])).first()
    assert interview is not None
    assert interview.filename == "test_search_interview.wav"
    assert interview.status == "completed"
    assert "search" in interview.transcript.lower()
    
    # Verify chunks are created
    chunks = db.query(InterviewChunk).filter(InterviewChunk.interview_id == interview.id).all()
    assert len(chunks) > 0
    db.close()

def test_list_interviews():
    # Insert a mock project and interview
    db = TestingSessionLocal()
    project = Project(id=uuid.uuid4(), name="Billing Project")
    db.add(project)
    db.commit()

    db_interview = Interview(
        id=uuid.uuid4(),
        project_id=project.id,
        filename="billing_interview.mp3",
        file_path="mock_path",
        status="completed",
        summary="Test billing summary"
    )
    db.add(db_interview)
    db.commit()
    db.close()

    response = client.get("/api/interviews")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["filename"] == "billing_interview.mp3"
    assert data[0]["summary"] == "Test billing summary"

def test_get_interview_detail():
    # Insert a mock project and interview
    db = TestingSessionLocal()
    project = Project(id=uuid.uuid4(), name="Billing Project")
    db.add(project)
    db.commit()

    interview_uuid = uuid.uuid4()
    db_interview = Interview(
        id=interview_uuid,
        project_id=project.id,
        filename="billing_interview.mp3",
        file_path="mock_path",
        status="completed",
        transcript="Interviewer: Hello. User: Billing issue.",
        summary="Test billing summary",
        key_takeaways={"items": ["Takeaway 1", "Takeaway 2"]}
    )
    db.add(db_interview)
    db.commit()
    db.close()

    response = client.get(f"/api/interviews/{str(interview_uuid)}")
    assert response.status_code == 200
    data = response.json()
    assert data["filename"] == "billing_interview.mp3"
    assert data["transcript"] == "Interviewer: Hello. User: Billing issue."
    assert "Takeaway 1" in data["key_takeaways"]

def test_search_chunks_mocked():
    # In SQLite, raw pgvector Cosine distance operators `<=>` fail. We mock db.execute for search.
    # Put a mock project and interview in database
    db = TestingSessionLocal()
    project = Project(id=uuid.uuid4(), name="General Project")
    db.add(project)
    db.commit()

    db_interview = Interview(
        id=uuid.uuid4(),
        project_id=project.id,
        filename="general_feedback.wav",
        file_path="mock_path",
        status="completed"
    )
    db.add(db_interview)
    db.commit()
    db.close()

    # We patch SQL execution in Search
    from unittest.mock import MagicMock
    original_get_db = app.dependency_overrides[get_db]
    
    def override_get_db_with_mock():
        db = TestingSessionLocal()
        # Mock the execute method on connection/session
        mock_result = [
            ("Interviewer: Hello. User: Platforms is intuitive.", 0, "general_feedback.wav", "uuid-search", 0.05)
        ]
        db.execute = MagicMock(return_value=MagicMock(fetchall=lambda: mock_result))
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db_with_mock

    response = client.post("/api/search", json={"query": "intuitive", "limit": 2})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"
    assert len(data["results"]) == 1
    assert data["results"][0]["filename"] == "general_feedback.wav"
    assert "intuitive" in data["results"][0]["text"]

    # Restore default get_db override
    app.dependency_overrides[get_db] = original_get_db

def test_chat_with_agent_mocked():
    # Mock the ADK Runner response to avoid calling external models
    from unittest.mock import AsyncMock
    from google.adk.events import Event

    mock_event_1 = Event(author="system", message="Starting process")
    mock_event_2 = Event(author="root_agent", message="This is a mock analysis of your interviews.")
    
    async def mock_run_async(*args, **kwargs):
        yield mock_event_1
        yield mock_event_2

    # Patch runner.run_async
    from main import runner
    runner.run_async = mock_run_async

    response = client.post("/api/chat", json={"message": "Analyze search pain points", "session_id": "session-test"})
    assert response.status_code == 200
    data = response.json()
    assert "mock analysis" in data["response"]

def test_create_project():
    response = client.post("/api/projects", json={"name": "New Project", "description": "New project desc"})
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["name"] == "New Project"
    assert data["description"] == "New project desc"

def test_upload_interview_to_project():
    # 1. Create project
    res_proj = client.post("/api/projects", json={"name": "Upload Project"})
    assert res_proj.status_code == 200
    proj_data = res_proj.json()
    proj_id = proj_data["id"]

    # 2. Upload file to that project
    file_content = b"Mock interview search data bytes"
    response = client.post(
        f"/api/projects/{proj_id}/interviews",
        files={"file": ("test_search_file.wav", file_content, "audio/wav")}
    )
    assert response.status_code == 200
    data = response.json()
    assert "id" in data
    assert data["filename"] == "test_search_file.wav"
    assert data["status"] == "completed"

    # 3. Check that it is linked to the project in database
    db = TestingSessionLocal()
    interview = db.query(Interview).filter(Interview.id == uuid.UUID(data["id"])).first()
    assert interview is not None
    assert str(interview.project_id) == proj_id

    # Verify transcripts and extractions are populated
    transcript_record = db.query(Transcript).filter(Transcript.interview_id == interview.id).first()
    assert transcript_record is not None
    assert "search" in transcript_record.text.lower()

    extraction_records = db.query(Extraction).filter(Extraction.interview_id == interview.id).all()
    assert len(extraction_records) > 0
    categories = [e.category for e in extraction_records]
    assert "summary" in categories
    assert "key_takeaway" in categories

    quotes = db.query(Quote).filter(Quote.interview_id == interview.id).all()
    assert len(quotes) > 0

    embeddings = db.query(Embedding).filter(Embedding.interview_id == interview.id).all()
    assert len(embeddings) > 0

    db.close()

def test_get_interview_extractions():
    db = TestingSessionLocal()
    project = Project(id=uuid.uuid4(), name="Extraction Project")
    db.add(project)
    db.commit()

    interview_uuid = uuid.uuid4()
    db_interview = Interview(
        id=interview_uuid,
        project_id=project.id,
        filename="billing_interview.mp3",
        file_path="mock_path",
        status="completed"
    )
    db.add(db_interview)
    db.commit()

    extraction_1 = Extraction(
        id=uuid.uuid4(),
        interview_id=interview_uuid,
        category="summary",
        content="Billing overview summary text"
    )
    extraction_2 = Extraction(
        id=uuid.uuid4(),
        interview_id=interview_uuid,
        category="key_takeaway",
        content="User had billing issue"
    )
    db.add(extraction_1)
    db.add(extraction_2)
    db.commit()
    db.close()

    response = client.get(f"/api/interviews/{str(interview_uuid)}/extractions")
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 2
    categories = [item["category"] for item in data]
    assert "summary" in categories
    assert "key_takeaway" in categories

def test_delete_interview():
    db = TestingSessionLocal()
    project = Project(id=uuid.uuid4(), name="Delete Project")
    db.add(project)
    db.commit()

    interview_uuid = uuid.uuid4()
    dummy_file_path = os.path.join(UPLOAD_DIR, f"{str(interview_uuid)}.mp3")
    with open(dummy_file_path, "wb") as f:
        f.write(b"dummy audio data")

    db_interview = Interview(
        id=interview_uuid,
        project_id=project.id,
        filename="to_delete.mp3",
        file_path=dummy_file_path,
        status="completed"
    )
    db.add(db_interview)
    db.commit()

    extraction = Extraction(
        id=uuid.uuid4(),
        interview_id=interview_uuid,
        category="summary",
        content="Dummy summary"
    )
    db.add(extraction)
    db.commit()
    db.close()

    assert os.path.exists(dummy_file_path)

    response = client.delete(f"/api/interviews/{str(interview_uuid)}")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "success"

    assert not os.path.exists(dummy_file_path)

    db = TestingSessionLocal()
    assert db.query(Interview).filter(Interview.id == interview_uuid).first() is None
    assert db.query(Extraction).filter(Extraction.interview_id == interview_uuid).first() is None
    db.close()

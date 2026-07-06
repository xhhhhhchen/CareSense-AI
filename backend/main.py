import os
import sys
# pyrefly: ignore [missing-import]
from fastapi import FastAPI, UploadFile, File, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import List, Optional
import uuid

# Set up import path to include interview-analysis-agent
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "interview-analysis-agent")))

from database import engine, Base, get_db
from models import Project, Interview, InterviewChunk, Transcript, Extraction, Quote, Theme, Embedding
from tasks import process_interview_task, get_ollama_embedding
from app.agent import root_agent, app as adk_app
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.artifacts import InMemoryArtifactService
from google.genai import types as genai_types

# Create database tables (useful for development)
if "pytest" not in sys.modules:
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    Base.metadata.create_all(bind=engine)

# Initialize uploads directory
UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title="Interview Analysis Backend")

# Enable CORS for Next.js frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins in development
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize the ADK Agent Runner
runner = Runner(
    app=adk_app,
    session_service=InMemorySessionService(),
    artifact_service=InMemoryArtifactService(),
    auto_create_session=True,
)

# Pydantic schemas
class ProjectCreate(BaseModel):
    name: str
    description: Optional[str] = None

class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default_session"

class SearchRequest(BaseModel):
    query: str
    limit: Optional[int] = 3


@app.post("/api/projects")
def create_project(project: ProjectCreate, db: Session = Depends(get_db)):
    db_project = Project(
        id=uuid.uuid4(),
        name=project.name,
        description=project.description
    )
    db.add(db_project)
    db.commit()
    db.refresh(db_project)
    return db_project


async def process_upload(project_id: uuid.UUID, file: UploadFile, db: Session):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    file_uuid = uuid.uuid4()
    file_id = str(file_uuid)
    ext = os.path.splitext(file.filename)[1]
    saved_filename = f"{file_id}{ext}"
    file_path = os.path.join(UPLOAD_DIR, saved_filename)

    try:
        # Save file to local storage
        with open(file_path, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        # Save to database
        db_interview = Interview(
            id=file_uuid,
            project_id=project_id,
            filename=file.filename,
            file_path=file_path,
            status="pending"
        )

        db.add(db_interview)
        db.commit()
        db.refresh(db_interview)

        # Trigger background Celery worker task
        process_interview_task.delay(str(db_interview.id))
        db.refresh(db_interview)

        return {
            "id": db_interview.id,
            "filename": db_interview.filename,
            "status": db_interview.status,
            "message": "File uploaded and processing started successfully"
        }
    except Exception as e:
        if os.path.exists(file_path):
            os.remove(file_path)
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")


@app.post("/api/projects/{project_id}/interviews")
async def upload_interview(project_id: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    project = db.query(Project).filter(Project.id == uuid.UUID(project_id)).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    return await process_upload(project.id, file, db)


# Handles file uploads, stores metadata in the database, and schedules a Celery background task to process the interview.
@app.post("/api/upload")
async def upload_file(file: UploadFile = File(...), db: Session = Depends(get_db)):
    # Find or create a default project
    default_project = db.query(Project).filter(Project.name == "Default Project").first()
    if not default_project:
        default_project = Project(
            id=uuid.uuid4(),
            name="Default Project",
            description="Automatically created default project"
        )
        db.add(default_project)
        db.commit()
        db.refresh(default_project)
    return await process_upload(default_project.id, file, db)


@app.get("/api/interviews/{interview_id}/extractions")
def get_interview_extractions(interview_id: str, db: Session = Depends(get_db)):
    interview = db.query(Interview).filter(Interview.id == uuid.UUID(interview_id)).first()
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")
    extractions = db.query(Extraction).filter(Extraction.interview_id == interview.id).all()
    return [
        {
            "id": str(e.id),
            "interview_id": str(e.interview_id),
            "category": e.category,
            "content": e.content,
            "created_at": e.created_at
        } for e in extractions
    ]


# Standard CRUD and status-check endpoints to list interviews and fetch transcripts, summaries, or key takeaways.
@app.get("/api/jobs/{job_id}")
def get_job_status(job_id: str, db: Session = Depends(get_db)):
    interview = db.query(Interview).filter(Interview.id == uuid.UUID(job_id)).first()
    if not interview:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "id": interview.id,
        "filename": interview.filename,
        "status": interview.status,
        "summary": interview.summary,
        "key_takeaways": interview.key_takeaways
    }

@app.get("/api/interviews")
def list_interviews(db: Session = Depends(get_db)):
    interviews = db.query(Interview).order_by(Interview.created_at.desc()).all()
    return [
        {
            "id": i.id,
            "filename": i.filename,
            "status": i.status,
            "summary": i.summary,
            "created_at": i.created_at
        } for i in interviews
    ]

@app.get("/api/interviews/{interview_id}")
def get_interview_detail(interview_id: str, db: Session = Depends(get_db)):
    interview = db.query(Interview).filter(Interview.id == uuid.UUID(interview_id)).first()
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found")
    return {
        "id": interview.id,
        "filename": interview.filename,
        "status": interview.status,
        "transcript": interview.transcript,
        "summary": interview.summary,
        "key_takeaways": interview.key_takeaways.get("items", []) if interview.key_takeaways else [],
        "created_at": interview.created_at
    }


@app.delete("/api/interviews/{interview_id}")
def delete_interview(interview_id: str, db: Session = Depends(get_db)):
    try:
        interview = db.query(Interview).filter(Interview.id == uuid.UUID(interview_id)).first()
        if not interview:
            raise HTTPException(status_code=404, detail="Interview not found")
        
        # Delete the physical file if it exists
        if interview.file_path and os.path.exists(interview.file_path):
            try:
                os.remove(interview.file_path)
            except Exception as e:
                print(f"Failed to delete file {interview.file_path}: {e}")
                
        db.delete(interview)
        db.commit()
        return {"status": "success", "message": "Interview deleted successfully"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))


#  Performs semantic search using PostgreSQL's pgvector extension to run cosine distance queries across interview chunks.
@app.post("/api/search")
def search_chunks(request: SearchRequest, db: Session = Depends(get_db)):
    """Backend endpoint for semantic vector search across all chunks."""
    try:
        query_vector = get_ollama_embedding(request.query)
        # Cosine distance search using pgvector
        sql = text("""
            SELECT ic.text, ic.chunk_index, i.filename, i.id,
                   (ic.embedding <=> :embedding) as distance
            FROM interview_chunks ic
            JOIN interviews i ON ic.interview_id = i.id
            ORDER BY distance ASC
            LIMIT :limit
        """)
        results = db.execute(sql, {"embedding": str(query_vector), "limit": request.limit}).fetchall()
        
        matches = []
        for r in results:
            matches.append({
                "text": r[0],
                "chunk_index": r[1],
                "filename": r[2],
                "interview_id": str(r[3]),
                "score": 1.0 - float(r[4]) if r[4] is not None else 0.0 # convert distance to similarity score
            })
        return {"status": "success", "results": matches}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Connects and proxies incoming user chat messages directly to the Google Agent Development Kit (ADK) 2.0 Interview Agent (configured under the interview-analysis-agent directory).
@app.post("/api/chat")
async def chat_with_agent(request: ChatRequest):
    """Proxy conversation thread to the ADK 2.0 Interview Agent."""
    try:
        events = []
        user_message = genai_types.Content(
            role="user",
            parts=[genai_types.Part(text=request.message)]
        )
        async for event in runner.run_async(
            user_id="user",
            session_id=request.session_id or "default_session",
            new_message=user_message
        ):
            events.append(event)

        response_text = ""
        # Inspect events to extract the root agent's response content
        for event in events:
            if event.author == "root_agent" and event.content:
                if event.content.parts and event.content.parts[0].text:
                    response_text = event.content.parts[0].text
                else:
                    response_text = str(event.content)

        # Fallback if no specific content event is found
        if not response_text and events:
            last_event = events[-1]
            if last_event.content and last_event.content.parts and last_event.content.parts[0].text:
                response_text = last_event.content.parts[0].text
            else:
                response_text = str(last_event.content or "Processed successfully.")

        return {"response": response_text}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Agent runtime error: {str(e)}")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

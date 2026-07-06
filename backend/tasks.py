import time
import random
import hashlib
import uuid
import os
from google.cloud import speech
from celery import Celery
from database import SessionLocal
from models import Interview, InterviewChunk, Transcript, Extraction, Quote, Theme, Embedding
from celery_app import celery_app
from faster_whisper import WhisperModel
import requests


# Defines the background tasks that run asynchronously when a user uploads a new interview. The process_interview_task simulates:
# Transcription: Simulating audio-to-text processing.
# Structured Field Extraction: Simulating structured data extraction (generating the interview summary and key takeaways).
# Vector Embedding: Splitting transcripts into text chunks, generating deterministic 1536-dimensional mock embeddings, and saving them.

def get_mock_transcript(filename: str) -> str:
    """Generates a rich mock transcript based on the filename to test QA capabilities."""
    fn_lower = filename.lower()
    if "search" in fn_lower:
        return (
            "Interviewer: Hi, thanks for joining. Let's talk about the search feature.\n"
            "User: Thanks. Well, the new search interface looks great, but it is extremely slow. "
            "It takes about 5 seconds to show any results when I type a keyword.\n"
            "Interviewer: Got it. Any other issues with search?\n"
            "User: Yes, the search filters don't update automatically. I have to manually click the apply button "
            "every time, which is annoying. However, I really like the clean layout and the autocomplete options."
        )
    elif "billing" in fn_lower:
        return (
            "Interviewer: Welcome. Let's discuss our billing system.\n"
            "User: Hi. The pricing is clear, but I had a lot of trouble upgrading my subscription. "
            "The credit card form kept rejecting my card without showing a clear error message. "
            "Eventually, I had to contact support to get it resolved. "
            "The invoice download button also didn't work for last month's PDF."
        )
    else:
        # Default mock transcript
        return (
            "Interviewer: Hello. Let's start the general feedback session.\n"
            "User: Overall, the platform is very intuitive. The audio player interface is clean. "
            "My main feature request is automatic transcription support, so we don't have to write notes manually. "
            "Also, sharing links to specific time segments would be super helpful."
        )

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

def extract_structured_fields_with_llm(transcript: str) -> dict:
    """Uses local Ollama LLM to summarize and extract key takeaways from the transcript."""
    prompt = (
        "You are an expert social work analyzer. Analyze the following transcript of an interview. "
        "Provide a concise one-sentence summary of the main issue discussed. "
        "Then list exactly 3 bullet points of the most important takeaways/concerns from the interview.\n\n"
        f"Transcript:\n{transcript}\n\n"
        "Format your output EXACTLY as follows (do not output any other text):\n"
        "SUMMARY: <concise summary>\n"
        "TAKEAWAY 1: <first takeaway>\n"
        "TAKEAWAY 2: <second takeaway>\n"
        "TAKEAWAY 3: <third takeaway>"
    )
    
    try:
        response = requests.post(
            f"{OLLAMA_BASE_URL}/api/generate",
            json={"model": "llama3.2", "prompt": prompt, "stream": False},
            timeout=60
        )
        response.raise_for_status()
        text_out = response.json()["response"].strip()
        
        summary = "No summary generated."
        takeaways = []
        
        for line in text_out.split("\n"):
            line = line.strip()
            if line.upper().startswith("SUMMARY:"):
                summary = line[8:].strip()
            elif line.upper().startswith("TAKEAWAY 1:"):
                takeaways.append(line[11:].strip())
            elif line.upper().startswith("TAKEAWAY 2:"):
                takeaways.append(line[11:].strip())
            elif line.upper().startswith("TAKEAWAY 3:"):
                takeaways.append(line[11:].strip())
                
        if not takeaways:
            takeaways = [line.strip().lstrip("*- ") for line in text_out.split("\n") if line.strip() and not line.upper().startswith("SUMMARY:")][:3]
        if len(takeaways) < 3:
            takeaways.extend(["Main concern raised by interviewee.", "Follow up required.", "Notes compiled."] * (3 - len(takeaways)))
            
        return {
            "summary": summary,
            "key_takeaways": takeaways[:3]
        }
    except Exception as e:
        print(f"Failed to run LLM extraction: {str(e)}")
        return {
            "summary": "Interview covering social concerns.",
            "key_takeaways": ["Review full transcript for insights.", "Follow up as required.", "Details recorded."]
        }

def get_ollama_embedding(text: str) -> list[float]:
    response = requests.post(
        f"{OLLAMA_BASE_URL}/api/embeddings",
        json={"model": "mxbai-embed-large", "prompt": text}
    )
    response.raise_for_status()
    return response.json()["embedding"]

# def transcribe_google_audio(file_path: str) -> str:
#     """Transcribes an audio file using Google Cloud Speech-to-Text.
    
#     Uses standard credentials from environment variables.
#     """
#     try:
#         client = speech.SpeechClient()
        
#         with open(file_path, "rb") as audio_file:
#             content = audio_file.read()
            
#         audio = speech.RecognitionAudio(content=content)
        
#         ext = os.path.splitext(file_path)[1].lower()
#         if ext == ".wav":
#             encoding = speech.RecognitionConfig.AudioEncoding.LINEAR16
#         elif ext in (".mp3", ".mpeg"):
#             encoding = speech.RecognitionConfig.AudioEncoding.MP3
#         elif ext == ".flac":
#             encoding = speech.RecognitionConfig.AudioEncoding.FLAC
#         else:
#             encoding = speech.RecognitionConfig.AudioEncoding.ENCODING_UNSPECIFIED

#         config = speech.RecognitionConfig(
#             encoding=encoding,
#             sample_rate_hertz=16000,
#             language_code="en-US",
#         )
        
#         response = client.recognize(config=config, audio=audio)
        
#         transcript_parts = []
#         for result in response.results:
#             transcript_parts.append(result.alternatives[0].transcript)
            
#         return "\n".join(transcript_parts) if transcript_parts else "Speech-to-Text response was empty."
#     except Exception as e:
#         print(f"Google Speech-to-Text failed: {str(e)}")
#         raise e


def transcribe_local_audio(file_path: str) -> str:
    # Use "base", "small", or "medium" models locally
    try:
        print("Attempting to initialize WhisperModel on GPU (CUDA)...")
        model = WhisperModel("base", device="cuda", compute_type="float16")
    except Exception as e:
        print(f"Failed to initialize WhisperModel on CUDA: {str(e)}. Falling back to CPU.")
        model = WhisperModel("base", device="cpu", compute_type="int8")
    segments, info = model.transcribe(file_path, beam_size=5)
    return "\n".join(segment.text for segment in segments)



@celery_app.task(name="tasks.process_interview_task")
def process_interview_task(interview_id: str):
    db = SessionLocal()
    try:
        # Retrieve target record
        interview = db.query(Interview).filter(Interview.id == uuid.UUID(interview_id)).first()
        if not interview:
            return f"Error: Interview {interview_id} not found."

        # 1. Start transcription phase
        interview.status = "transcribing"
        db.commit()

        # Check provider selection via env var
        provider = os.getenv("TRANSCRIPTION_PROVIDER", "mock").lower()
        if provider in ("local", "whisper"):
            transcript = transcribe_local_audio(interview.file_path)
        else:
            time.sleep(2.0)  # Simulate API latency
            transcript = get_mock_transcript(interview.filename)

        interview.transcript = transcript

        # 2. Start extraction phase
        interview.status = "extracting"
        db.commit()
        time.sleep(2.0)  # Simulate Gemini structured outputs latency

        extraction = extract_structured_fields_with_llm(transcript)
        interview.summary = extraction["summary"]
        interview.key_takeaways = {"items": extraction["key_takeaways"]}

        # 3. Create Transcript record
        db_transcript = Transcript(
            id=uuid.uuid4(),
            interview_id=interview.id,
            text=transcript
        )
        db.add(db_transcript)

        # 4. Create Extraction records
        # Extract summary as a row
        db.add(Extraction(
            id=uuid.uuid4(),
            interview_id=interview.id,
            category="summary",
            content=extraction["summary"]
        ))
        # Extract key takeaways as rows
        for takeaway in extraction["key_takeaways"]:
            db.add(Extraction(
                id=uuid.uuid4(),
                interview_id=interview.id,
                category="key_takeaway",
                content=takeaway
            ))

        # 5. Create Quote records
        paragraphs = [p.strip() for p in transcript.split("\n") if p.strip()]
        for line in paragraphs:
            if line.startswith("Interviewer:"):
                db.add(Quote(
                    id=uuid.uuid4(),
                    interview_id=interview.id,
                    speaker="Interviewer",
                    text=line.replace("Interviewer:", "").strip()
                ))
            elif line.startswith("User:"):
                db.add(Quote(
                    id=uuid.uuid4(),
                    interview_id=interview.id,
                    speaker="User",
                    text=line.replace("User:", "").strip()
                ))

        # 6. Create Theme records
        project_id = interview.project_id
        existing_theme = db.query(Theme).filter(Theme.project_id == project_id).first()
        if not existing_theme:
            theme_name = "Search Performance" if "search" in interview.filename.lower() else "Billing Experience"
            db.add(Theme(
                id=uuid.uuid4(),
                project_id=project_id,
                name=theme_name,
                description=f"Themes related to {theme_name.lower()} extracted from interviews."
            ))

        # 7. Create chunks and generate embeddings, plus save to Embedding table
        for idx, paragraph in enumerate(paragraphs):
            embedding = get_ollama_embedding(paragraph)
            chunk = InterviewChunk(
                interview_id=interview.id,
                chunk_index=idx,
                text=paragraph,
                embedding=embedding
            )
            db.add(chunk)

            # Also create record in the separate Embedding table
            db_embedding = Embedding(
                id=uuid.uuid4(),
                interview_id=interview.id,
                text=paragraph,
                vector=embedding
            )
            db.add(db_embedding)

        # 8. Finalize
        interview.status = "completed"
        db.commit()
        return f"Successfully processed interview {interview_id}"

    except Exception as e:
        db.rollback()
        # Fallback to failed status
        try:
            interview = db.query(Interview).filter(Interview.id == uuid.UUID(interview_id)).first()
            if interview:
                interview.status = "failed"
                db.commit()
        except:
            pass
        raise e
    finally:
        db.close()

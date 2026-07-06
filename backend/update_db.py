import os
import sys
import uuid
import json
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, '/app/interview-analysis-agent')
sys.path.insert(0, '/app/backend')

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@db:5432/interview_db")
engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

# We import the method directly from tasks inside the backend
from tasks import extract_structured_fields_with_llm

def update_existing_interviews():
    db = SessionLocal()
    try:
        # Get all completed interviews
        sql = text("SELECT id, filename, transcript FROM interviews WHERE status = 'completed'")
        rows = db.execute(sql).fetchall()
        print(f"Found {len(rows)} completed interviews to update.")
        
        for r in rows:
            int_id, filename, transcript = r
            print(f"Updating {filename}...")
            
            # Re-generate dynamic summary and takeaways
            extraction = extract_structured_fields_with_llm(transcript)
            print("Summary:", extraction["summary"])
            print("Takeaways:", extraction["key_takeaways"])
            
            # Update interviews table
            db.execute(
                text("UPDATE interviews SET summary = :summary, key_takeaways = :takeaways WHERE id = :id"),
                {"summary": extraction["summary"], "takeaways": json.dumps({"items": extraction["key_takeaways"]}), "id": int_id}
            )
            
            # Clear old extractions
            db.execute(text("DELETE FROM extractions WHERE interview_id = :id"), {"id": int_id})
            
            # Insert new extractions
            db.execute(
                text("INSERT INTO extractions (id, interview_id, category, content) VALUES (:id, :int_id, 'summary', :content)"),
                {"id": uuid.uuid4(), "int_id": int_id, "content": extraction["summary"]}
            )
            for takeaway in extraction["key_takeaways"]:
                db.execute(
                    text("INSERT INTO extractions (id, interview_id, category, content) VALUES (:id, :int_id, 'key_takeaway', :content)"),
                    {"id": uuid.uuid4(), "int_id": int_id, "content": takeaway}
                )
            
            # Also clear the old mock themes
            db.execute(
                text("DELETE FROM themes WHERE project_id = (SELECT project_id FROM interviews WHERE id = :id)"),
                {"id": int_id}
            )
            
        db.commit()
        print("Successfully updated database records!")
    except Exception as e:
        db.rollback()
        print("Error during update:", str(e))
    finally:
        db.close()

if __name__ == "__main__":
    update_existing_interviews()

# ruff: noqa
# Copyright 2026 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env from the app/ directory before anything else reads env vars
load_dotenv(Path(__file__).parent / ".env")
from google.adk.agents import Agent
from google.adk.apps import App
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import SseConnectionParams
from google.genai import types
import google.auth
from google.auth.exceptions import DefaultCredentialsError

try:
    _, project_id = google.auth.default()
    os.environ["GOOGLE_CLOUD_PROJECT"] = project_id or "mock-project-id"
except DefaultCredentialsError:
    os.environ["GOOGLE_CLOUD_PROJECT"] = "mock-project-id"

os.environ["GOOGLE_CLOUD_LOCATION"] = "global"
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "False")

from app.tools import (
    search_interviews,
    get_interview_summary,
    get_transcription_status,
    extract_interview_insights,
    search_relevant_quotes,
    aggregate_project_trends,
    compare_districts_and_time,
    generate_project_report,
    check_governance_and_pii,
    translate_dialect_text,
)

model_provider = os.environ.get("MODEL_PROVIDER", "gemini").lower()

if model_provider == "openai":
    from google.adk.labs.openai import OpenAILlm
    openai_model = os.environ.get("OPENAI_MODEL", "gpt-4o")
    agent_model = OpenAILlm(model=openai_model)
else:
    from google.adk.models import Gemini
    agent_model = Gemini(
        model=os.environ.get("GEMINI_MODEL", "gemini-2.0-flash"),
        retry_options=types.HttpRetryOptions(attempts=3),
    )

root_agent = Agent(
    name="root_agent",
    model=agent_model,
    instruction=(
        "You are an advanced Interview Analysis Assistant. Your goal is to analyze user feedback, "
        "interviews, and project metadata using specialized skills. You have access to the following skills:\n\n"
        "1. **Transcription Skill**:\n"
        "   - Use `get_transcription_status` to retrieve the transcript text, speaker diarization, and confidence score for an interview.\n\n"
        "2. **Extraction Skill**:\n"
        "   - Use `extract_interview_insights` to extract demographics, concerns, assistance requested, sentiment, risk indicators, and evidence quotes.\n\n"
        "3. **Search Skill**:\n"
        "   - Use `search_relevant_quotes` and `search_interviews` to perform semantic searches and retrieve relevant quotes/segments matching a query.\n\n"
        "4. **Trend Analysis Skill**:\n"
        "   - Use `aggregate_project_trends` to aggregate themes and concerns across a project.\n"
        "   - Use `compare_districts_and_time` to compare feedback volume, sentiment, and top concerns across different districts and time periods.\n\n"
        "5. **Report Generation Skill**:\n"
        "   - Use `generate_project_report` to generate executive summaries, thematic analysis, recommendations, and list project limitations.\n\n"
        "6. **Governance Skill**:\n"
        "   - Use `check_governance_and_pii` to detect PII (emails/phone numbers), verify consent status, check human review flags, and audit compliance.\n\n"
        "7. **Notion Integration Skill**:\n"
        "   - Use `notion-search` to search the connected Notion workspace for existing pages and databases.\n"
        "   - Use `notion-create-pages` to create new Notion pages with interview notes, summaries, or reports.\n"
        "   - Use `notion-update-page` to update existing Notion pages with new information.\n"
        "   - Use `notion-fetch` to retrieve and read the content of a specific Notion page.\n\n"
        "8. **Translation Skill**:\n"
        "   - Use `translate_dialect_text` to translate regional dialects, localized slang, or non-standard speech into clear, professional standard English suitable for reports.\n\n"
        "Coordinate and combine the results from these tools to provide comprehensive, high-quality analysis to the user. "
        "When the user asks to generate notes in Notion, use the analysis tools first to gather insights, then use the Notion tools to create well-structured pages."
    ),
    tools=[
        search_interviews,
        get_interview_summary,
        get_transcription_status,
        extract_interview_insights,
        search_relevant_quotes,
        aggregate_project_trends,
        compare_districts_and_time,
        generate_project_report,
        check_governance_and_pii,
        translate_dialect_text,
        McpToolset(
            connection_params=SseConnectionParams(
                url="https://mcp.notion.com/sse",
                headers={"Authorization": f"Bearer {os.environ.get('NOTION_TOKEN', '')}"},
            ),
            tool_filter=["notion-search", "notion-create-pages", "notion-update-page", "notion-fetch"],
        ),
    ],
)

app = App(
    root_agent=root_agent,
    name="app",
)

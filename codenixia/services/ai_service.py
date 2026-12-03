"""Google Gemini AI service for chatbot assistance and lead summarization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from codenixia.db.repositories import ConversationRepository, utc_now
from codenixia.services.activity_service import ActivityService
from codenixia.services.settings_service import SettingsService
from codenixia.services.validation import validate_required_text

SUGGESTED_QUESTIONS: tuple[str, ...] = (
    "What AI business automation services does CODENIXIA offer?",
    "Which training courses are best for beginners learning automation?",
    "How does CODENIXIA automate lead capture and customer follow-up?",
    "How should our team qualify and follow up on new leads?",
    "Draft a professional welcome message for a new business inquiry.",
)


@dataclass(frozen=True)
class AIResponse:
    """Structured result returned by Gemini operations."""

    ok: bool
    text: str = ""
    error: str = ""
    model: str = ""


class AIService:
    """Wraps Google Gemini for business/course Q&A, chat history, and lead summaries."""

    def __init__(
        self,
        api_key: str,
        model_name: str,
        conversations: ConversationRepository,
        settings_service: SettingsService,
        activity: ActivityService | None = None,
        client: Any | None = None,
    ) -> None:
        self.api_key = (api_key or "").strip()
        self.model_name = (model_name or "gemini-2.5-flash").strip()
        self.conversations = conversations
        self.settings_service = settings_service
        self.activity = activity
        self._client = client

    @property
    def is_configured(self) -> bool:
        return bool(self._client is not None or self.api_key)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.api_key:
            raise ValueError(
                "Gemini API key is not configured. Add GEMINI_API_KEY to your .env file."
            )
        self._client = genai.Client(api_key=self.api_key)
        return self._client

    def get_suggested_questions(self) -> list[str]:
        """Return starter questions for the AI Assistant interface."""
        return list(SUGGESTED_QUESTIONS)

    def _build_system_instruction(self) -> str:
        biz = self.settings_service.get_business_settings()
        services = ", ".join(biz["services_and_courses"])
        return (
            f"You are the official AI Business & Course Assistant for {biz['business_name']} "
            f"({biz['business_tagline']}).\n"
            f"Offered Services & Courses: {services}.\n"
            f"Platform Knowledge: {biz['business_knowledge_context']}\n\n"
            "Guidelines:\n"
            "- Answer business automation, CRM, lead strategy, and course questions clearly in simple English.\n"
            "- Be practical, structured, and concise.\n"
            "- Never invent specific pricing or guarantees that were not provided; guide users to request a tailored consultation via Lead Capture if needed."
        )

    def _generate_text(
        self,
        contents: Any,
        system_instruction: str,
        temperature: float = 0.4,
        max_output_tokens: int = 800,
    ) -> AIResponse:
        """Call Gemini SDK safely with structured error handling."""
        if not self.is_configured:
            return AIResponse(
                ok=False,
                error=(
                    "Gemini AI is not configured yet. Add a valid GEMINI_API_KEY in your .env file "
                    "and restart the app to enable live AI responses."
                ),
                model=self.model_name,
            )

        try:
            client = self._get_client()
            response = client.models.generate_content(
                model=self.model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                    temperature=temperature,
                    max_output_tokens=max_output_tokens,
                ),
            )
            text = (getattr(response, "text", None) or "").strip()
            if not text:
                return AIResponse(
                    ok=False,
                    error="Gemini returned an empty response. Please try rephrasing your prompt.",
                    model=self.model_name,
                )
            return AIResponse(ok=True, text=text, model=self.model_name)
        except (
            genai_errors.ClientError,
            genai_errors.ServerError,
            genai_errors.APIError,
        ) as exc:
            return AIResponse(
                ok=False,
                error=f"Gemini API error: {exc}",
                model=self.model_name,
            )
        except Exception as exc:
            return AIResponse(
                ok=False,
                error=f"Unable to reach Gemini AI service: {exc}",
                model=self.model_name,
            )

    def ask_assistant(
        self,
        session_id: str,
        user_id: str,
        question: str,
        actor: str = "User",
    ) -> tuple[AIResponse, list[dict[str, Any]]]:
        """Send a question to Gemini, persist conversation history, and return messages."""
        clean_question = validate_required_text(question, "Question", 1, 4000)
        existing = self.conversations.get_by_session_id(session_id)
        messages: list[dict[str, Any]] = (
            list(existing.get("messages", [])) if existing else []
        )

        contents: list[types.Content] = []
        for msg in messages[-12:]:
            role = "model" if msg.get("role") == "assistant" else "user"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=str(msg.get("content", "")))],
                )
            )
        contents.append(
            types.Content(
                role="user",
                parts=[types.Part.from_text(text=clean_question)],
            )
        )

        ai_result = self._generate_text(
            contents=contents,
            system_instruction=self._build_system_instruction(),
            temperature=0.4,
            max_output_tokens=900,
        )

        now_iso = utc_now().isoformat()
        if not ai_result.ok:
            if self.activity:
                self.activity.log(
                    category="AI Assistant",
                    action="AI Response Failed",
                    details=ai_result.error,
                    actor=actor,
                    status="Error",
                )
            return ai_result, messages

        messages.append(
            {"role": "user", "content": clean_question, "timestamp": now_iso}
        )
        messages.append(
            {
                "role": "assistant",
                "content": ai_result.text,
                "timestamp": utc_now().isoformat(),
            }
        )
        title = (
            existing.get("title")
            if existing and existing.get("title")
            else clean_question[:60]
        )
        self.conversations.upsert_messages(
            session_id=session_id,
            user_id=user_id,
            title=title,
            messages=messages,
        )

        if self.activity:
            self.activity.log(
                category="AI Assistant",
                action="AI Assistant Query Answered",
                details=f"Answered question in session '{session_id}'.",
                actor=actor,
                status="Success",
            )
        return ai_result, messages

    def summarize_lead(
        self, lead: dict[str, Any], actor: str = "System"
    ) -> AIResponse:
        """Generate a concise AI lead summary and recommended next action."""
        prompt = (
            "Summarize the following business lead in 3 concise sentences: "
            "1) who the prospect is and what they need, "
            "2) business opportunity / fit level (High, Medium, or Exploratory), and "
            "3) the best immediate follow-up step.\n\n"
            f"Name: {lead.get('name', 'Unknown')}\n"
            f"Company: {lead.get('company') or 'Not specified'}\n"
            f"Email: {lead.get('email', 'Not specified')}\n"
            f"Service or Course Interest: {lead.get('service_interest', 'General')}\n"
            f"Source: {lead.get('source', 'Direct')}\n"
            f"Current Status: {lead.get('status', 'New')}\n"
            f"Notes: {lead.get('notes') or 'No extra notes provided.'}"
        )
        result = self._generate_text(
            contents=prompt,
            system_instruction=(
                "You are a B2B sales operations analyst for CODENIXIA. "
                "Write plain, actionable English summaries without markdown bloat."
            ),
            temperature=0.3,
            max_output_tokens=300,
        )
        if self.activity:
            self.activity.log(
                category="AI Assistant",
                action="AI Lead Summary Generated"
                if result.ok
                else "AI Lead Summary Failed",
                details=(
                    f"Generated AI summary for lead '{lead.get('name', 'Unknown')}'."
                    if result.ok
                    else result.error
                ),
                actor=actor,
                status="Success" if result.ok else "Error",
            )
        return result

    def test_connection(self) -> tuple[bool, str]:
        """Run a minimal prompt check against the configured Gemini model."""
        res = self._generate_text(
            contents="Reply with the single word: READY",
            system_instruction="Respond concisely.",
            temperature=0.0,
            max_output_tokens=20,
        )
        if res.ok:
            return True, f"Gemini connected successfully using model '{self.model_name}'."
        return False, res.error

    def load_conversation(self, session_id: str) -> list[dict[str, Any]]:
        """Load saved conversation messages for a session ID."""
        doc = self.conversations.get_by_session_id(session_id)
        if doc is None:
            return []
        return list(doc.get("messages", []))

    def list_conversations(
        self, user_id: str | None = None, limit: int = 25
    ) -> list[dict[str, Any]]:
        """List recent saved AI conversations."""
        return self.conversations.list_recent(user_id=user_id, limit=limit)

    def clear_conversation(self, session_id: str, actor: str = "User") -> bool:
        """Delete a conversation thread from MongoDB."""
        doc = self.conversations.get_by_session_id(session_id)
        if doc is None:
            return False
        deleted = self.conversations.delete_by_id(doc["id"])
        if deleted and self.activity:
            self.activity.log(
                category="AI Assistant",
                action="Conversation Cleared",
                details=f"Cleared chat history for session '{session_id}'.",
                actor=actor,
                status="Info",
            )
        return deleted

    def count_conversations(self) -> int:
        """Return total persisted conversation threads for dashboard KPIs."""
        return self.conversations.count()

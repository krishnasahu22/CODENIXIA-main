"""Page 2: Gemini-Powered AI Assistant and AI Lead Summarizer."""

from __future__ import annotations

import uuid

import streamlit as st

from codenixia.container import ServiceContainer
from codenixia.services.validation import ValidationError
from codenixia.ui.theme import (
    format_timestamp,
    render_empty_state,
    render_page_header,
    set_flash_message,
    show_delete_confirmation_dialog,
)


def _ensure_active_chat_session() -> str:
    if not st.session_state.get("ai_chat_session_id"):
        st.session_state["ai_chat_session_id"] = f"chat-{uuid.uuid4().hex[:10]}"
    return str(st.session_state["ai_chat_session_id"])


def _send_question(
    container: ServiceContainer, user: dict, session_id: str, prompt: str
) -> None:
    try:
        with st.spinner("CODENIXIA AI is thinking..."):
            response, _ = container.ai.ask_assistant(
                session_id=session_id,
                user_id=user["id"],
                question=prompt,
                actor=user.get("email", "User"),
            )
        if not response.ok:
            st.error(response.error)
        else:
            st.rerun()
    except ValidationError as exc:
        st.error(str(exc))
    except Exception as exc:
        st.error(f"Unexpected AI Assistant error: {exc}")


def render_ai_assistant_page(container: ServiceContainer, user: dict) -> None:
    """Render the Gemini AI chatbot, history, suggested prompts, and lead summarizer."""
    render_page_header(
        title="AI Assistant",
        subtitle="Intelligent Gemini assistant for business workflows, training courses, and lead insights.",
        what_it_does="Answers business and course questions and creates AI summaries for saved leads.",
        why_useful="Speeds up customer responses, team training, and lead qualification with real AI.",
        how_to_use="Click a suggested question or type your own prompt, or open Lead Summaries to analyze a lead.",
        next_step="Use AI insights to update lead priority in Lead Management or craft follow-ups.",
    )

    if not container.ai.is_configured:
        st.warning(
            "Gemini API key is not configured yet. Add `GEMINI_API_KEY` to your `.env` file "
            "to enable live AI responses. Your saved conversation history remains accessible below."
        )

    tab_chat, tab_summaries = st.tabs(
        ["AI Business & Course Chatbot", "AI Lead Summaries"]
    )

    with tab_chat:
        session_id = _ensure_active_chat_session()
        history_col, chat_col = st.columns([1, 2.5])

        with history_col:
            st.markdown("#### Conversations")
            c_new, c_clear = st.columns(2)
            with c_new:
                if st.button(
                    "New Chat",
                    use_container_width=True,
                    key="ai_new_chat_btn",
                ):
                    st.session_state["ai_chat_session_id"] = (
                        f"chat-{uuid.uuid4().hex[:10]}"
                    )
                    st.rerun()
            with c_clear:
                if st.button(
                    "Clear Chat",
                    use_container_width=True,
                    key="ai_clear_chat_btn",
                ):
                    current_msgs = container.ai.load_conversation(session_id)
                    if not current_msgs:
                        st.info("This chat is already empty.")
                    else:
                        def _do_clear() -> None:
                            container.ai.clear_conversation(
                                session_id, actor=user.get("email", "User")
                            )
                            st.session_state["ai_chat_session_id"] = (
                                f"chat-{uuid.uuid4().hex[:10]}"
                            )
                            set_flash_message("info", "Conversation history cleared.")

                        show_delete_confirmation_dialog(
                            title="Clear Conversation History?",
                            item_label=session_id,
                            warning_message="This permanently removes all messages in the current chat thread.",
                            confirm_callback=_do_clear,
                            key_prefix="clear_chat",
                        )

            recent_convos = container.ai.list_conversations(
                user_id=user["id"], limit=15
            )
            if not recent_convos:
                st.caption("No saved conversations yet.")
            else:
                for idx, convo in enumerate(recent_convos):
                    cid = convo["session_id"]
                    label = convo.get("title", cid)[:34]
                    is_active = cid == session_id
                    if st.button(
                        f"{'● ' if is_active else ''}{label}",
                        key=f"convo_pick_{idx}_{cid}",
                        use_container_width=True,
                    ):
                        st.session_state["ai_chat_session_id"] = cid
                        st.rerun()

            st.markdown("#### Suggested Questions")
            for idx, q_text in enumerate(container.ai.get_suggested_questions()):
                if st.button(
                    q_text,
                    key=f"suggested_q_{idx}",
                    use_container_width=True,
                ):
                    _send_question(container, user, session_id, q_text)

        with chat_col:
            messages = container.ai.load_conversation(session_id)
            if not messages:
                render_empty_state(
                    "Start a New AI Conversation",
                    "Ask any question about CODENIXIA services, courses, or business automation below, or pick a suggested question on the left.",
                )
            else:
                for msg in messages:
                    role = msg.get("role", "user")
                    with st.chat_message(role):
                        st.markdown(msg.get("content", ""))

            user_prompt = st.chat_input(
                "Ask a business, automation, or course question...",
                key="ai_chat_input",
            )
            if user_prompt:
                _send_question(container, user, session_id, user_prompt)

    with tab_summaries:
        st.markdown("#### AI-Generated Lead Summaries")
        leads = container.leads.list_leads(limit=100)
        if not leads:
            render_empty_state(
                "No Leads Available to Summarize",
                "Add or capture a lead first, then return here to generate an AI summary.",
            )
        else:
            lead_map = {
                f"{lead['name']} ({lead['email']}) — {lead['status']}": lead
                for lead in leads
            }
            selected_label = st.selectbox(
                "Choose a Lead to Analyze",
                options=list(lead_map.keys()),
                key="ai_summary_lead_select",
            )
            selected_lead = lead_map[selected_label]

            c_info, c_action = st.columns([2, 1])
            with c_info:
                st.markdown(
                    f"**Interest:** {selected_lead.get('service_interest', '—')}  \n"
                    f"**Company:** {selected_lead.get('company') or 'Not provided'}  \n"
                    f"**Notes:** {selected_lead.get('notes') or 'No notes provided.'}"
                )
            with c_action:
                if st.button(
                    "Generate AI Summary",
                    type="primary",
                    use_container_width=True,
                    key="ai_gen_summary_btn",
                ):
                    with st.spinner("Generating Gemini summary..."):
                        res = container.ai.summarize_lead(
                            selected_lead, actor=user.get("email", "User")
                        )
                    if res.ok:
                        container.leads.update_ai_summary(selected_lead["id"], res.text)
                        set_flash_message("success", "AI lead summary generated and saved!")
                        st.rerun()
                    else:
                        st.error(res.error)

            current_summary = selected_lead.get("ai_summary", "").strip()
            if current_summary:
                st.info(f"**Saved AI Lead Summary:**\n\n{current_summary}")
                st.caption(
                    f"Last updated: {format_timestamp(selected_lead.get('updated_at'))}"
                )
            else:
                render_empty_state(
                    "No AI Summary Yet for This Lead",
                    "Click 'Generate AI Summary' above to analyze this lead with Gemini.",
                )

"""Shared entry runner for Streamlit st.Page scripts."""

from __future__ import annotations

from typing import Callable

import streamlit as st

from codenixia.container import ServiceContainer


def run_page(render_fn: Callable[[ServiceContainer, dict], None]) -> None:
    """Invoke a page renderer using the authenticated container and user in session state."""
    container = st.session_state.get("_active_container")
    user = st.session_state.get("current_user")
    if container is None or user is None:
        st.warning("Please sign in to access this page.")
        st.stop()
    render_fn(container, user)

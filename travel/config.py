"""Settings come from environment variables first, then Streamlit secrets."""
import os


def get(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name].strip()
    try:
        import streamlit as st
        return str(st.secrets.get(name, "")).strip()
    except Exception:  # noqa: BLE001 - no secrets file, or running outside Streamlit
        return ""

import hmac

import streamlit as st

from travel import config

st.set_page_config(page_title="Travel planner", page_icon=":material/travel_explore:", layout="wide")


def signed_in() -> bool:
    """A shared password, so a public link does not expose your trips or use up your API quota."""
    password = config.get("APP_PASSWORD")
    if not password or st.session_state.get("signed_in"):
        return True
    st.title("Travel planner")
    with st.form("sign_in"):
        typed = st.text_input("Password", type="password")
        if st.form_submit_button("Open", type="primary"):
            if hmac.compare_digest(typed.encode(), password.encode()):
                st.session_state.signed_in = True
                st.rerun()
            st.error("That password is not right.")
    return False


if signed_in():
    st.navigation([
        st.Page("views/plan.py", title="Plan a trip", icon=":material/map:", default=True),
        st.Page("views/trips.py", title="My trips", icon=":material/luggage:"),
    ], position="top").run()

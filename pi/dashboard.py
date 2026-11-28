"""Phase 11: Live Streamlit dashboard reading events.csv."""

import os
import pandas as pd
import streamlit as st

EVENTS_PATH = os.environ.get("SG_EVENTS_PATH", "results/events.csv")

st.set_page_config(page_title="Silent Guardian", layout="wide")
st.title("Silent Guardian — Acoustic Monitor")


@st.fragment(run_every="2s")
def view() -> None:
    try:
        df = pd.read_csv(EVENTS_PATH, names=["time", "class", "confidence", "ms"])
    except Exception:
        st.info(f"Waiting for events in `{EVENTS_PATH}`...")
        return

    if df.empty:
        st.info("No events logged yet.")
        return

    last = df.iloc[-1]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Latest", str(last["class"]).upper())
    c2.metric("Confidence", f"{float(last['confidence']):.2f}")
    c3.metric("Inference Time", f"{float(last['ms']):.0f} ms")
    c4.metric("Events Logged", len(df))

    st.bar_chart(df["class"].value_counts())
    st.dataframe(df.tail(30).iloc[::-1], use_container_width=True)


view()

from html import escape
from io import BytesIO
from PIL import Image
import streamlit as st

COLORS={"CRITICAL":"#ff8488","HIGH":"#ff8488","WARNING":"#ffc978","EXEMPT":"#84bbff","INFO":"#84bbff","OBSERVED":"#93a5b6","NORMAL":"#7fd5a1"}
NAMES={"gate_loitering":"Person loitering at the gate","restricted_entry":"Restricted-zone entry",
       "low_battery":"Low drone battery","perimeter_entry":"Perimeter entry","wrong_way":"Wrong-way crossing",
       "stationary_vehicle":"Stationary vehicle","after_hours_presence":"After-hours presence"}

def design():
    st.markdown("""<style>.block-container{max-width:1240px;padding-top:2.4rem}
    [data-testid="stMetric"]{border:1px solid #344454;border-radius:10px;padding:.65rem .85rem;background:#192635}
    .finding{border-left:4px solid var(--accent);border-radius:5px;background:#1b2938;color:#edf2f6;padding:12px 16px;margin:.3rem 0}
    .finding small{color:var(--accent);font-weight:700}.finding strong{font-size:1.1rem}
    .finding p{margin:4px 0;color:#d2dde6}.timeline{display:grid;grid-template-columns:repeat(26,1fr);gap:3px;margin:.7rem 0}
    .tick{height:18px;border-radius:3px}.current{outline:2px solid white;outline-offset:1px}
    @media(max-width:650px){.timeline{grid-template-columns:repeat(13,1fr)}.block-container{padding-inline:1rem}}</style>""",unsafe_allow_html=True)

def card(severity,title,meta,action):
    st.markdown(f'<div class="finding" style="--accent:{COLORS.get(severity,COLORS["INFO"])}"><small>{escape(severity)}</small> &nbsp; <strong>{escape(title)}</strong><p>{escape(meta)}</p>{escape(action)}</div>',unsafe_allow_html=True)

def picture(container,path,caption):
    try:
        data=path.read_bytes()
        with Image.open(BytesIO(data)) as im:
            im.verify()
        container.image(data,caption=caption)
    except (OSError,ValueError) as exc:
        container.warning(f"{caption} is unavailable ({path.name}). Re-run analysis to regenerate this evidence.")

def edit_gate(**settings):
    from pathlib import Path
    from streamlit.components.v1 import declare_component
    component = declare_component("gate_editor", path=str(Path(__file__).parent / "ui_gate"))
    return component(**settings)

import streamlit as st

st.set_page_config(page_title="Drone Security Analyst",layout="wide")
page=st.navigation([st.Page("views/warehouse.py",title="Warehouse Patrol",icon=":material/warehouse:",default=True),
                    st.Page("views/video.py",title="Video Analysis",icon=":material/videocam:")])
page.run()

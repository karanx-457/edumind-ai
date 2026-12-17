import streamlit as st
from html import escape
from textwrap import dedent


def apply_custom_styles():

    st.markdown(
        """
    <style>

    .block-container {
        max-width: 1200px;
        padding-top: 2rem;
        padding-bottom: 3rem;
    }

    h1, h2, h3 {
        letter-spacing: -0.5px;
    }

    div[data-testid="stMetric"] {
        border: 1px solid rgba(128,128,128,0.2);
        border-radius: 16px;
        padding: 18px;
    }

    .stButton > button {
        border-radius: 10px;
        font-weight: 600;
        min-height: 42px;
    }

    .stButton > button:hover {
        border-color: #6366f1;
    }

    .sticky-note {
        position: relative;
        padding: 35px 28px;
        min-height: 240px;
        margin: 25px 8px;
        color: #1e293b;
        box-shadow: 4px 8px 18px rgba(0,0,0,0.15);
        overflow-wrap: anywhere;
    }

    .sticky-note .tape {
        position: absolute;
        top: -12px;
        left: 50%;
        transform: translateX(-50%) rotate(-3deg);
        width: 95px;
        height: 27px;
        background: rgba(190,170,130,0.45);
    }

    .sticky-note .note-label {
        font-size: 12px;
        font-weight: 700;
        letter-spacing: 2px;
        opacity: 0.7;
        margin-bottom: 20px;
    }

    .sticky-note .note-content {
        font-size: clamp(18px, 3vw, 25px);
        font-weight: 600;
        line-height: 1.5;
        white-space: pre-wrap;
    }

    .sticky-note .note-footer {
        font-size: 12px;
        margin-top: 25px;
        opacity: 0.7;
    }

    .sticky-note .fold {
        position: absolute;
        right: 0;
        bottom: 0;
        width: 28px;
        height: 28px;
        background: rgba(0,0,0,0.10);
        clip-path: polygon(0 0, 100% 0, 0 100%);
    }

    @media (max-width: 600px) {
        .sticky-note {
            padding: 25px 20px;
            min-height: 200px;
        }
    }

    </style>
    """,
        unsafe_allow_html=True,
    )


def render_sticky_note(question, answer, index, total, show_answer=False):
    colors = ["#FDE68A", "#BBF7D0", "#DDD6FE", "#BFDBFE", "#FBCFE8", "#FED7AA"]

    shapes = [
        "4px 4px 28px 4px",
        "28px",
        "4px 35px 4px 35px",
        "35px 4px 35px 4px",
        "6px",
        "35px 35px 6px 6px",
    ]

    rotations = [-1.5, 1, -0.5, 1.5, -1, 0.5]

    color = colors[index % len(colors)]
    shape = shapes[index % len(shapes)]
    rotation = rotations[index % len(rotations)]

    label = "ANSWER" if show_answer else "QUESTION"

    content = answer if show_answer else question

    safe_content = escape(str(content))

    safe_content = safe_content.replace("\n", "<br>")

    footer = (
        "Review and mark your progress"
        if show_answer
        else "Think before revealing the answer"
    )

    html = f"""
<div class="sticky-note" style="background:{color}; border-radius:{shape}; transform:rotate({rotation}deg);">
<div class="tape"></div>
<div class="note-label">{label} • NOTE {index + 1}/{total}</div>
<div class="note-content">{safe_content}</div>
<div class="note-footer">{footer}</div>
<div class="fold"></div>
</div>
"""

    st.markdown(dedent(html).strip(), unsafe_allow_html=True)

import streamlit as st
import hashlib
from ui.styles import apply_custom_styles, render_sticky_note
import os
from dotenv import load_dotenv
from database.db import StudyDatabase

st.set_page_config(page_title="EduMind AI", page_icon="🎓", layout="wide")
apply_custom_styles()

# A local .env or root-level Streamlit Cloud secret, never a browser input.
load_dotenv()
if not os.getenv("GOOGLE_API_KEY"):
    try:
        key = st.secrets.get("GOOGLE_API_KEY")
    except FileNotFoundError:
        key = None
    if key:
        os.environ["GOOGLE_API_KEY"] = str(key)
if not os.getenv("GOOGLE_API_KEY"):
    st.error("Gemini API key is missing. Configure GOOGLE_API_KEY on the server.")
    st.stop()

from services.pdf_processor import extract_text_from_pdf
from services.chatbot import ask_document
from services.quiz_generator import generate_quiz
from services.flashcard_generator import generate_flashcards
from services.audiobook import (
    AudiobookError, VOICES, MAX_AUDIOBOOK_CHARS, MAX_OFFLINE_CHARS,
    generate_audiobook, split_into_parts, prepare_text, repair_english_spacing,
)

MAX_FILES = 5
MAX_BYTES = 20 * 1024 * 1024
MAX_CHARACTERS = 300_000
MAX_AI_REQUESTS = 30

# No global or cached database: each browser session gets its own SQLite connection.
if "study_database" not in st.session_state:
    st.session_state.study_database = StudyDatabase()
db = st.session_state.study_database

# ==========================================
# SESSION STATE
# ==========================================
defaults = {
    "document_text": "",
    "upload_signature": None,
    "processed_files": [],
    "upload_errors": [],
    "duplicate_count": 0,
    "ai_requests": 0,
    "document_id": "",
    "db_document_id": None,
    "db_quiz_id": None,
    "messages": [],
    "quiz": [],
    "quiz_submitted": False,
    "quiz_version": 0,
    "quiz_answers": [],
    "flashcards": [],
    "card_index": 0,
    "show_answer": False,
    "mastered": {},
    "audiobook_result": None,
    "audio_requests": 0,
    "audio_text_cache": None,
}
for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value
def reset_document():
    st.session_state.document_text = ""
    st.session_state.document_id = ""
    st.session_state.db_document_id = None
    st.session_state.db_quiz_id = None
    st.session_state.messages = []
    st.session_state.quiz = []
    st.session_state.quiz_submitted = False
    st.session_state.quiz_version += 1
    st.session_state.quiz_answers = []
    st.session_state.flashcards = []
    st.session_state.card_index = 0
    st.session_state.show_answer = False
    st.session_state.mastered = {}
    st.session_state.audiobook_result = None
    st.session_state.audio_text_cache = None
def consume_ai_request():
    if st.session_state.ai_requests >= MAX_AI_REQUESTS:
        st.warning("Session AI limit reached. You can still review saved materials.")
        st.stop()
    st.session_state.ai_requests += 1


# ==========================================
# HEADER
# ==========================================
st.title("🎓 EduMind AI")
st.caption("Your Personal AI Study Companion")
# ==========================================
# SIDEBAR
# ==========================================
with st.sidebar:
    st.header("📚 Study Material")
    st.caption("Upload up to 5 PDFs (20 MB each). Text is sent to Gemini for AI features or to the online speech service when selected. Do not upload confidential documents.")
    uploaded_files = st.file_uploader(
        "Upload study PDFs", type=["pdf"], accept_multiple_files=True
    )

    # Avoid reparsing files when buttons or navigation trigger a rerun.
    signature = tuple(
        (file.name, file.size, hashlib.sha256(file.getbuffer()).hexdigest())
        for file in uploaded_files
    ) if len(uploaded_files) <= MAX_FILES else ("too_many", len(uploaded_files))

    if signature != st.session_state.upload_signature:
        reset_document()
        st.session_state.processed_files = []
        st.session_state.upload_errors = []
        st.session_state.duplicate_count = 0
        st.session_state.upload_signature = signature
        st.session_state.source_choice = "all"

        if len(uploaded_files) > MAX_FILES:
            st.session_state.upload_errors.append("Remove files until 5 or fewer remain.")
        else:
            seen = set()
            with st.spinner("Processing study documents..."):
                for file, (_, size, digest) in zip(uploaded_files, signature):
                    if digest in seen:
                        st.session_state.duplicate_count += 1
                        continue
                    seen.add(digest)
                    if size > MAX_BYTES:
                        st.session_state.upload_errors.append(f"{file.name}: exceeds 20 MB.")
                        continue
                    try:
                        file.seek(0)
                        text = extract_text_from_pdf(file, max_chars=MAX_CHARACTERS)
                        if not text.strip():
                            raise ValueError("No readable text; scanned PDFs need OCR.")
                        # File names and original page labels provide source boundaries.
                        source_text = f"[Document: {file.name}]\n{text}"
                        if len(source_text) > MAX_CHARACTERS:
                            raise ValueError("PDF exceeds the extracted-text limit.")
                        document_id = db.save_document(file.name, digest, source_text)
                        st.session_state.processed_files.append({
                            "name": file.name, "hash": digest,
                            "text": source_text, "db_id": document_id,
                        })
                    except ValueError as exc:
                        st.session_state.upload_errors.append(f"{file.name}: {exc}")
                    except Exception:
                        st.session_state.upload_errors.append(f"{file.name}: unable to read this PDF.")

    files = st.session_state.processed_files
    for error in st.session_state.upload_errors:
        st.warning(error)
    if st.session_state.duplicate_count:
        st.info(f"Skipped {st.session_state.duplicate_count} duplicate PDF(s).")

    if files:
        st.success(f"{len(files)} PDF(s) ready")
        by_hash = {file["hash"]: file for file in files}
        options = ["all"] + list(by_hash)
        choice = st.selectbox(
            "Choose study source",
            options,
            format_func=lambda value: "All uploaded documents" if value == "all" else by_hash[value]["name"],
            key="source_choice",
        )
        selected = sorted(files, key=lambda file: file["hash"]) if choice == "all" else [by_hash[choice]]
        if len(selected) == 1:
            source_id = selected[0]["hash"]
            source_text = selected[0]["text"]
            source_name = selected[0]["name"]
            source_db_id = selected[0]["db_id"]
        else:
            source_id = "set:" + hashlib.sha256(
                "|".join(file["hash"] for file in selected).encode()
            ).hexdigest()
            source_text = "\n\n--- NEXT DOCUMENT ---\n\n".join(file["text"] for file in selected)
            source_name = "Study set — " + " + ".join(file["name"] for file in selected)
            source_db_id = None

        if len(source_text) > MAX_CHARACTERS:
            if st.session_state.document_id:
                reset_document()
            st.warning("Combined text exceeds 300,000 characters. Choose one PDF above.")
        elif source_id != st.session_state.document_id:
            reset_document()
            if source_db_id is None:
                source_db_id = db.save_document(source_name, source_id, source_text)
            st.session_state.document_text = source_text
            st.session_state.document_id = source_id
            st.session_state.db_document_id = source_db_id

        if st.session_state.document_text:
            st.caption(f"Active source: {source_name}")
            st.metric("Words extracted", len(st.session_state.document_text.split()))
    elif st.session_state.document_id:
        reset_document()
    st.divider()
    st.subheader("Navigation")
    page = st.radio(
        "Select feature",
        ["Home", "AI Chatbot", "Quiz Generator", "Flashcards", "Audiobook", "Study Library"],
    )
    st.divider()
    st.caption("Private session library • saved until this browser session ends")
    st.caption(f"AI requests: {st.session_state.ai_requests}/{MAX_AI_REQUESTS} this session")
    st.caption("Powered by Gemini AI, LangChain & SQLite")
# ==========================================
# HOME PAGE
# ==========================================
if page == "Home":
    st.header("Welcome to EduMind AI")
    st.write("Transform your study documents into " "interactive learning materials.")
    col1, col2, col3 = st.columns(3)
    with col1:
        with st.container(border=True):
            st.subheader("💬 AI Chatbot")
            st.write("Ask questions from one or all uploaded PDFs.")
    with col2:
        with st.container(border=True):
            st.subheader("📝 Smart Quiz")
            st.write("Generate MCQs and test your knowledge.")
    with col3:
        with st.container(border=True):
            st.subheader("🗂️ Flashcards")
            st.write("Revise important concepts quickly.")
    st.divider()
    if not st.session_state.document_text:
        st.info("Upload study PDFs from the sidebar to begin.")
    else:
        st.success("Your study document is ready!")
        with st.expander("Preview extracted text"):
            st.text(st.session_state.document_text[:3000])
    with st.container(border=True):
        st.subheader("🎧 Audiobook")
        st.write("Listen to uploaded notes or pasted text, then download the narration.")
    st.subheader("📚 Study Library")
    st.write(
        "Access your saved documents, quizzes, "
        "quiz scores and flashcards from Study Library."
    )
# ==========================================
# AI CHATBOT
# ==========================================
elif page == "AI Chatbot":
    st.header("💬 Document Chatbot")
    if not st.session_state.document_text:
        st.warning("Upload PDFs and choose a valid study source first.")
        st.stop()
    if st.button("Clear Chat"):
        st.session_state.messages = []
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    question = st.chat_input("Ask a question from your selected study source...")
    if question:
        st.session_state.messages.append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)
        with st.chat_message("assistant"):
            try:
                with st.spinner("Thinking..."):
                    consume_ai_request()
                    answer = ask_document(st.session_state.document_text, question)
                st.markdown(answer)
                st.session_state.messages.append(
                    {"role": "assistant", "content": answer}
                )
            except Exception as e:
                st.error("AI request failed. " "Check your connection or API quota.")

# ==========================================
# QUIZ GENERATOR
# ==========================================
elif page == "Quiz Generator":
    st.header("📝 Smart Quiz Generator")
    if not st.session_state.document_text:
        st.warning("Upload PDFs and choose a valid study source first.")
        st.stop()
    col1, col2 = st.columns(2)
    with col1:
        num_questions = st.slider(
            "Number of questions", min_value=3, max_value=15, value=5
        )
    with col2:
        difficulty = st.selectbox(
            "Difficulty level", ["Easy", "Medium", "Hard"], index=1
        )
    # Generate quiz
    if st.button("Generate Quiz", type="primary"):
        try:
            with st.spinner("Generating quiz..."):
                consume_ai_request()
                questions = generate_quiz(
                    st.session_state.document_text,
                    num_questions=num_questions,
                    difficulty=difficulty,
                )
                quiz_id = db.save_quiz(
                    st.session_state.db_document_id, questions, difficulty
                )
                st.session_state.quiz = questions
                st.session_state.db_quiz_id = quiz_id
                st.session_state.quiz_submitted = False
                st.session_state.quiz_version += 1
                st.session_state.quiz_answers = []
            st.success("Quiz generated and saved successfully!")
        except Exception as e:
            st.error("Quiz generation failed. Please try again.")

    # Display quiz
    if st.session_state.quiz:
        answers = []
        if not st.session_state.quiz_submitted:
            with st.form("quiz_form"):
                for i, item in enumerate(st.session_state.quiz):
                    st.markdown(f"**Q{i + 1}. {item['question']}**")
                    options = [
                        f"{letter}. {option}"
                        for letter, option in zip("ABCD", item["options"])
                    ]
                    selected = st.radio(
                        "Select your answer",
                        options,
                        index=None,
                        key=(f"quiz_" f"{st.session_state.quiz_version}" f"_{i}"),
                    )
                    answers.append(selected)
                    st.divider()
                submitted = st.form_submit_button("Submit Quiz", type="primary")
            # Submit quiz and save score
            if submitted:
                if any(answer is None for answer in answers):
                    st.warning("Please answer every question.")
                else:
                    score = sum(
                        answer[0] == item["correct_answer"]
                        for answer, item in zip(answers, st.session_state.quiz)
                    )
                    try:
                        if st.session_state.db_quiz_id is not None:
                            db.update_quiz_score(st.session_state.db_quiz_id, score)
                        st.session_state.quiz_answers = answers.copy()
                        st.session_state.quiz_submitted = True
                        st.rerun()
                    except Exception as e:
                        st.error("Unable to save quiz score.")

        # Display quiz results
        if st.session_state.quiz_submitted:
            answers = st.session_state.quiz_answers
            score = 0
            st.subheader("📊 Quiz Results")
            for i, item in enumerate(st.session_state.quiz):
                correct = item["correct_answer"]
                selected = answers[i]
                st.markdown(f"**Q{i + 1}. {item['question']}**")
                if selected[0] == correct:
                    score += 1
                    st.success("Correct Answer!")
                else:
                    st.error("Incorrect Answer!")
                st.write("Your answer:", selected)
                correct_index = "ABCD".index(correct)
                st.write(
                    "Correct answer:",
                    f"{correct}. " f"{item['options'][correct_index]}",
                )
                st.info(item["explanation"])
                st.divider()
            total = len(st.session_state.quiz)
            percentage = score / total * 100
            col1, col2 = st.columns(2)
            col1.metric("Final Score", f"{score}/{total}")
            col2.metric("Percentage", f"{percentage:.2f}%")
            st.progress(score / total)
            st.success("Your quiz score has been saved " "to Study Library.")
# ==========================================
# FLASHCARD GENERATOR
# ==========================================
elif page == "Flashcards":
    st.header("🗂️ Smart Flashcards")
    if not st.session_state.document_text:
        st.warning("Upload PDFs and choose a valid study source first.")
        st.stop()
    num_cards = st.slider("Number of flashcards", min_value=3, max_value=20, value=10)
    # Generate flashcards
    if st.button("Generate Flashcards", type="primary"):
        try:
            with st.spinner("Generating flashcards..."):
                consume_ai_request()
                cards = generate_flashcards(
                    st.session_state.document_text, num_cards=num_cards
                )
                db.save_flashcards(st.session_state.db_document_id, cards)
                st.session_state.flashcards = cards
                st.session_state.card_index = 0
                st.session_state.show_answer = False
                st.session_state.mastered = {}
            st.success("Flashcards generated and saved!")
        except Exception as e:
            st.error("Flashcard generation failed. Try again.")

    # Display flashcards
    if st.session_state.flashcards:
        cards = st.session_state.flashcards
        index = max(0, min(st.session_state.card_index, len(cards) - 1))
        st.session_state.card_index = index
        card = cards[index]
        st.progress((index + 1) / len(cards))
        st.caption(f"Flashcard {index + 1} of {len(cards)}")
        with st.container():
            render_sticky_note(
                question=card["question"],
                answer=card["answer"],
                index=index,
                total=len(cards),
                show_answer=st.session_state.show_answer,
            )
            if st.button(
                "Hide Answer" if st.session_state.show_answer else "Reveal Answer",
                use_container_width=True,
                type="primary",
            ):
                st.session_state.show_answer = not st.session_state.show_answer
                st.rerun()
            if st.session_state.show_answer:
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("❌ Need Revision", use_container_width=True):
                        st.session_state.mastered[index] = False
                with col2:
                    if st.button("✅ I Know This", use_container_width=True):
                        st.session_state.mastered[index] = True
                if index in st.session_state.mastered:
                    if st.session_state.mastered[index]:
                        st.success("Marked as mastered.")
                    else:
                        st.warning("Marked for revision.")
        # Flashcard navigation
        col1, col2 = st.columns(2)
        with col1:
            if st.button("Previous", disabled=index == 0, use_container_width=True):
                st.session_state.card_index = max(0, index - 1)
                st.session_state.show_answer = False
                st.rerun()
        with col2:
            if st.button(
                "Next", disabled=index == len(cards) - 1, use_container_width=True
            ):
                st.session_state.card_index = min(len(cards) - 1, index + 1)
                st.session_state.show_answer = False
                st.rerun()
        # Mastery statistics
        known = sum(st.session_state.mastered.values())
        reviewed = len(st.session_state.mastered)
        st.divider()
        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Mastered", known)
        col2.metric("Need Revision", reviewed - known)
        col3.metric("Not Reviewed", len(cards) - reviewed)
        col4.metric("Mastery", f"{known / len(cards) * 100:.0f}%")
        revision_cards = [
            cards[i] for i, status in st.session_state.mastered.items() if not status
        ]
        if revision_cards:
            with st.expander("Topics to Revise"):
                for revision_card in revision_cards:
                    st.markdown(f"**{revision_card['question']}**")
                    st.write(revision_card["answer"])
                    st.divider()
    else:
        st.info("Generate flashcards to start reviewing.")
# ==========================================
# AUDIOBOOK
# ==========================================
elif page == "Audiobook":
    st.header("🎧 Audiobook Studio")
    st.caption("Turn your selected PDFs or pasted notes into spoken revision material.")

    mode = st.radio(
        "Study material",
        ["Selected PDF(s)", "Paste text"],
        horizontal=True,
        key="audio_source_mode",
    )

    engines = ["Online neural voice (MP3)"]
    if os.name == "nt":
        engines.insert(0, "Windows offline voice (WAV)")
    engine_label = st.selectbox("Narration engine", engines, key="audio_engine")
    engine = "windows" if engine_label.startswith("Windows") else "edge"
    limit = st.selectbox(
        "Narration length per part",
        [3000, 1500, 6000],
        format_func=lambda size: f"{size:,} characters" + (" (recommended)" if size == 3000 else ""),
        key="audio_part_size",
    )
    st.caption("Short parts start sooner. A full book still takes time; generate one part at a time.")
    voice_col, speed_col = st.columns(2)
    with voice_col:
        if engine == "edge":
            voice_label = st.selectbox("Narrator", list(VOICES), key="audio_voice")
            voice = VOICES[voice_label]
        else:
            st.info("Uses the default installed Windows voice.")
            voice = "windows-default"
    with speed_col:
        rate = st.selectbox(
            "Narration speed",
            ["-25%", "-10%", "+0%", "+15%", "+30%", "+50%"],
            index=2,
            key="audio_rate",
        )

    if engine == "edge":
        st.caption("Online narration requires internet. Your selected passage is sent to the Edge speech service.")
    else:
        st.caption("Offline narration is generated on this Windows computer. Voice languages depend on installed voices.")

    repair = st.checkbox(
        "Repair joined English words",
        value=True,
        key="audio_fix_spaces",
        help="Best-effort repair of missing spaces. Check the editable text for technical terms.",
    )
    if mode == "Selected PDF(s)":
        if not st.session_state.document_text:
            st.info("Upload PDFs and select a valid source in the sidebar, or switch to Paste text.")
            st.stop()
        source_key = st.session_state.document_id
        cache_key = (source_key, repair)
        cached = st.session_state.audio_text_cache
        if cached is None or cached[0] != cache_key:
            prepared = prepare_text(st.session_state.document_text)
            if repair:
                try:
                    prepared = repair_english_spacing(prepared)
                except ImportError:
                    st.warning("Install wordninja to enable automatic English spacing repair.")
            st.session_state.audio_text_cache = (cache_key, prepared)
        parts = split_into_parts(st.session_state.audio_text_cache[1], limit)
        if not parts:
            st.warning("No readable text for narration.")
            st.stop()
        part_index = st.selectbox(
            "Audiobook part",
            list(range(len(parts))),
            format_func=lambda i: f"Part {i + 1} of {len(parts)}",
            key=f"audio_part_v2_{source_key}_{limit}_{repair}",
        )
        st.caption("Review the extracted text. For long notes, select each part and download it separately.")
        editor_key = f"audio_editor_v2_{source_key}_{limit}_{part_index}_{repair}"
        default_text = parts[part_index]
        editor_label = "Text to narrate (editable)"
    else:
        source_key = "pasted"
        part_index = 0
        editor_key = "audio_pasted_notes_v2"
        default_text = ""
        editor_label = "Paste study notes"
        st.caption("No PDF needed. Paste a passage up to the selected character limit.")

    # A form submits the current text together with the generate click.
    # Never disable the submit button because an earlier rerun saw empty text.
    with st.form("audio_generate_form", clear_on_submit=False):
        text = st.text_area(
            editor_label, value=default_text, height=220, key=editor_key,
            placeholder="Enter study notes here...",
        )
        submitted = st.form_submit_button("Generate Audiobook", type="primary")
    text = text.strip()
    if mode == "Paste text" and repair:
        try:
            text = repair_english_spacing(text)
        except ImportError:
            if submitted:
                st.warning("Install wordninja for automatic spacing repair; using pasted text.")
    st.caption(f"{len(text):,} / {limit:,} characters • {len(text.split()):,} words")

    fingerprint = hashlib.sha256(
        (engine + "\0" + voice + "\0" + rate + "\0" + source_key + "\0" + text).encode("utf-8")
    ).hexdigest()
    if submitted:
        if not text:
            st.warning("Enter text first.")
        elif len(text) > limit:
            st.warning(f"Shorten this passage to {limit:,} characters, or select a larger part size.")
        elif st.session_state.audio_requests >= 30:
            st.warning("Audio request limit reached for this session.")
        else:
            st.session_state.audio_requests += 1
            st.session_state.audiobook_result = None
            try:
                with st.spinner("Generating a short narration part..."):
                    audio_bytes, media_type, extension = generate_audiobook(text, voice, rate, engine)
                st.session_state.audiobook_result = {
                    "data": audio_bytes,
                    "media_type": media_type,
                    "filename": f"edumind-audiobook-part-{part_index + 1}.{extension}",
                    "fingerprint": fingerprint,
                }
                st.success("Audiobook generated. Press Play below to listen.")
            except AudiobookError as exc:
                st.error(str(exc))
            except Exception:
                st.error("Audiobook generation failed. Try a shorter passage.")

    result = st.session_state.audiobook_result
    if result and result["fingerprint"] == fingerprint:
        st.audio(result["data"], format=result["media_type"])
        st.download_button(
            "Download audiobook",
            data=result["data"],
            file_name=result["filename"],
            mime=result["media_type"],
            key="audio_download",
        )
        if st.button("Clear generated audio", key="audio_clear"):
            st.session_state.audiobook_result = None
            st.rerun()
    elif result:
        st.info("The text or narration settings changed. Generate audio again for this selection.")
    st.caption(f"Audio requests: {st.session_state.audio_requests}/30 this session.")

# ==========================================
# STUDY LIBRARY
# ==========================================
elif page == "Study Library":
    st.header("📚 My Study Library")
    st.caption("Saved in your private browser session. Closing or reloading the session can clear this library.")
    try:
        documents = db.get_documents()
    except Exception as e:
        st.error("Unable to load Study Library.")

        st.stop()
    if not documents:
        st.info(
            "Your library is empty. Upload a PDF " "and generate study materials first."
        )
    else:
        library = []
        for document in documents:
            quizzes = db.get_quizzes(document["id"])
            flashcard_sets = db.get_flashcards(document["id"])
            library.append(
                {"document": document, "quizzes": quizzes, "flashcards": flashcard_sets}
            )
        # Library statistics
        total_quizzes = sum(len(item["quizzes"]) for item in library)
        total_flashcards = sum(
            len(card_set["cards"])
            for item in library
            for card_set in item["flashcards"]
        )
        col1, col2, col3 = st.columns(3)
        col1.metric("Documents", len(documents))
        col2.metric("Saved Quizzes", total_quizzes)
        col3.metric("Flashcards", total_flashcards)
        st.divider()
        # Search documents
        search = st.text_input("Search documents", placeholder="Enter document name...")
        matching_documents = [
            item
            for item in library
            if search.lower().strip() in item["document"]["file_name"].lower()
        ]
        if not matching_documents:
            st.info("No matching documents found.")
        for item in matching_documents:
            document = item["document"]
            quizzes = item["quizzes"]
            flashcard_sets = item["flashcards"]
            with st.container(border=True):
                st.subheader(f"📄 {document['file_name']}")
                st.caption(f"Uploaded: " f"{document['created_at']} UTC")
                col1, col2 = st.columns(2)
                col1.metric("Quizzes", len(quizzes))
                col2.metric(
                    "Flashcards",
                    sum(len(card_set["cards"]) for card_set in flashcard_sets),
                )
                # Saved quizzes
                with st.expander("📝 View Saved Quizzes"):
                    if not quizzes:
                        st.info("No saved quizzes.")
                    for quiz in quizzes:
                        st.markdown(
                            f"**Quiz #{quiz['id']} — " f"{quiz['difficulty']}**"
                        )
                        st.caption(f"Questions: {quiz['total']}")
                        st.caption(f"Created: " f"{quiz['created_at']} UTC")
                        if quiz["score"] is not None:
                            percentage = quiz["score"] / quiz["total"] * 100
                            st.success(
                                f"Score: {quiz['score']}/"
                                f"{quiz['total']} "
                                f"({percentage:.0f}%)"
                            )
                        else:
                            st.warning("Not attempted yet.")
                        for i, question in enumerate(quiz["questions"], start=1):
                            st.markdown(f"**Q{i}. " f"{question['question']}**")
                            for letter, option in zip("ABCD", question["options"]):
                                st.write(f"{letter}. {option}")
                            correct = question["correct_answer"]
                            correct_index = "ABCD".index(correct)
                            st.success(
                                f"Correct answer: "
                                f"{correct}. "
                                f"{question['options'][correct_index]}"
                            )
                            st.caption(question["explanation"])
                        st.divider()
                # Saved flashcards
                with st.expander("🗂️ View Saved Flashcards"):
                    if not flashcard_sets:
                        st.info("No saved flashcards.")
                    for card_set in flashcard_sets:
                        st.markdown(f"**Flashcard Set " f"#{card_set['id']}**")
                        st.caption(f"Created: " f"{card_set['created_at']} UTC")
                        for i, card in enumerate(card_set["cards"], start=1):
                            st.markdown(f"**{i}. " f"{card['question']}**")
                            st.write(card["answer"])
                        st.divider()

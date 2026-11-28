import json
import os
import sqlite3
from datetime import datetime
import streamlit as st
model="gemini-3.5-flash-lite",
from google import genai
from google.genai import types
from PIL import Image
from pypdf import PdfReader
# Page configuration
st.set_page_config(
    page_title="AI Study Buddy - Notes to Quiz",
    page_icon="📚",
    layout="wide",
)

OPENAI_API_KEY="AQ.Ab8RN6L2U7lV_a-zfg7nNteNf6Lj23OGcFWJPJQUQZiiy9QlOw"

# Load environment variables safely (.env file se API key read karega)


DB_PATH = "study_history.db"
MODEL_NAME = "gemini-3.5-flash"


# ---------------- DATABASE SETUP (Quiz History & Progress) ---------------- #
def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        """
        CREATE TABLE IF NOT EXISTS quiz_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            topic TEXT NOT NULL,
            difficulty TEXT NOT NULL,
            language TEXT NOT NULL,
            score INTEGER NOT NULL,
            total INTEGER NOT NULL,
            percentage REAL NOT NULL
        )
        """
    )
    conn.commit()
    conn.close()


def save_quiz_result(topic, difficulty, language, score, total):
    percentage = round((score / total) * 100, 1) if total > 0 else 0.0
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO quiz_history (timestamp, topic, difficulty, language, score, total, percentage)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            datetime.now().strftime("%Y-%m-%d %H:%M"),
            topic.strip() or "General Notes",
            difficulty,
            language,
            score,
            total,
            percentage,
        ),
    )
    conn.commit()
    conn.close()


def fetch_history():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM quiz_history ORDER BY id DESC")
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


def fetch_topic_progress():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT
            topic AS Topic,
            COUNT(*) AS Attempts,
            ROUND(AVG(percentage), 1) AS Avg_Score_Pct,
            MAX(percentage) AS Best_Score_Pct
        FROM quiz_history
        GROUP BY topic
        ORDER BY Avg_Score_Pct DESC
        """
    )
    rows = [dict(r) for r in cursor.fetchall()]
    conn.close()
    return rows


# ---------------- HELPER FUNCTIONS ---------------- #
def extract_text_from_pdf(uploaded_file):
    reader = PdfReader(uploaded_file)
    pages_text = []
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text()
        if text and text.strip():
            pages_text.append(f"--- Page {idx} ---\n{text.strip()}")
    return "\n\n".join(pages_text), len(reader.pages)


def get_gemini_client():
    if not OPENAI_API_KEY:
        st.error(
            "GEMINI_API_KEY nahi mili. Apne project folder mein .env file banakar "
            "GEMINI_API_KEY=your_key add karein."
        )
        st.stop()
    return genai.Client(api_key=OPENAI_API_KEY)


def build_language_instruction(language):
    if language == "Hindi":
        return "Write the entire output in clear, natural Hindi (Devanagari script). Technical terms can stay in English in brackets if helpful."
    if language == "Bilingual (Hindi + English)":
        return "Write the output bilingually: give clear English points along with simple Hindi explanation so students can revise easily."
    return "Write the entire output in clear, simple English."


def generate_summary(client, text_content, images, language, page_count):
    lang_rule = build_language_instruction(language)
    prompt = f"""
You are an expert exam-revision tutor for students.
Task: Convert the provided study material (text and/or handwritten note images) into a MEDIUM-LENGTH structured revision summary.

Length & Detail Rules:
- Do NOT make it overly brief (avoid a tiny 5-line summary) and do NOT copy the whole text.
- Aim for roughly 25% to 30% of the original depth (for example, a 50-page PDF should condense into a solid 10-15 page equivalent structured revision guide).
- Source info: approximately {page_count} page(s)/image(s).

Structure the summary cleanly in Markdown with:
1. Overview / Core Theme
2. Section-wise Detailed Revision Notes (with headings, bullet points, bold key terms)
3. Important Definitions, Formulas, Dates, or Facts
4. High-Yield Exam Takeaways

Language rule: {lang_rule}
"""
    contents = [prompt]
    if text_content:
        contents.append(f"STUDY NOTES TEXT:\n{text_content}")
    if images:
        contents.extend(images)

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=contents,
        config=types.GenerateContentConfig(temperature=0.3),
    )
    return response.text


def generate_quiz_and_flashcards(
    client, text_content, images, language, difficulty, num_questions, num_flashcards=12
):
    lang_rule = build_language_instruction(language)
    prompt = f"""
You are an AI Study Assistant creating exam practice material from the provided notes/images.
{lang_rule}

Generate strictly valid JSON with TWO keys: "quiz" and "flashcards".

1. "quiz": A list of exactly {num_questions} multiple-choice questions at "{difficulty}" difficulty level.
   - Easy: direct recall, definitions, basic concepts.
   - Medium: conceptual understanding, comparisons, short application.
   - Hard: tricky exam-style, multi-concept reasoning, edge cases.
   Each item must have:
   - "question": string
   - "options": array of exactly 4 distinct strings
   - "correct_index": integer (0, 1, 2, or 3 matching the right option in "options")
   - "explanation": concise explanation of why the correct option is right

2. "flashcards": A list of {num_flashcards} high-value revision flashcards.
   Each item must have:
   - "front": short question, term, or concept prompt
   - "back": crisp, memorable answer or definition

Return ONLY raw JSON matching this exact structure:
{{
  "quiz": [
    {{
      "question": "...",
      "options": ["...", "...", "...", "..."],
      "correct_index": 0,
      "explanation": "..."
    }}
  ],
  "flashcards": [
    {{
      "front": "...",
      "back": "..."
    }}
  ]
}}
"""
    contents = [prompt]
    if text_content:
        contents.append(f"STUDY NOTES TEXT:\n{text_content}")
    if images:
        contents.extend(images)

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.4,
        ),
    )

    raw_text = response.text.strip()
    if raw_text.startswith("```"):
        raw_text = raw_text.strip("`").replace("json", "", 1).strip()

    data = json.loads(raw_text)
    return data.get("quiz", []), data.get("flashcards", [])


# ---------------- SESSION STATE INIT ---------------- #
init_db()

defaults = {
    "summary": "",
    "quiz": [],
    "flashcards": [],
    "quiz_submitted": False,
    "quiz_score": 0,
    "card_index": 0,
    "show_card_answer": False,
    "active_topic": "General Notes",
    "active_difficulty": "Medium",
    "active_language": "English",
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ---------------- SIDEBAR CONTROLS ---------------- #
with st.sidebar:
    st.title("⚙️ Study Settings")
    topic_name = st.text_input(
        "Topic / Chapter Name",
        placeholder="e.g., Thermodynamics, Indian Polity",
    )
    language = st.selectbox(
        "Output Language",
        ["English", "Hindi", "Bilingual (Hindi + English)"],
    )
    difficulty = st.select_slider(
        "Quiz Difficulty Level",
        options=["Easy", "Medium", "Hard"],
        value="Medium",
    )
    num_questions = st.slider(
        "Number of Quiz Questions",
        min_value=5,
        max_value=20,
        value=15,
    )
    num_flashcards = st.slider(
        "Number of Flashcards",
        min_value=5,
        max_value=20,
        value=10,
    )
    st.divider()
    st.caption(
        "Tip: 50-page PDF ke liye summary medium length (approx 25-30%) mein generate hogi taaki exam revision fast aur complete ho."
    )


# ---------------- MAIN UI ---------------- #
st.title("📚 AI Study Buddy: Notes to Quiz Generator")
st.write(
    "Apne PDF notes, handwritten notes ki photos, ya text upload karein — medium-length revision notes, 15-20 practice questions aur flashcards turant banaiye."
)

# Input Area
input_mode = st.radio(
    "Notes Input Method chunein:",
    ["Upload PDF", "Handwritten Notes (Images)", "Paste Text"],
    horizontal=True,
)

extracted_text = ""
uploaded_images = []
page_count = 1

if input_mode == "Upload PDF":
    pdf_file = st.file_uploader("Apna PDF upload karein", type=["pdf"])
    if pdf_file is not None:
        extracted_text, page_count = extract_text_from_pdf(pdf_file)
        if extracted_text:
            st.success(
                f"PDF successfully read! Pages: {page_count} | Characters: {len(extracted_text):,}"
            )
        else:
            st.warning(
                "Is PDF mein selectable text nahi mila (ye scanned PDF ho sakti hai). "
                "Scanned pages ki photos 'Handwritten Notes (Images)' option mein upload karein."
            )

elif input_mode == "Handwritten Notes (Images)":
    img_files = st.file_uploader(
        "Handwritten notes ki clear photos upload karein (multiple images allowed)",
        type=["png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )
    if img_files:
        uploaded_images = [Image.open(img) for img in img_files]
        page_count = len(uploaded_images)
        st.success(f"{page_count} handwritten note image(s) ready hain.")
        with st.expander("Uploaded Images Preview"):
            cols = st.columns(min(3, len(uploaded_images)))
            for idx, img in enumerate(uploaded_images):
                cols[idx % 3].image(img, caption=f"Page {idx + 1}", use_container_width=True)

else:
    extracted_text = st.text_area(
        "Apne notes yahan paste karein:",
        height=220,
        placeholder="Apna chapter text ya notes yahan paste karein...",
    )
    page_count = max(1, len(extracted_text) // 2500)

# Generate Button
if st.button("🚀 Generate Revision Summary, Quiz & Flashcards", type="primary", use_container_width=True):
    if not extracted_text.strip() and not uploaded_images:
        st.error("Pehle koi PDF, handwritten image, ya text provide karein.")
    else:
        client = get_gemini_client()
        final_topic = topic_name.strip() or (
            pdf_file.name.replace(".pdf", "") if input_mode == "Upload PDF" and pdf_file else "General Notes"
        )

        with st.spinner("Step 1/2: Medium-length revision summary ban rahi hai..."):
            try:
                summary_md = generate_summary(
                    client, extracted_text, uploaded_images, language, page_count
                )
            except Exception as e:
                st.error(f"Summary generate karne mein error aaya: {e}")
                st.stop()

        with st.spinner(f"Step 2/2: {num_questions} {difficulty} questions aur flashcards ban rahe hain..."):
            try:
                quiz_data, flashcard_data = generate_quiz_and_flashcards(
                    client,
                    extracted_text,
                    uploaded_images,
                    language,
                    difficulty,
                    num_questions,
                    num_flashcards,
                )
            except Exception as e:
                st.error(f"Quiz/Flashcards generate karne mein error aaya: {e}")
                st.stop()

        st.session_state.summary = summary_md
        st.session_state.quiz = quiz_data
        st.session_state.flashcards = flashcard_data
        st.session_state.quiz_submitted = False
        st.session_state.quiz_score = 0
        st.session_state.card_index = 0
        st.session_state.show_card_answer = False
        st.session_state.active_topic = final_topic
        st.session_state.active_difficulty = difficulty
        st.session_state.active_language = language

        st.success("Taiyaar hai! Neeche tabs mein Summary, Quiz aur Flashcards check karein.")


# ---------------- OUTPUT TABS ---------------- #
tab_summary, tab_quiz, tab_flashcards, tab_history = st.tabs(
    ["📝 Revision Summary", "🧠 Practice Quiz", "🃏 Flashcards", "📊 Quiz History & Progress"]
)

# TAB 1: SUMMARY
with tab_summary:
    if st.session_state.summary:
        st.download_button(
            label="⬇️ Download Summary (.md)",
            data=st.session_state.summary,
            file_name=f"{st.session_state.active_topic.replace(' ', '_')}_summary.md",
            mime="text/markdown",
        )
        st.markdown(st.session_state.summary)
    else:
        st.info("Notes upload karke 'Generate' par click karein — summary yahan dikhegi.")

# TAB 2: INTERACTIVE QUIZ
with tab_quiz:
    quiz_list = st.session_state.quiz
    if not quiz_list:
        st.info("Quiz generate hone ke baad yahan attempt kar sakte hain.")
    else:
        st.subheader(
            f"Topic: {st.session_state.active_topic} | Difficulty: {st.session_state.active_difficulty} | Language: {st.session_state.active_language}"
        )

        with st.form("quiz_form"):
            user_choices = {}
            for idx, q in enumerate(quiz_list):
                st.markdown(f"Q{idx + 1}. {q['question']}")
                user_choices[idx] = st.radio(
                    f"Select answer for Q{idx + 1}",
                    options=q["options"],
                    index=None,
                    key=f"quiz_q_{idx}",
                    label_visibility="collapsed",
                )
                st.divider()

            submitted = st.form_submit_button("✅ Submit Quiz & Check Answers", type="primary")

        if submitted:
            score = 0
            for idx, q in enumerate(quiz_list):
                correct_opt = q["options"][q["correct_index"]]
                if user_choices[idx] == correct_opt:
                    score += 1

            st.session_state.quiz_score = score
            if not st.session_state.quiz_submitted:
                save_quiz_result(
                    st.session_state.active_topic,
                    st.session_state.active_difficulty,
                    st.session_state.active_language,
                    score,
                    len(quiz_list),
                )
                st.session_state.quiz_submitted = True

        if st.session_state.quiz_submitted:
            total_q = len(quiz_list)
            score = st.session_state.quiz_score
            pct = round((score / total_q) * 100, 1)

            st.success(f"Final Score: {score} / {total_q} ({pct}%) — History mein save ho gaya!")

            st.markdown("### Detailed Answer Review")
            for idx, q in enumerate(quiz_list):
                selected = st.session_state.get(f"quiz_q_{idx}")
                correct_opt = q["options"][q["correct_index"]]

                if selected == correct_opt:
                    st.success(f"Q{idx + 1}: Sahi! — {q['question']}\n\nAapka answer: {selected}")
                else:
                    st.error(
                        f"Q{idx + 1}: Galat! — {q['question']}\n\n"
                        f"Aapka answer: {selected or 'Not Attempted'} | Sahi answer: {correct_opt}"
                    )
                st.caption(f"Explanation: {q.get('explanation', '')}")

# TAB 3: FLASHCARDS
with tab_flashcards:
    cards = st.session_state.flashcards
    if not cards:
        st.info("Generate button dabane ke baad flashcards yahan dikhenge.")
    else:
        idx = st.session_state.card_index
        current_card = cards[idx]

        st.progress((idx + 1) / len(cards), text=f"Flashcard {idx + 1} of {len(cards)}")

        with st.container(border=True):
            st.markdown("#### Front (Concept / Question)")
            st.markdown(f"### {current_card['front']}")

            if st.session_state.show_card_answer:
                st.divider()
                st.markdown("#### Back (Answer)")
                st.info(current_card["back"])

        col1, col2, col3 = st.columns([1, 2, 1])
        with col1:
            if st.button("⬅️ Previous", disabled=(idx == 0), use_container_width=True):
                st.session_state.card_index -= 1
                st.session_state.show_card_answer = False
                st.rerun()
        with col2:
            btn_label = "🙈 Hide Answer" if st.session_state.show_card_answer else "👁️ Flip / Show Answer"
            if st.button(btn_label, type="primary", use_container_width=True):
                st.session_state.show_card_answer = not st.session_state.show_card_answer
                st.rerun()
        with col3:
            if st.button("Next ➡️", disabled=(idx == len(cards) - 1), use_container_width=True):
                st.session_state.card_index += 1
                st.session_state.show_card_answer = False
                st.rerun()

# TAB 4: QUIZ HISTORY & TOPIC-WISE PROGRESS
with tab_history:
    history_rows = fetch_history()
    if not history_rows:
        st.info("Abhi tak koi quiz attempt nahi hua hai. Ek quiz submit karein, history yahan track hogi.")
    else:
        total_attempts = len(history_rows)
        avg_pct = round(sum(r["percentage"] for r in history_rows) / total_attempts, 1)
        best_pct = max(r["percentage"] for r in history_rows)

        m1, m2, m3 = st.columns(3)
        m1.metric("Total Quizzes Attempted", total_attempts)
        m2.metric("Average Score", f"{avg_pct}%")
        m3.metric("Best Score", f"{best_pct}%")

        st.subheader("Topic-wise Progress")
        topic_stats = fetch_topic_progress()
        st.dataframe(topic_stats, use_container_width=True, hide_index=True)

        st.subheader("Recent Quiz Attempts")
        st.dataframe(history_rows, use_container_width=True, hide_index=True)

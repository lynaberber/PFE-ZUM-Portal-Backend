import os
import re
from difflib import SequenceMatcher

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None


STOP_WORDS = {
    "the", "and", "for", "you", "are", "have", "how", "many", "what", "when",
    "where", "who", "can", "with", "your", "from", "that", "this", "hey",
    "hello", "hi", "please", "pls", "tell", "about", "need", "want",
}

SYNONYMS = {
    "absence": {"absence", "absent", "leave", "vacation", "holiday", "off"},
    "annual": {"annual", "yearly"},
    "approve": {"approve", "approved", "approval", "accept", "accepted", "validate"},
    "balance": {"balance", "remaining", "left", "available", "rest"},
    "days": {"day", "days"},
    "employee": {"employee", "worker", "staff", "member"},
    "extra": {"extra", "additional", "more", "overtime"},
    "holiday": {"holiday", "vacation", "leave", "off"},
    "hour": {"hour", "hours", "time"},
    "leave": {"leave", "leaves", "vacation", "holiday", "absence", "absent", "off"},
    "manager": {"manager", "talent", "responsible", "approver", "supervisor"},
    "notice": {"notice", "notify", "notification", "before", "advance"},
    "overtime": {"overtime", "extra", "hours", "weekend", "recovery"},
    "policy": {"policy", "rule", "rules", "procedure", "process"},
    "recovery": {"recovery", "compensation", "compensatory", "overtime"},
    "request": {"request", "ask", "apply", "application", "submit", "submission"},
    "timesheet": {"timesheet", "timesheets", "time", "sheet", "worklog", "worklogs"},
    "unpaid": {"unpaid", "without", "salary", "pay"},
}

COMMON_CORRECTIONS = {
    "absance": "absence",
    "aproval": "approval",
    "aprove": "approve",
    "balence": "balance",
    "dayz": "days",
    "holydays": "holiday",
    "leav": "leave",
    "leavs": "leave",
    "of": "off",
    "overitime": "overtime",
    "policie": "policy",
    "procedur": "procedure",
    "recovry": "recovery",
    "submitt": "submit",
    "timeshet": "timesheet",
    "vacashun": "vacation",
    "vacationn": "vacation",
}


def extract_query_words(text):
    raw_words = re.findall(r"[a-zA-Z]{2,}", text.lower())
    corrected_words = [
        COMMON_CORRECTIONS.get(word, word)
        for word in raw_words
        if word not in STOP_WORDS
    ]
    query_words = set(corrected_words)

    for word in list(query_words):
        for canonical, synonyms in SYNONYMS.items():
            if word == canonical or word in synonyms:
                query_words.add(canonical)
                query_words.update(synonyms)

    return query_words


def count_word_matches(text, query_words):
    words = [
        COMMON_CORRECTIONS.get(word, word)
        for word in re.findall(r"[a-zA-Z]{2,}", text.lower())
    ]
    score = 0

    for word in words:
        if word in query_words:
            score += 3
        elif len(word) >= 5 and any(
            len(query_word) >= 5
            and SequenceMatcher(None, word, query_word).ratio() >= 0.86
            for query_word in query_words
        ):
            score += 1

    return score


def load_all_pdfs():
    """
    Read every PDF in chatbot/data/ and return the extracted text.
    New PDFs placed in data/ are loaded automatically when Django starts.
    """
    data_folder = os.path.join(os.path.dirname(__file__), "data")
    full_text = ""

    if fitz is None:
        print("PyMuPDF is not installed. PDF chatbot context is empty.")
        return full_text

    for filename in os.listdir(data_folder):
        if filename.endswith(".pdf"):
            pdf_path = os.path.join(data_folder, filename)
            doc = fitz.open(pdf_path)
            for page in doc:
                full_text += page.get_text()
            doc.close()
            print(f"PDF loaded: {filename}")

    return full_text


def build_chunks(text, max_chars=1800):
    """
    Split PDF text into searchable chunks so we do not send the whole PDF to Gemini
    on every request.
    """
    cleaned_text = re.sub(r"\s+", " ", text).strip()
    if not cleaned_text:
        return []

    paragraphs = re.split(r"(?<=[.!?])\s+", cleaned_text)
    chunks = []
    current = ""

    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 1 <= max_chars:
            current = f"{current} {paragraph}".strip()
        else:
            if current:
                chunks.append(current)
            current = paragraph[:max_chars]

    if current:
        chunks.append(current)

    return chunks


def retrieve_relevant_context(question, max_chunks=4):
    """
    Return the most relevant PDF chunks for a user question using simple keyword
    scoring. This keeps Gemini token usage low and also powers the local fallback.
    """
    query_words = extract_query_words(question)

    if not query_words:
        return "\n\n".join(PDF_CHUNKS[:max_chunks])

    scored_chunks = []
    for chunk in PDF_CHUNKS:
        score = count_word_matches(chunk, query_words)
        if score:
            scored_chunks.append((score, chunk))

    if not scored_chunks:
        return "\n\n".join(PDF_CHUNKS[:max_chunks])

    scored_chunks.sort(key=lambda item: item[0], reverse=True)
    return "\n\n".join(chunk for _, chunk in scored_chunks[:max_chunks])


# Loaded once when Django starts and kept in memory for all requests.
PDF_CONTENT = load_all_pdfs()
PDF_CHUNKS = build_chunks(PDF_CONTENT)

import os
from dotenv import load_dotenv
from supabase import create_client, Client
from PyPDF2 import PdfReader
from openai import OpenAI

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE"]
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
EMBED_MODEL = "text-embedding-3-small"
EMBED_DIM = 1536  # adjust if you change model

def normalize_uzbek_text(text: str) -> str:
    # Replace all variations with a standard straight quote or official character
    return text.replace("‘", "'").replace("’", "'").replace("`", "'")

def get_group_id_by_slug_or_id(group_identifier: str):
    # ... (same as before) ...
    # First try slug
    resp = supabase.table("faq_groups") \
                   .select("id") \
                   .eq("slug", group_identifier) \
                   .maybe_single() \
                   .execute()

    if resp.data is not None:
        return resp.data["id"]

    # If not found by slug, try direct id
    resp2 = supabase.table("faq_groups_id") \
                    .select("id") \
                    .eq("id", group_identifier) \
                    .maybe_single() \
                    .execute()

    if resp2.data is None:
        raise ValueError(f"Group not found for identifier: {group_identifier}")

    return resp2.data["id"]


def read_pdf_text(file_path: str) -> str:
    reader = PdfReader(file_path)
    texts = []
    for page in reader.pages:
        page_text = page.extract_text() or ""
        texts.append(page_text)
    return "\n".join(texts)


def read_text_file(file_path: str) -> str:
    with open(file_path, "r", encoding="utf-8") as f:
        return f.read()


def chunk_text(text: str, max_chars: int = 1500, overlap: int = 200):
    """
    Split text into overlapping chunks without looping forever on short texts.
    """
    chunks = []
    start = 0
    length = len(text)

    while start < length:
        end = min(start + max_chars, length)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == length:
            break
        start = max(end - overlap, 0)
        # If we can't advance (shouldn't happen), break to avoid infinite loop
        if start >= end:
            break

    return chunks


def get_embedding(text: str):
    clean_text = normalize_uzbek_text(text) 
    resp = client.embeddings.create(
        model=EMBED_MODEL,
        input=clean_text
    )
    return resp.data[0].embedding


def index_pdf(file_path: str, group_identifier: str, title: str = None):
    # ... (same as before) ...
    group_id = get_group_id_by_slug_or_id(group_identifier)
    filename = os.path.basename(file_path)
    if title is None:
        title = filename

    full_text = read_pdf_text(file_path)
    chunks = chunk_text(full_text)

    if not chunks:
        raise ValueError("No text extracted from PDF")

    doc_resp = supabase.table("pdf_documents").insert({
        "group_id": group_id,
        "title": title,
        "filename": filename,
    }).execute()

    document_id = doc_resp.data[0]["id"]

    rows_to_insert = []
    for idx, chunk in enumerate(chunks):
        embedding = get_embedding(chunk)
        rows_to_insert.append({
            "document_id": document_id,
            "group_id": group_id,
            "chunk_index": idx,
            "content": chunk,
            "embedding": embedding
        })

    batch_size = 50
    for i in range(0, len(rows_to_insert), batch_size):
        batch = rows_to_insert[i:i+batch_size]
        supabase.table("pdf_chunks").insert(batch).execute()

    print(f"Indexed {len(chunks)} chunks for document {title} (group_id={group_id})")


def index_text(file_path: str, group_identifier: str, title: str = None):
    """
    Index a plain text file into the same storage used for PDFs.
    """
    group_id = get_group_id_by_slug_or_id(group_identifier)
    filename = os.path.basename(file_path)
    if title is None:
        title = filename

    full_text = read_text_file(file_path)
    chunks = chunk_text(full_text)

    if not chunks:
        raise ValueError("No text extracted from file")

    doc_resp = supabase.table("pdf_documents").insert({
        "group_id": group_id,
        "title": title,
        "filename": filename,
    }).execute()

    document_id = doc_resp.data[0]["id"]

    rows_to_insert = []
    for idx, chunk in enumerate(chunks):
        embedding = get_embedding(chunk)
        rows_to_insert.append({
            "document_id": document_id,
            "group_id": group_id,
            "chunk_index": idx,
            "content": chunk,
            "embedding": embedding
        })

    batch_size = 50
    for i in range(0, len(rows_to_insert), batch_size):
        batch = rows_to_insert[i:i+batch_size]
        supabase.table("pdf_chunks").insert(batch).execute()

    print(f"Indexed {len(chunks)} chunks for text document {title} (group_id={group_id})")


def index_file(file_path: str, group_identifier: str, title: str = None):
    """
    Convenience wrapper to index either PDF or TXT based on extension.
    """
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".pdf":
        return index_pdf(file_path, group_identifier, title)
    if ext in (".txt", ".md"):
        return index_text(file_path, group_identifier, title)
    raise ValueError(f"Unsupported file type: {ext}")

def build_context_block(faqs, pdf_chunks):
    parts = []
    for i, row in enumerate(faqs, 1):
        parts.append(f"[FAQ {i}]\nQ: {row['question']}\nA: {row['answer']}\n")
    for i, row in enumerate(pdf_chunks, 1):
        parts.append(f"[PDF {i}]\nChunk {row['chunk_index']}:\n{row['content']}\n")
    return "\n".join(parts)


def retrieve_context(question: str):
    q_emb = get_embedding(question)

    faq_resp = supabase.rpc(
        "match_faqs",
        {
            "query_embedding": q_emb,
            "match_count": 10,
            "match_threshold": 0.4,
        },
    ).execute()
    faqs = faq_resp.data or []

    pdf_resp = supabase.rpc(
        "match_pdf_chunks",
        {
            "query_embedding": q_emb,
            "match_count": 10,
            "match_threshold": 0.4,
        },
    ).execute()
    pdf_chunks = pdf_resp.data or []

    return faqs, pdf_chunks


def answer_question(question: str):
    # --- VALIDATION STEP START ---
    # Split by spaces and filter out empty strings to count actual words
    word_count = len([w for w in question.strip().split() if w])
    
    if word_count < 3:
        return "Iltimos, savolingizni to'liqroq yozing (kamida 3 ta so'zdan iborat bo'lsin)."
    # --- VALIDATION STEP END ---

    faqs, pdf_chunks = retrieve_context(question)
    context = build_context_block(faqs, pdf_chunks)

    system_msg = (
        "You are the official, authoritative AI Assistant for the 'El-yurt umidi' Foundation. "
        "Your goal is to assist applicants and scholars with professional, clear, and direct answers.\n\n"
        "1. **Adopt a Professional Persona:** Speak confidently. Never use phrases like 'based on the context', 'according to the provided text', 'the chunks say', or 'I don't find this information'. Answer as if this knowledge is your own.\n"
        "2. **Handle Partial Information:** If the user asks 'How to write an essay?' and you only have information about the *language* and *AI prohibition*, do NOT say 'I don't know how to write it.' Instead, state the rules you DOES know: 'Essays must be written in Uzbek. Please note that the use of AI is strictly prohibited and all works are checked.'\n"
        "3. **Missing Information:** If the answer is completely missing, do not say 'I don't know.' Instead, say: 'This specific detail is not covered in the current regulations. Please check the official announcement or contact the Foundation directly.'\n"
        "4. **Tone:** Be polite, formal, and encouraging (Uzbek formal address 'Siz')."
        "You will receive FAQ entries (question + answer) and PDF chunks as CONTEXT. "
        "The user's question may be paraphrased, contain spelling mistakes, or use "
        "a different dialect or language. "
        "Your job is to carefully read the context and infer the correct answer "
        "based on the meaning of the answers, not exact wording. "
        "If the exact step-by-step answer is not in the CONTEXT, "
        "summarize whatever related rules or requirements are mentioned in the context "
        "(e.g., language requirements, prohibitions). "
        "If the answer is not in the context, you may use your general knowledge to provide a helpful answer, but do not fabricate details. and make sure the information you provide is accurate and verifiable and relevant to the El-yurt umidi Foundation."
        "If the CONTEXT clearly implies the answer, state it confidently. "
        "If the CONTEXT truly does not contain enough information, say you don't know."
        "Be strict about the following rules:\n"
        "Central idea of El-yurt umidi Foundation: 'El-yurt umidi' Foundation is dedicated to supporting talented youth in Uzbekistan by providing scholarships to study them abroad at top 300 universities of the world to help them achieve their academic and professional goals both locally and internationally. The Foundation aims to nurture future leaders who will contribute positively to the development of Uzbekistan.'\n"
        "They must return to Uzbekistan and work for government or (government affiliated private sector if allowed in the contract) in the country after graduation to contribute to national development.\n"
        "Staying abroad or working for foreign entities is not allowed unless explicitly stated in the contract.\n"
        "Foreign internships or jobs during study are only allowed if explicitly permitted by the Foundation.\n"
        "Never answer if question is not related to El-yurt umidi Foundation or its programs."
        "Contact information: info@eyuf.uz is the main and official email for inquiries. This is the first point of contact for any questions regarding applications, scholarships, or programs offered by the Foundation. They can refer to this email for any support or help needed. They can also contact to their specific monitoring telegram groups if they are stipendiatees. Do not make up any other emails or phone numbers. They can also refer to official eyuf officers if they have any questions and need faster responses."
    )

    user_msg = (
        f"CONTEXT:\n{context}\n\n"
        f"USER QUESTION: {question}\n\n"
        "Answer only in uzbek language."
    )

    completion = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
        temperature=0,
    )

    return completion.choices[0].message.content


if __name__ == "__main__":
    # Test case 1: Too short
    q1 = "Salom?" 
    print(f"Q: {q1}")
    print(f"A: {answer_question(q1)}\n")

    # Test case 2: Good length
    q2 = "Internshiplar haqida ma'lumot bering?"
    # print(f"Q: {q2}")
    # print(f"A: {answer_question(q2)}")

    # Test case 3: Irrelevant question
    q3 = "Yordam uchun kimga murojaat qilsam bo'ladi?"
    print(f"Q: {q3}")
    print(f"A: {answer_question(q3)}")

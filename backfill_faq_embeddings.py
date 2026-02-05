import os
from dotenv import load_dotenv
from supabase import create_client, Client
from openai import OpenAI

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_SERVICE_ROLE"]  # service role key
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
EMBED_MODEL = "text-embedding-3-small"


def get_embeddings_batch(texts):
    """
    Get embeddings for a list of texts in a single API call.
    """
    resp = client.embeddings.create(
        model=EMBED_MODEL,
        input=texts
    )
    return [item.embedding for item in resp.data]


def fetch_faqs_without_embedding(limit=1000):
    """
    Get FAQ rows where embedding is NULL.
    """
    resp = (
        supabase.table("faqs")
        .select("id, question, answer")
        .is_("embedding", None)      # embedding IS NULL
        .limit(limit)
        .execute()
    )
    return resp.data or []


def backfill_faq_embeddings(batch_size=50):
    while True:
        rows = fetch_faqs_without_embedding(limit=batch_size)
        if not rows:
            print("No more rows without embeddings. Done.")
            break

        # 1) Build texts
        texts = []
        ids = []
        for row in rows:
            q = row.get("question") or ""
            a = row.get("answer") or ""
            text = f"{q}\n{a}".strip()
            if not text:
                # skip completely empty
                continue
            ids.append(row["id"])
            texts.append(text)

        if not texts:
            print("Found rows but they had empty question+answer. Skipping.")
            break

        # 2) Get embeddings in one call
        embeddings = get_embeddings_batch(texts)

        # 3) Update each row with its embedding
        for faq_id, emb in zip(ids, embeddings):
            supabase.table("faqs").update(
                {"embedding": emb}
            ).eq("id", faq_id).execute()

        print(f"Updated {len(ids)} FAQ rows with embeddings.")



if __name__ == "__main__":
    backfill_faq_embeddings(batch_size=50)

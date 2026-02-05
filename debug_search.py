# debug_search.py
from execute import get_embedding, supabase # Import from your file

query = "essay qanday yoziladi??"
embedding = get_embedding(query)

response = supabase.rpc("match_faqs", {
    "query_embedding": embedding,
    "match_count": 10,
    "match_threshold": 0.4 # Set extremely low just to see what comes back
}).execute()

print("--- Search Results ---")
for row in response.data:
    print(f"Score: {row['similarity']:.4f} | Q: {row['question']}")
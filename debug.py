import os
from anki.collection import Collection

# Define path to your database
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
COLLECTION_PATH = os.path.join(BASE_DIR, "db", "collection.anki2")

if not os.path.exists(COLLECTION_PATH):
    print(f"❌ ERROR: File not found at {COLLECTION_PATH}")
    exit()

print(f"Opening database at: {COLLECTION_PATH}")

try:
    # Open the collection
    col = Collection(COLLECTION_PATH)
    
    # Get Counts
    card_count = col.card_count()
    note_count = col.note_count()
    deck_count = len(col.decks.all_names_and_ids())
    
    print("\n--- DATABASE REPORT ---")
    print(f"Cards: {card_count}")
    print(f"Notes: {note_count}")
    print(f"Decks: {deck_count}")
    
    if deck_count > 0:
        print("\n--- DECK NAMES ---")
        for d in col.decks.all_names_and_ids():
            print(f"- [{d.id}] {d.name}")
            
    col.close()

except Exception as e:
    print(f"❌ Error reading database: {e}")

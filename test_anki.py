from anki.collection import Collection

# 1. Define the path to the database file
# We are using the COPY we made in Step 3
col_path = "db/collection.anki2"

try:
    # 2. Open the Collection
    print(f"Loading collection from {col_path}...")
    col = Collection(col_path)

    # 3. Print some stats
    card_count = col.card_count()
    print(f"Success! You have {card_count} cards in this collection.")

    # 4. Get a specific card (just to see data structure)
    # This gets a list of all Card IDs, then picks the first one
    card_ids = col.find_cards("")
    
    if card_ids:
        first_card_id = card_ids[0]
        card = col.get_card(first_card_id)
        
        print("\n--- Card Inspection ---")
        print(f"Card ID: {card.id}")
        print(f"Question HTML: {card.question()[:600]}...") # Print first 100 chars
        print(f"Answer HTML:   {card.answer()[:100]}...")
    
    # 5. Always close the collection
    col.close()

except Exception as e:
    print(f"Error: {e}")

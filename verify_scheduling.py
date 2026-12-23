import os
import shutil
from anki.collection import Collection

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
REAL_DB_PATH = os.path.join(DB_DIR, "collection.anki2")
TEST_DB_PATH = os.path.join(DB_DIR, "collection_test.anki2")

def format_card_stats(card):
    """Helper to cleanly format card scheduling metrics."""
    return (
        f"Queue: {card.queue} (0=New, 1=Learning, 2=Review, 3=DayLearning)\n"
        f"   Due: {card.due} (Depends on queue. Date/Time or position)\n"
        f"   Interval (ivl): {card.ivl} days\n"
        f"   Ease Factor: {card.factor / 10.0}%"
    )

def verify_scheduling():
    print(f"1. Creating a safe sandbox copy of the database...")
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
    shutil.copy2(REAL_DB_PATH, TEST_DB_PATH)
    
    # We must also copy the .anki2-wal and .anki2-shm files if they exist to prevent corruption
    for ext in ['-wal', '-shm']:
        if os.path.exists(REAL_DB_PATH + ext):
            shutil.copy2(REAL_DB_PATH + ext, TEST_DB_PATH + ext)

    print(f"2. Opening sandbox database at {TEST_DB_PATH}...")
    col = Collection(TEST_DB_PATH)

    try:
        # Get 2 due cards to test different ratings
        due_card_ids = col.find_cards("is:due")
        
        if len(due_card_ids) < 2:
            print("Not enough due cards to run the test. Need at least 2.")
            return
            
        card_a_id = due_card_ids[0]
        card_b_id = due_card_ids[1]

        print("\n--- TEST 1: Rating a card 'Good' (3) ---")
        card_a = col.get_card(card_a_id)
        print("BEFORE:")
        print(format_card_stats(card_a))
        
        import time
        card_a.timer_started = time.time() - 5.0 # Pretend it took 5 seconds
        col.sched.answerCard(card_a, 3)
        
        card_a_after = col.get_card(card_a_id)
        print("AFTER:")
        print(format_card_stats(card_a_after))


        print("\n--- TEST 2: Rating a card 'Again/Fail' (1) ---")
        card_b = col.get_card(card_b_id)
        print("BEFORE:")
        print(format_card_stats(card_b))
        
        import time
        card_b.timer_started = time.time() - 3.0 # Pretend it took 3 seconds
        col.sched.answerCard(card_b, 1)
        
        card_b_after = col.get_card(card_b_id)
        print("AFTER:")
        print(format_card_stats(card_b_after))

    finally:
        col.close()
        print("\n3. Cleaning up sandbox database...")
        os.remove(TEST_DB_PATH)
        for ext in ['-wal', '-shm']:
            if os.path.exists(TEST_DB_PATH + ext):
                os.remove(TEST_DB_PATH + ext)
        print("Done! Real database was untouched.")

if __name__ == '__main__':
    verify_scheduling()

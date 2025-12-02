import os
import sys
import json
import traceback
from anki.collection import Collection
from anki.sync import SyncOutput

# --- CONFIG ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
COLLECTION_PATH = os.path.join(DB_DIR, "collection.anki2")
CREDS_PATH = os.path.join(BASE_DIR, "anki_credentials.json")

def force_download():
    if not os.path.exists(CREDS_PATH):
        print(f"❌ Error: {CREDS_PATH} not found.")
        return

    with open(CREDS_PATH, 'r') as f:
        creds = json.load(f)

    if not os.path.exists(COLLECTION_PATH):
        print("Creating new collection container...")
        if not os.path.exists(DB_DIR):
            os.makedirs(DB_DIR)
    
    print(f"Opening database at {COLLECTION_PATH}...")
    col = Collection(COLLECTION_PATH)

    try:
        print(f"Authenticating as {creds['username']}...")
        auth = col.sync_login(creds['username'], creds['password'], None)
        
        if not auth:
            print("❌ Login failed.")
            return

        print("✅ Login successful.")
        
        # --- STEP 1: Handshake / Get Endpoint ---
        print("Performing initial sync handshake...")
        output = col.sync_collection(auth, True)
        
        # Check for Endpoint Redirect (CRITICAL)
        if output.new_endpoint:
            print(f"⚠️ Server requested redirect to: {output.new_endpoint}")
            auth.endpoint = output.new_endpoint
            
            # We might need to re-run sync_collection to get the USN now that we have the right server
            print("Re-trying sync handshake on new endpoint...")
            output = col.sync_collection(auth, True)
            
        print(f"Sync Required State: {output.required}")
        
        if output.required == SyncOutput.NO_CHANGES:
            print("✅ Collection is already in sync.")
            return

        # --- STEP 2: Execute Download ---
        print("⏳ STARTING DOWNLOAD...")
        
        col.backend.abort_sync()
        
        # Now that we have the correct endpoint in 'auth', we can try the download
        # We use 0 for server_usn as a "Fresh Download" request
        if hasattr(col, 'full_upload_or_download'):
            col.full_upload_or_download(
                auth=auth, 
                server_usn=0, 
                upload=False
            )
            print("✅ Database download complete.")
            
            # Reload
            print("Re-opening collection...")
            col.close()
            col = Collection(COLLECTION_PATH)
            print(f"Collection re-opened. Deck count: {len(col.decks.all_names_and_ids())}")
            
        else:
            print("❌ Method 'full_upload_or_download' not found.")
            return

        # --- STEP 3: Media ---
        print("⏳ Downloading Media...")
        col.sync_media(auth)
        print("✅ Media sync complete.")

    except Exception as e:
        print(f"❌ Error: {e}")
        traceback.print_exc()
    finally:
        col.close()
        print("Database closed.")

if __name__ == "__main__":
    force_download()

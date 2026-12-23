import os
import sys
import json
import traceback
import time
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
        
        # --- STEP 1: Server State ---
        print("Fetching sync status...")
        # We don't need detailed output here, just establishing the connection state
        output = col.sync_collection(auth, True)
        
        # Handle Redirects
        if output.new_endpoint:
            print(f"Server requested redirect to: {output.new_endpoint}")
            auth.endpoint = output.new_endpoint
        
        # Try to find USN
        server_usn = getattr(output, 'server_usn', 0)
        if server_usn == 0:
             # Fallback check
             try:
                 status = col.sync_status(auth)
                 server_usn = getattr(status, 'server_usn', 0)
             except:
                 pass

        # --- STEP 2: Force Database Download ---
        print("⏳ STARTING DATABASE DOWNLOAD...")
        col.backend.abort_sync()

        if hasattr(col, 'full_upload_or_download'):
            col.full_upload_or_download(
                auth=auth, 
                server_usn=server_usn, 
                upload=False
            )
            print("✅ Database download complete.")
            
            # Reload collection to see new data
            col.close()
            col = Collection(COLLECTION_PATH)
        else:
            print("❌ Method 'full_upload_or_download' not found.")
            return

        # --- STEP 3: Media Sync (WITH WAIT LOOP) ---
        print("⏳ Starting Media Download (This runs in background)...")
        col.sync_media(auth)
        
        # Loop until media sync is finished
        while True:
            # Check status
            status = col.media_sync_status()
            
            # Status usually has 'active', 'progress', 'total' fields
            # We print it to see progress
            sys.stdout.write(f"\rStatus: {status}")
            sys.stdout.flush()
            
            if not status.active:
                print("\nMedia sync finished!")
                break
                
            time.sleep(1)
            
        print("✅ Media sync complete.")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        traceback.print_exc()
    finally:
        col.close()
        print("Database closed.")

if __name__ == "__main__":
    force_download()

import os
import sys
import json
import atexit
import traceback
import time
from flask import Flask, render_template
from flask_socketio import SocketIO, emit
from anki.collection import Collection
from anki.sync import SyncOutput

# --- PATH CONFIGURATION ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")

COLLECTION_PATH = os.path.join(DB_DIR, "collection.anki2")
MEDIA_PATH = os.path.join(DB_DIR, "collection.media")
CREDS_PATH = os.path.join(BASE_DIR, "anki_credentials.json")

# --- BOOTSTRAP CHECKS ---
# 1. Ensure Database Directory Exists
if not os.path.exists(DB_DIR):
    if os.path.exists(CREDS_PATH):
        print(f"Creating database directory: {DB_DIR}")
        os.makedirs(DB_DIR)
    else:
        print(f"\nERROR: 'db' folder not found and no credentials provided.")
        print(f"Expected: {DB_DIR}")
        sys.exit(1)

# 2. Ensure Media Directory Exists
if not os.path.exists(MEDIA_PATH):
    os.makedirs(MEDIA_PATH)

# Initialize Flask
app = Flask(__name__, static_folder=MEDIA_PATH, static_url_path='')
app.config['SECRET_KEY'] = 'development_key'
socketio = SocketIO(app, cors_allowed_origins="*")

# Global Anki Objects
col = None
current_card = None

def sync_with_ankiweb(user, pw, is_new_db=False):
    """
    Performs sync logic handling redirects and full-sync requirements.
    If is_new_db is True, it FORCES a full download.
    Returns True if a Full Sync (Download) occurred and DB needs reloading.
    """
    print(f"Authenticating as {user}...")
    try:
        auth = col.sync_login(user, pw, None)
    except Exception as e:
        print(f"Login Error: {e}")
        return False
    
    if not auth:
        print("Login failed. Check credentials.")
        return False

    print("Login successful. Checking sync status...")

    try:
        # 1. Handshake / Probe (Checks for changes & redirects)
        output = col.sync_collection(auth, True)

        # 2. Handle Redirects
        if output.new_endpoint:
            print(f"Server requested redirect to: {output.new_endpoint}")
            auth.endpoint = output.new_endpoint
            # Re-run handshake on new server
            output = col.sync_collection(auth, True)

        print(f"Sync Required State: {output.required}")

        # 3. Check Sync State
        # We force full sync if this is a fresh DB, because incremental sync might be confused by empty state
        if output.required == SyncOutput.FULL_SYNC or output.required == 3 or is_new_db:
            print("Full Sync Required (or Fresh DB). Starting Download...")
            
            # Abort partial state
            col.backend.abort_sync()
            
            # Perform Full Download
            if hasattr(col, 'full_upload_or_download'):
                # We need the correct USN. If output didn't have it, we try to fetch status or default to 0.
                server_usn = getattr(output, 'server_usn', 0)
                if server_usn == 0:
                     # Fallback: Try getting status explicitly if we didn't get USN from sync_collection
                     try:
                         status = col.sync_status(auth)
                         server_usn = getattr(status, 'server_usn', 0)
                     except:
                         pass

                print(f"Executing download with USN: {server_usn}")
                
                col.full_upload_or_download(
                    auth=auth, 
                    server_usn=server_usn, 
                    upload=False # False = Download
                )
                print("Database download complete.")
                
                print("Syncing Media...")
                col.sync_media(auth)
                return True # Signal that we need a reload
            else:
                print("Error: Anki library missing full_upload_or_download method.")
                return False
                
        elif output.required == SyncOutput.NO_CHANGES:
            print("Collection is already in sync.")
            col.sync_media(auth)
            return False
            
        else:
            # Normal incremental sync happened
            print("Incremental sync complete.")
            col.sync_media(auth)
            return False

    except Exception as e:
        print(f"Sync process failed: {e}")
        traceback.print_exc()
        return False

def init_anki():
    global col
    try:
        # If DB file doesn't exist, Collection() creates a new empty one
        new_db_created = not os.path.exists(COLLECTION_PATH)
        
        print(f"Opening Anki Collection: {COLLECTION_PATH}")
        col = Collection(COLLECTION_PATH)
        
        # --- SYNC ON STARTUP ---
        if os.path.exists(CREDS_PATH):
            print(f"Credentials found at {CREDS_PATH}. Starting Sync...")
            with open(CREDS_PATH, 'r') as f:
                creds = json.load(f)
            
            user = creds.get('username')
            pw = creds.get('password')
            
            if user and pw:
                # We pass 'new_db_created' to force the download if needed
                needs_reload = sync_with_ankiweb(user, pw, is_new_db=new_db_created)
                
                if needs_reload:
                    print("Reloading collection to apply changes...")
                    col.close()
                    col = None # Clear ref
                    time.sleep(0.5) 
                    col = Collection(COLLECTION_PATH)
                    print(f"Collection re-opened. Deck count: {len(col.decks.all_names_and_ids())}")
                elif new_db_created:
                     # Double check if we have decks now
                     if len(col.decks.all_names_and_ids()) > 1: # >1 because Default deck always exists
                         print("New DB created and synced successfully (via incremental).")
                     else:
                         print("WARNING: New DB created but collection seems empty.")
            else:
                print("Invalid credentials file format.")
        
    except Exception as e:
        print(f"\nCRITICAL DATABASE ERROR: {e}")
        print("Is Anki Desktop open? Or is a zombie Python process holding the lock?")
        sys.exit(1)

# --- CORE LOGIC ---

def get_decks():
    """Returns a list of all decks."""
    if not col: return []
    return [{'id': d.id, 'name': d.name} for d in col.decks.all_names_and_ids()]

def get_next_card():
    """Fetches the next due card from the Anki scheduler."""
    global current_card
    if not col: return None
    
    current_card = col.sched.getCard()
    
    if current_card:
        note = current_card.note()
        model = col.models.get(note.mid)
        
        return {
            "id": current_card.id,
            "html": current_card.question(),
            "css": model['css'],
            "state": "question"
        }
    else:
        return {
            "id": None,
            "html": "<div style='text-align:center; margin-top:50px;'><h1>Finished!</h1><p>No more cards due in this deck.</p></div>",
            "css": "",
            "state": "finished"
        }

def get_answer():
    """Returns the answer HTML."""
    if current_card:
        return {
            "id": current_card.id,
            "html": current_card.answer(),
            "state": "answer"
        }
    return None

def answer_card(rating):
    global current_card
    if current_card:
        col.sched.answerCard(current_card, rating)
        current_card = None
        return True
    return False

# --- WEB HANDLERS ---

@app.route('/')
def index():
    return render_template('index.html')

@socketio.on('connect')
def handle_connect():
    print("Client connected")
    decks = get_decks()
    emit('show_decks', decks)

@socketio.on('user_action')
def handle_action(data):
    action = data.get('action')
    
    if action == 'select_deck':
        deck_id = int(data.get('value'))
        print(f"Selecting deck: {deck_id}")
        col.decks.select(deck_id)
        emit('update_card', get_next_card())
    
    elif action == 'home':
        emit('show_decks', get_decks())

    elif action == 'show_answer':
        emit('update_card', get_answer())
        
    elif action == 'rate':
        rating = int(data.get('value'))
        answer_card(rating)
        emit('update_card', get_next_card())

# --- CLEANUP ---
def close_db():
    if col:
        print("\nClosing Anki Database...")
        col.close()

atexit.register(close_db)

if __name__ == '__main__':
    init_anki()
    print("Running on http://localhost:3344")
    socketio.run(app, host='0.0.0.0', port=3344, debug=True, use_reloader=False, allow_unsafe_werkzeug=True)

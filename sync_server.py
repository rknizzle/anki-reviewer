import os
import io
import json
import zipfile
import tempfile
import shutil
import time
from flask import Flask, request, send_file, jsonify
from anki.collection import Collection
from playwright.sync_api import sync_playwright
from PIL import Image

# --- PATH CONFIGURATION ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
COLLECTION_PATH = os.path.join(DB_DIR, "collection.anki2")
MEDIA_PATH = os.path.join(DB_DIR, "collection.media")

ESP32_WIDTH = 320
ESP32_HEIGHT = 240

# Serve files from collection.media at the root URL (e.g., http://localhost:3345/image.png)
app = Flask(__name__, static_folder=MEDIA_PATH, static_url_path='')

# --- HELPER FUNCTIONS ---

def get_collection():
    if not os.path.exists(COLLECTION_PATH):
        raise Exception(f"Database not found at {COLLECTION_PATH}")
    return Collection(COLLECTION_PATH)

def build_html_page(body_content, css):
    """Wraps Anki card content in a basic HTML structure tailored for a 320px screen."""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <!-- Force relative image paths to resolve to the root, where media is served -->
        <base href="/">
        <style>
            body {{
                margin: 0;
                padding: 10px;
                width: {ESP32_WIDTH}px;
                box-sizing: border-box;
                font-family: Arial, sans-serif;
                background-color: white;
                color: black;
            }}
            {css}
            .card {{
                text-align: center;
                font-size: 20px;
            }}
            img {{
                max-width: 100%;
                height: auto;
            }}
        </style>
    </head>
    <body class="card">
        {body_content}
    </body>
    </html>
    """

def slice_and_save_image(image_bytes, filepath_prefix):
    img = Image.open(io.BytesIO(image_bytes))
    img_width, img_height = img.size
    
    slices = 0
    current_y = 0
    
    while current_y < img_height:
        box = (0, current_y, img_width, min(current_y + ESP32_HEIGHT, img_height))
        slice_img = img.crop(box)
        
        if slice_img.size[1] < ESP32_HEIGHT:
            padded = Image.new('RGB', (ESP32_WIDTH, ESP32_HEIGHT), (255, 255, 255))
            padded.paste(slice_img, (0, 0))
            slice_img = padded
        else:
            slice_img = slice_img.convert('RGB')
            
        filename = f"{filepath_prefix}_p{slices+1}.jpg"
        slice_img.save(filename, "JPEG", quality=85)
        
        slices += 1
        current_y += ESP32_HEIGHT
        
    return slices


# --- API ENDPOINTS ---

@app.route('/api/upload_log', methods=['POST'])
def upload_log():
    data = request.json
    if not isinstance(data, list):
        return jsonify({"error": "Payload must be a list of reviews"}), 400

    col = None
    try:
        col = get_collection()
        success_count = 0
        
        for review in data:
            card_id = review.get('card_id')
            rating = review.get('rating')
            
            if not card_id or not rating:
                continue
                
            try:
                card = col.get_card(card_id)
                time_taken_ms = review.get('time_taken_ms', 5000)
                card.timer_started = time.time() - (time_taken_ms / 1000.0)
                col.sched.answerCard(card, rating)
                success_count += 1
            except Exception as e:
                print(f"Error rating card {card_id}: {e}")
                
        col.save()
        return jsonify({"message": f"Successfully processed {success_count} reviews"}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500
    finally:
        if col:
            col.close()


@app.route('/internal/render_card')
def render_card():
    """
    Internal endpoint used by Playwright to load the HTML over a real HTTP connection.
    This guarantees that image paths and network loading works natively.
    """
    card_id = request.args.get('id', type=int)
    side = request.args.get('side')
    
    col = None
    try:
        col = get_collection()
        card = col.get_card(card_id)
        note = card.note()
        model = col.models.get(note.mid)
        css = model.get('css', '')
        
        content = card.question() if side == 'front' else card.answer()
        return build_html_page(content, css)
    except Exception as e:
        return str(e), 500
    finally:
        if col:
            col.close()


@app.route('/api/get_bundle', methods=['GET'])
def get_bundle():
    limit = int(request.args.get('limit', 20))
    col = None
    temp_dir = tempfile.mkdtemp(prefix="anki_bundle_")
    
    try:
        col = get_collection()
        due_card_ids = col.find_cards("is:due")
        card_ids_to_export = due_card_ids[:limit]
        col.close() # Close so the /internal/render_card route can access the DB without locking issues
        col = None
        
        schedule = []
        print(f"Exporting {len(card_ids_to_export)} cards...")
        
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": ESP32_WIDTH, "height": 3000})
            
            for card_id in card_ids_to_export:
                # FRONT
                url_front = f"http://127.0.0.1:3345/internal/render_card?id={card_id}&side=front"
                page.goto(url_front, wait_until='networkidle')
                content_height = page.evaluate('document.body.scrollHeight')
                front_bytes = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": ESP32_WIDTH, "height": max(ESP32_HEIGHT, content_height)})
                prefix_front = os.path.join(temp_dir, f"{card_id}_front")
                front_slices = slice_and_save_image(front_bytes, prefix_front)
                
                # BACK
                url_back = f"http://127.0.0.1:3345/internal/render_card?id={card_id}&side=back"
                page.goto(url_back, wait_until='networkidle')
                content_height = page.evaluate('document.body.scrollHeight')
                back_bytes = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": ESP32_WIDTH, "height": max(ESP32_HEIGHT, content_height)})
                prefix_back = os.path.join(temp_dir, f"{card_id}_back")
                back_slices = slice_and_save_image(back_bytes, prefix_back)
                
                schedule.append({
                    "card_id": card_id,
                    "front_slices": front_slices,
                    "back_slices": back_slices
                })
                
            browser.close()
            
        schedule_path = os.path.join(temp_dir, "schedule.json")
        with open(schedule_path, 'w') as f:
            json.dump(schedule, f, indent=2)
            
        zip_filename = os.path.join(tempfile.gettempdir(), "anki_bundle.zip")
        if os.path.exists(zip_filename):
            os.remove(zip_filename)
            
        shutil.make_archive(zip_filename.replace('.zip', ''), 'zip', temp_dir)
        return send_file(zip_filename, as_attachment=True, download_name="anki_bundle.zip")

    except Exception as e:
        print(f"Bundle Error: {e}")
        return jsonify({"error": str(e)}), 500
    finally:
        if col:
            col.close()
        shutil.rmtree(temp_dir, ignore_errors=True)

if __name__ == '__main__':
    print("Starting ESP32 Sync Server on port 3345...")
    # Threaded=True is important so the get_bundle request doesn't block the internal_render requests
    app.run(host='0.0.0.0', port=3345, debug=True, threaded=True)

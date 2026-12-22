import os
import io
from anki.collection import Collection
from playwright.sync_api import sync_playwright
from PIL import Image

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_DIR = os.path.join(BASE_DIR, "db")
COLLECTION_PATH = os.path.join(DB_DIR, "collection.anki2")
EXPORT_DIR = os.path.join(BASE_DIR, "export_output")

ESP32_WIDTH = 320
ESP32_HEIGHT = 240

def init_export_dir():
    if not os.path.exists(EXPORT_DIR):
        os.makedirs(EXPORT_DIR)

def get_due_card():
    col = Collection(COLLECTION_PATH)
    card = col.sched.getCard()
    if not card:
        print("No due cards found!")
        col.close()
        return None
    
    note = card.note()
    model = col.models.get(note.mid)
    
    front_html = card.question()
    back_html = card.answer()
    css = model.get('css', '')
    
    # We close it for this POC just to avoid locks
    col.close()
    
    return {
        'id': card.id,
        'front': front_html,
        'back': back_html,
        'css': css
    }

def build_html_page(body_content, css):
    """Wraps Anki card content in a basic HTML structure tailored for a 320px screen."""
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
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
            /* Inject Anki CSS */
            {css}
            
            /* Override Anki defaults for small screen */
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

def slice_and_save_image(image_bytes, card_id, side):
    """
    Takes a full page screenshot bytes and slices it into 320x240 images.
    Returns the number of slices created.
    """
    img = Image.open(io.BytesIO(image_bytes))
    img_width, img_height = img.size
    
    slices = 0
    current_y = 0
    
    while current_y < img_height:
        # Calculate the box to crop
        box = (0, current_y, img_width, min(current_y + ESP32_HEIGHT, img_height))
        slice_img = img.crop(box)
        
        # If the last slice is smaller than 240px tall, we can optionally pad it 
        # with white space so it's exactly 320x240, but ESP32 TFT libraries 
        # usually handle partial redraws fine. For now, we pad it to make it uniform.
        if slice_img.size[1] < ESP32_HEIGHT:
            padded = Image.new('RGB', (ESP32_WIDTH, ESP32_HEIGHT), (255, 255, 255))
            padded.paste(slice_img, (0, 0))
            slice_img = padded
        else:
            # Ensure it's RGB
            slice_img = slice_img.convert('RGB')
            
        filename = os.path.join(EXPORT_DIR, f"{card_id}_{side}_p{slices+1}.jpg")
        slice_img.save(filename, "JPEG", quality=85)
        print(f"Saved: {filename}")
        
        slices += 1
        current_y += ESP32_HEIGHT
        
    return slices

def render_and_screenshot():
    print("Fetching one due card...")
    card = get_due_card()
    if not card:
        return
        
    print(f"Found Card ID: {card['id']}")
    init_export_dir()
    
    front_page = build_html_page(card['front'], card['css'])
    back_page = build_html_page(card['back'], card['css'])

    print("Launching headless browser...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        # Set viewport width to 320, height to a huge number so it doesn't crop initially
        page = browser.new_page(viewport={"width": ESP32_WIDTH, "height": 3000})
        
        # Render Front
        print("Rendering Front...")
        page.set_content(front_page)
        # Get the actual height of the content
        content_height = page.evaluate('document.body.scrollHeight')
        print(f"Front content height: {content_height}px")
        
        # Take full page screenshot
        front_bytes = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": ESP32_WIDTH, "height": max(ESP32_HEIGHT, content_height)})
        
        # Slice it
        slices = slice_and_save_image(front_bytes, card['id'], "front")
        print(f"Front sliced into {slices} image(s).")
        
        # Render Back
        print("Rendering Back...")
        page.set_content(back_page)
        content_height = page.evaluate('document.body.scrollHeight')
        print(f"Back content height: {content_height}px")
        
        back_bytes = page.screenshot(full_page=True, clip={"x": 0, "y": 0, "width": ESP32_WIDTH, "height": max(ESP32_HEIGHT, content_height)})
        
        slices = slice_and_save_image(back_bytes, card['id'], "back")
        print(f"Back sliced into {slices} image(s).")

        browser.close()
    
    print(f"Done! Check the '{EXPORT_DIR}' folder.")

if __name__ == '__main__':
    render_and_screenshot()

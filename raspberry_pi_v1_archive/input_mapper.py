import uinput
import time
from gpiozero import Button

# --- 1. GPIO and Key Definitions ---
# Map physical GPIO pins (BCM numbers) to Linux Key Codes
BUTTON_MAP = {
    # Pin : (Linux Key Code, Name, Anki Rating)
    26: (uinput.KEY_ESC, 'Escape', 'System/Home'),
    19: (uinput.KEY_UP, 'ArrowUp', 'Scroll Up'),
    13: (uinput.KEY_DOWN, 'ArrowDown', 'Scroll Down'),
    6:  (uinput.KEY_ENTER, 'Enter', 'Show Answer/Select'),
    #5:  (uinput.KEY_Q, 'Q', 'Again (1)'),
    #25: (uinput.KEY_W, 'W', 'Hard (2)'),
    #24: (uinput.KEY_E, 'E', 'Good (3)'),
    #23: (uinput.KEY_R, 'R', 'Easy (4)'),
}

# --- 2. Setup ---
# Initialize the virtual keyboard device
keys = [v[0] for v in BUTTON_MAP.values()]
device = uinput.Device(keys)

# Initialize GPIO buttons with internal pull-up resistor (safe wiring)
gpio_buttons = {}
for pin, (key_code, name, _) in BUTTON_MAP.items():
    # We use pull_up=True because we connect the button to GND
    btn = Button(pin, pull_up=True)
    gpio_buttons[btn] = key_code
    print(f"Mapped GPIO {pin} to key: {name}")

# --- 3. Listener Loop ---
def button_pressed(btn, key_code):
    """Fires when the button is physically pressed (Pin goes LOW)"""
    print(f"Pressed: {key_code}")
    device.emit_click(key_code)

def button_released(btn, key_code):
    """Fires when the button is released (Pin goes HIGH)"""
    # Note: uinput generally handles press/release automatically via emit_click, 
    # but for manual control, you would use:
    # device.emit(key_code, 0) 
    pass

for btn, key_code in gpio_buttons.items():
    # Use GPIOZero's built-in handlers for reliability
    btn.when_pressed = lambda b, kc=key_code: button_pressed(b, kc)
    # Optional: If your button logic needs to track key up/down
    # btn.when_released = lambda b, kc=key_code: button_released(b, kc)


print("\nGPIO Mapper is running. Press physical buttons to simulate keys.")
# Keep the main thread alive indefinitely to monitor button inputs
try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    print("\nGPIO Mapper stopped.")

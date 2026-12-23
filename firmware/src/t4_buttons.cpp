#include "t4_buttons.h"

#include <Arduino.h>

#include "pins.h"

namespace {

constexpr uint64_t kEveryUs = 5000;
constexpr int kMostWaiting = 16;

uint8_t pressed() {
  uint8_t bits = 0;
  for (int i = 0; i < 4; ++i) bits |= uint8_t((digitalRead(pins::kFront[i]) == HIGH) << i);
  bits |= uint8_t((digitalRead(pins::kPageUp) == LOW) << int(core::Button::kPageUp));
  bits |= uint8_t((digitalRead(pins::kPageDown) == LOW) << int(core::Button::kPageDown));
  return bits;
}

}  // namespace

void T4Buttons::begin() {
  for (int pin : pins::kFront) pinMode(pin, INPUT);  // their resistors are on the button board
  pinMode(pins::kPageUp, INPUT);
  pinMode(pins::kPageDown, INPUT_PULLUP);
  delay(1);
  events_ = xQueueCreate(kMostWaiting, sizeof(core::ButtonEvent));
  look();
  esp_timer_create_args_t timer = {};
  timer.callback = [](void* buttons) { static_cast<T4Buttons*>(buttons)->look(); };
  timer.arg = this;
  timer.name = "buttons";
  timer.skip_unhandled_events = true;
  ESP_ERROR_CHECK(esp_timer_create(&timer, &timer_));
  ESP_ERROR_CHECK(esp_timer_start_periodic(timer_, kEveryUs));
}

void T4Buttons::look() {
  core::ButtonEvent events[core::ButtonReader::kButtons];
  const int count = reader_.look(millis(), pressed(), events);
  down_ = reader_.down();
  for (int i = 0; i < count; ++i) xQueueSend(events_, &events[i], 0);
}

bool T4Buttons::next(core::ButtonEvent& event) { return xQueueReceive(events_, &event, 0) == pdTRUE; }

bool T4Buttons::pageUpHeld() {
  for (int i = 0; i < 10; ++i, delay(5)) {
    if (digitalRead(pins::kPageUp) != LOW) return false;
  }
  return true;
}

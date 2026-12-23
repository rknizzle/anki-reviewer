// The six buttons, looked at every 5 ms, also while the app is drawing or syncing.
#pragma once

#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>

#include <atomic>

#include "button_reader.h"

class T4Buttons : public core::Buttons {
 public:
  void begin();
  bool next(core::ButtonEvent& event) override;
  uint8_t down() override { return down_; }
  bool pageUpHeld();  // steadily, for the next 50 ms

 private:
  void look();

  core::ButtonReader reader_;
  std::atomic<uint8_t> down_{0};
  QueueHandle_t events_ = nullptr;
  esp_timer_handle_t timer_ = nullptr;
};

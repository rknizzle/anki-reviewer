#include "self_test.h"

#include <ArduinoJson.h>

#include <cstdio>
#include <vector>

#include "battery.h"
#include "draw.h"

namespace core {
namespace {

constexpr uint32_t kEndsAfterMs = 10 * 60 * 1000;
constexpr const char* kTestFile = "selftest.tmp";
constexpr int kRowsAt = 64, kRowHeight = 23, kValuesAt = 116;
constexpr size_t kMaxReply = 4096;

constexpr const char* kButtonNames[] = {"Again", "Hard", "Good", "Easy", "Up", "Down"};
constexpr struct { const char* name; uint16_t color; } kFills[] = {
    {"Red", rgb(0xff0000)}, {"Green", rgb(0x00ff00)}, {"Blue", rgb(0x0000ff)}, {"White", kWhite}, {"Black", kBlack}};

}  // namespace

void SelfTest::begin() {
  pressed_at_ = platform_.clock.ticks();
  platform_.power.keepOn(true);
  platform_.power.setLight(Light::kFull);
  test();
}

bool SelfTest::loop() {
  watchButtons();
  if (again_) {
    test();
    pressed_at_ = platform_.clock.ticks();
  }
  if (color_ < 0 && platform_.clock.ticks() - measured_at_ >= 1000) drawBattery();
  return platform_.clock.ticks() - pressed_at_ < kEndsAfterMs;
}

// Page up and page down are on the board itself, so they work before anything is soldered. The front buttons only light
// up: until they're soldered their pins are loose, and can seem to be pressed at any time.
void SelfTest::watchButtons() {
  ButtonEvent event;
  while (platform_.buttons.next(event)) {
    if (event.button != Button::kPageUp && event.button != Button::kPageDown) continue;
    pressed_at_ = platform_.clock.ticks();
    if (event.button == Button::kPageDown) {
      again_ = again_ || color_ < 0;
    } else {
      stop_ = true;
      color_ = color_ + 1 < kColors ? color_ + 1 : -1;
      if (color_ < 0) draw();
      else drawColor();
    }
  }
  uint8_t down = platform_.buttons.down();
  if (down == down_) return;
  down_ = down;
  seen_ |= down;
  if (color_ >= 0) return;
  drawButtons();
  platform_.display.show("self-test-button");
}

// The tests

void SelfTest::test() {
  again_ = stop_ = false;
  detail_.clear();
  storage_ = {"testing"};
  wifi_ = server_ = {"waiting"};
  draw();
  testStorage();
  testNetwork();
  again_ = false;  // pressed while it was testing
  if (color_ < 0) draw();
}

void SelfTest::testStorage() {
  Storage& storage = platform_.storage;
  // Read back after forgetting what was cached, so that it really comes from the card.
  std::vector<uint8_t> out(1024), in(out.size() + 1);
  platform_.random(out.data(), out.size());
  bool good = storage.mount();
  if (good) {
    auto file = storage.open(kTestFile, Mode::kCreate);
    good = file && file->write(out.data(), out.size()) && file->flush();
  }
  // Before anything else fails and hides it.
  const StorageProblem problem = storage.problem();
  int got = 0;
  if (good && storage.mount()) {
    auto file = storage.open(kTestFile, Mode::kRead);
    for (int part; file && size_t(got) < in.size() && (part = file->read(in.data() + got, in.size() - size_t(got))) > 0;) got += part;
  }
  in.resize(out.size());
  if (storage.find(kTestFile) == Found::kYes) storage.remove(kTestFile);
  if (good) {
    storage_ = size_t(got) == out.size() && in == out ? Result{"reads and writes"} : Result{"gives back something else", false};
  } else if (problem == StorageProblem::kNoCard) {
    storage_ = {"none found", false};
  } else {
    storage_ = {problem == StorageProblem::kFull ? "full" : "can't be read or written", false};
    if (problem != StorageProblem::kFull) detail_ = "The SD card must be FAT32.";
  }
}

void SelfTest::testNetwork() {
  std::string problem = readConfig(platform_.storage, config_);
  if (platform_.storage.find("config.txt") != Found::kYes) problem = "The Wi-Fi's name is in config.txt, which has to be on the SD card.";
  if (!problem.empty()) {
    wifi_ = server_ = {"needs config.txt", false};
    if (detail_.empty()) detail_ = problem;
    return;
  }
  wifi_ = {"joining " + config_.wifi_ssid};
  draw();
  if (!platform_.http.connect(config_, *this)) {
    wifi_ = {stop_ ? "stopped" : "can't join " + config_.wifi_ssid, false};
    server_ = {"needs Wi-Fi", false};
    if (!stop_) detail_ = "Check wifi_ssid and wifi_password in config.txt. It has to be a 2.4 GHz network.";
    return platform_.http.disconnect();
  }
  wifi_ = {"joined " + config_.wifi_ssid};
  server_ = {"asking"};
  if (color_ < 0) draw();
  status_ = 0;
  reply_.clear();
  bool complete = platform_.http.send({"/api/v1/status"}, *this);
  platform_.http.disconnect();
  JsonDocument json;
  bool understood = complete && !deserializeJson(json, reply_);
  const char* message = json["message"];
  if (stop_) {
    server_ = {"stopped", false};
  } else if (understood && status_ == 200 && json["server_time_ms"].is<int64_t>()) {
    server_ = {"answers"};
  } else if (status_ == 401) {
    server_ = {"refuses the key", false};
    detail_ = "Check access_key in config.txt.";
  } else if (status_ == 0) {
    server_ = {"doesn't answer", false};
    detail_ = "Is it running at " + config_.server_url + "?";
  } else {
    server_ = {"answers with error " + std::to_string(status_), false};
    detail_ = message ? message : "Is server_url in config.txt right?";
  }
}

bool SelfTest::begin(int status, int64_t) {
  status_ = status;
  return true;
}

bool SelfTest::write(const uint8_t* data, size_t size) {
  reply_.append(reinterpret_cast<const char*>(data), size);
  return reply_.size() <= kMaxReply && keepGoing();
}

bool SelfTest::keepGoing() {
  watchButtons();
  return !stop_;
}

// Drawing

void SelfTest::draw() {
  if (color_ >= 0) return;
  Display& display = platform_.display;
  display.fill(0, 0, kScreenWidth, kScreenHeight, kWhite);
  drawText(display, kSmallFont, 14, 5, "Self-test", kBlack);
  drawText(display, kSmallFont, kScreenWidth - 14, 5, "Up: colors   Down: test again", kQuiet, Align::kRight);
  drawButtons();
  drawBattery();
  const bool chip = platform_.power.chipAnswers();
  drawResult(1, "Power chip", chip ? "answers" : "doesn't answer", chip);
  drawResult(2, "SD card", storage_.text, storage_.good);
  drawResult(3, "Wi-Fi", wifi_.text, wifi_.good);
  drawResult(4, "Server", server_.text, server_.good);
  drawParagraph(display, kSmallFont, kRowsAt + 5 * kRowHeight + 4, detail_, kAgainColor, 2);
  display.show("self-test");
}

// A green line under it once it has been down, and one above it while it is.
void SelfTest::drawButtons() {
  constexpr int kWidth = 47, kApart = 49, kTop = 30, kHeight = 28, kLine = 4;
  Display& display = platform_.display;
  for (int i = 0; i < 6; ++i) {
    const int x = 14 + i * kApart;
    display.fill(x, kTop, kWidth, kHeight, kWhite);
    drawText(display, kSmallFont, x + kWidth / 2, kTop + kLine, kButtonNames[i], kBlack, Align::kCenter);
    display.fill(x, kTop, kWidth, kLine, down_ >> i & 1 ? kGoodColor : kLight);
    display.fill(x, kTop + kHeight - kLine, kWidth, kLine, seen_ >> i & 1 ? kGoodColor : kLight);
  }
}

void SelfTest::drawBattery() {
  measured_at_ = platform_.clock.ticks();
  const Battery battery = platform_.power.battery();
  char text[48];
  const int percent = batteryPercent(battery.millivolts);
  int size = snprintf(text, sizeof text, "%d.%02d V", battery.millivolts / 1000, battery.millivolts % 1000 / 10);
  if (percent < 0) size += snprintf(text + size, sizeof text - size_t(size), ", so there's none");
  else size += snprintf(text + size, sizeof text - size_t(size), ", about %d%%", percent);
  if (battery.charging && percent >= 0) snprintf(text + size, sizeof text - size_t(size), ", USB in");
  drawResult(0, "Battery", text, !tooLowToSync(battery));
}

void SelfTest::drawResult(int row, const char* name, const std::string& result, bool good) {
  Display& display = platform_.display;
  const int y = kRowsAt + row * kRowHeight;
  display.fill(0, y, kScreenWidth, kRowHeight, kWhite);
  drawText(display, kSmallFont, 14, y, name, kQuiet);
  // Cut to what fits, or a long network name would be drawn over the edge.
  drawText(display, kSmallFont, kValuesAt, y, result.substr(0, 26), good ? kBlack : kAgainColor);
}

void SelfTest::drawColor() {
  Display& display = platform_.display;
  display.fill(0, 0, kScreenWidth, kScreenHeight, kFills[color_].color);
  // The name is on a white label, because that's all the text can be drawn on.
  display.fill(kScreenWidth / 2 - 40, 104, 80, 32, kWhite);
  drawText(display, kSmallFont, kScreenWidth / 2, 109, kFills[color_].name, kBlack, Align::kCenter);
  display.show("self-test-color");
}

}  // namespace core

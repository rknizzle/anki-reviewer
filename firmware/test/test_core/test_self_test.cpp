// The self-test page, with every part of the hardware missing or broken in turn.
#include "draw.h"
#include "fakes.h"
#include "self_test.h"

using namespace core;

namespace {

// Remembers the screen, to compare parts of it.
struct Canvas : FakeDisplay {
  std::vector<uint16_t> screen = std::vector<uint16_t>(kScreenWidth * kScreenHeight);
  void fill(int x, int y, int width, int height, uint16_t color) override {
    check(x, y, width, height);
    for (int row = y; row < y + height; ++row) std::fill_n(&screen[size_t(row * kScreenWidth + x)], width, color);
  }
  void pixels(int x, int y, int width, int height, const uint16_t* colors) override {
    check(x, y, width, height);
    for (int row = 0; row < height; ++row) std::copy_n(colors + row * width, width, &screen[size_t((y + row) * kScreenWidth + x)]);
  }
  std::vector<uint16_t> rows(int from, int to) const { return {screen.begin() + from * kScreenWidth, screen.begin() + to * kScreenWidth}; }
  bool has(uint16_t color, int from, int to) const {
    auto part = rows(from, to);
    return std::find(part.begin(), part.end(), color) != part.end();
  }
};

struct Bench : World {
  Canvas canvas;
  Platform with_canvas{storage, server, canvas, clock, buttons, power, randomBytes, "test"};
  SelfTest test{with_canvas};
  void press(Button button) {
    buttons.waiting.push_back({button, false});
    CHECK(test.loop());
  }
  // The rows are battery, power chip, SD card, Wi-Fi and server. What's wrong is red.
  std::string wrong() const {
    std::string text;
    for (int row = 0; row < 5; ++row) text += canvas.has(kAgainColor, 64 + row * 23, 64 + row * 23 + 23) ? '!' : '.';
    return text;
  }
};

}  // namespace

TEST_CASE("the self-test with everything working changes nothing") {
  Bench bench;
  auto before = bench.storage.files["config.txt"].text;
  bench.test.begin();
  CHECK(bench.wrong() == ".....");
  CHECK(bench.storage.files.size() == 1);
  CHECK(bench.storage.files["config.txt"].text == before);
  CHECK(bench.server.requests.size() == 1);
  CHECK(bench.clock.state() == ClockState::kUnknown);
}

TEST_CASE("the self-test says what's broken and carries on with the rest") {
  Bench bench;
  SUBCASE("nothing but the screen and USB") {
    bench.storage.missing = true;
    bench.power.answers = false;
    bench.power.now = {0, false};
    bench.test.begin();
    CHECK(bench.wrong() == ".!!!!");
  }
  SUBCASE("no config.txt") {
    bench.storage.files.clear();
    bench.test.begin();
    CHECK(bench.wrong() == "...!!");
  }
  SUBCASE("a full card") {
    bench.storage.capacity = 200;
    bench.test.begin();
    CHECK(bench.wrong() == "..!..");
    CHECK(bench.storage.files.size() == 1);
  }
  SUBCASE("a card that fails to write") {
    bench.storage.fail_write_at = 1;
    bench.test.begin();
    CHECK(bench.wrong() == "..!..");
  }
  SUBCASE("a low battery") {
    bench.power.now = {3300, false};
    bench.test.begin();
    CHECK(bench.wrong() == "!....");
  }
  SUBCASE("no Wi-Fi") {
    bench.server.offline = true;
    bench.test.begin();
    CHECK(bench.wrong() == "...!!");
  }
  SUBCASE("the wrong key") {
    bench.server.answer_with["/status"] = 401;
    bench.test.begin();
    CHECK(bench.wrong() == "....!");
  }
  // And again, once it's been put right.
  bench.storage.missing = false;
  bench.storage.capacity = SIZE_MAX;
  bench.storage.files["config.txt"] = {kGoodConfig, strlen(kGoodConfig)};
  bench.server.offline = false;
  bench.server.answer_with.clear();
  bench.power.answers = true;
  bench.power.now = {3900, false};
  bench.press(Button::kPageDown);
  CHECK(bench.wrong() == ".....");
}

TEST_CASE("page up goes through the colors and back to the results") {
  Bench bench;
  bench.test.begin();
  auto results = bench.canvas.screen;
  for (uint32_t color : {0xff0000, 0x00ff00, 0x0000ff, 0xffffff, 0x000000}) {
    bench.press(Button::kPageUp);
    CHECK(bench.canvas.screen.front() == rgb(color));
    CHECK(bench.canvas.screen.back() == rgb(color));
    auto filled = bench.canvas.screen;
    bench.press(Button::kPageDown);  // nothing to test here, and the battery isn't drawn over it
    bench.clock.real_ms += 5000;
    CHECK(bench.test.loop());
    CHECK(bench.canvas.screen == filled);
  }
  bench.press(Button::kPageUp);
  CHECK(bench.canvas.screen == results);
}

TEST_CASE("each button lights up while it's down and stays marked") {
  Bench bench;
  bench.test.begin();
  std::vector<std::vector<uint16_t>> pictures = {bench.canvas.rows(30, 58)};
  for (int i = 0; i < 6; ++i) {
    for (int pressed : {1 << i, 0}) {
      bench.buttons.pressed = uint8_t(pressed);
      CHECK(bench.test.loop());
      auto picture = bench.canvas.rows(30, 58);
      CHECK(std::find(pictures.begin(), pictures.end(), picture) == pictures.end());
      pictures.push_back(picture);
    }
  }
}

TEST_CASE("loose pins of front buttons can't disturb the self-test, page up stops a slow one") {
  Bench bench;
  bench.server.on_request = [&](const std::string&) { bench.buttons.waiting.push_back({Button::kGood, false}); };
  bench.test.begin();
  CHECK(bench.wrong() == ".....");
  bench.server.on_request = [&](const std::string&) { bench.buttons.waiting.push_back({Button::kPageUp, false}); };
  bench.press(Button::kPageDown);
  CHECK(bench.canvas.screen.front() == rgb(0xff0000));  // on to the colors
}

TEST_CASE("the self-test ends after ten minutes without page up or page down") {
  Bench bench;
  bench.test.begin();
  bench.clock.real_ms += 599000;
  bench.press(Button::kPageDown);
  bench.clock.real_ms += 599000;
  bench.buttons.waiting.push_back({Button::kGood, false});  // may be a loose pin
  CHECK(bench.test.loop());
  bench.clock.real_ms += 2000;
  CHECK_FALSE(bench.test.loop());
}

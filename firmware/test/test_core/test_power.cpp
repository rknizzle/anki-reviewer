// Idling, sleeping and turning off, the battery and the buttons' timing.
#include "battery.h"
#include "button_reader.h"
#include "fakes.h"
#include "random_pool.h"

using namespace core;

static void start(World& world, int cards) {
  for (int i = 1; i <= cards; ++i) world.addCard(i, {3});
  world.server.cards[0].front_pages = 3;
  world.server.cards[0].back_pages = 5;
  world.boot();
  world.sync();
}

static JsonDocument onlyReview(World& world) {
  JsonDocument review;
  REQUIRE(world.server.reviews.size() == 1);
  deserializeJson(review, world.server.reviews.begin()->second);
  return review;
}

TEST_CASE("it dims after a minute and sleeps after three") {
  World world;
  start(world, 2);
  CHECK(world.power.light == Light::kFull);
  CHECK(world.power.kept_on);
  world.leave(59000);
  CHECK(world.power.light == Light::kFull);
  world.leave(1000);
  CHECK(world.power.light == Light::kDim);
  world.press(Button::kPageUp);  // any button makes it bright again and starts the time over
  CHECK(world.power.light == Light::kFull);
  world.leave(179000);
  CHECK(world.power.light == Light::kDim);
  REQUIRE(world.app);
  world.leave(1000);
  CHECK(world.power.light == Light::kOff);
  CHECK(world.power.asleep);
  CHECK(world.power.kept_on);  // or a front button couldn't wake it
  CHECK(world.power.wake_after_ms == 3600 * 1000);
}

TEST_CASE("a press on a dim screen counts") {
  World world;
  start(world, 2);
  world.leave(100000);
  world.good();
  CHECK(world.app->screen() == Screen::kFront);
}

TEST_CASE("it wakes up on the same side and page of the same card") {
  for (bool back : {false, true}) {
    World world;
    start(world, 2);
    world.good();
    if (back) world.good();
    world.press(Button::kPageDown);
    world.press(Button::kPageDown);
    std::string page = world.display.last_page;
    world.leave(200000);
    REQUIRE(world.power.asleep);
    world.wake();
    CHECK(world.app->screen() == (back ? Screen::kBack : Screen::kFront));
    CHECK(world.app->page() == 2);
    CHECK(world.display.last_page == page);
    CHECK(world.power.light == Light::kFull);
    if (!back) world.good();
    world.good();
    CHECK(world.app->journal().unsent == 1);
    CHECK(world.app->session().left() == 1);
  }
}

TEST_CASE("answers after a sleep have the right time, and don't count the sleep as thinking") {
  World world;
  start(world, 1);
  world.good();
  world.leave(9000);
  world.press(Button::kPageDown);  // 10 seconds after the card came up
  world.leave(30 * 60 * 1000);
  REQUIRE(world.power.asleep);
  world.wake();
  world.leave(2000);
  world.good();
  world.good();
  int64_t answered = world.clock.real_ms;
  CHECK(world.app->journal().estimated == 0);
  world.sync();
  JsonDocument review = onlyReview(world);
  CHECK(std::abs(review["answered_at_ms"].as<int64_t>() - answered) < 100);
  CHECK(review["time_exact"] == true);
  CHECK(review["time_taken_ms"].as<int>() == 14000);
}

TEST_CASE("a clock that was only estimated stays that, and is corrected all the same") {
  World world;
  start(world, 1);
  world.cutPower();
  world.boot();
  world.leave(10 * 60 * 1000);
  REQUIRE(world.power.asleep);
  world.wake();
  CHECK(world.clock.state() == ClockState::kEstimated);
  world.review(1);
  int64_t answered = world.clock.real_ms;
  world.sync();
  JsonDocument review = onlyReview(world);
  CHECK(std::abs(review["answered_at_ms"].as<int64_t>() - answered) < 100);
}

TEST_CASE("after an hour asleep it may be turned off, until a button wakes it") {
  World world;
  start(world, 2);
  world.good();
  world.leave(3 * 60 * 1000 + 3599 * 1000);
  CHECK(world.power.kept_on);
  CHECK(world.power.sleeps == 1);
  world.leave(2000);
  CHECK_FALSE(world.power.kept_on);
  CHECK(world.power.asleep);
  CHECK(world.power.sleeps == 2);
  CHECK(world.power.light == Light::kOff);
  CHECK(world.power.wake_after_ms == 0);
  world.leave(5 * 3600 * 1000);
  CHECK(world.power.sleeps == 2);
  world.wake();  // in case the power chip hasn't turned it off yet
  CHECK(world.power.kept_on);
  CHECK(world.app->screen() == Screen::kFront);
  CHECK(world.app->session().current()->id == 1);
  world.leave(200000);
  CHECK(world.power.asleep);
  CHECK(world.power.kept_on);
  CHECK(world.power.wake_after_ms == 3600 * 1000);
}

TEST_CASE("it never sleeps while an answer isn't saved") {
  World world;
  start(world, 2);
  world.good();
  world.good();
  world.storage.missing = true;
  world.good();
  REQUIRE(world.app->message().find("isn't saved") != std::string::npos);
  world.leave(5 * 3600 * 1000);
  CHECK(world.power.sleeps == 0);
  CHECK(world.power.kept_on);
  CHECK(world.power.light == Light::kDim);
  world.good();  // still not
  world.leave(3600 * 1000);
  CHECK(world.power.sleeps == 0);
  world.storage.missing = false;
  world.good();
  CHECK(world.app->journal().unsent == 1);
  world.leave(200000);  // and now it does
  CHECK(world.power.sleeps == 1);
  world.wake();
  CHECK(world.app->session().current()->id == 2);
  CHECK(world.app->journal().unsent == 1);
}

TEST_CASE("it doesn't sleep in the middle of a sync, or right after a long one") {
  World world;
  world.server.build_polls = 4000;  // over an hour
  world.server.on_request = [&](const std::string&) { CHECK(world.power.sleeps == 0); };
  int64_t started = world.clock.real_ms;
  start(world, 1);
  CHECK(world.clock.real_ms - started > 3600 * 1000);
  CHECK(world.power.sleeps == 0);
  world.leave(59000);
  CHECK(world.power.light == Light::kFull);
  world.leave(119000);
  CHECK(world.power.sleeps == 0);
  world.leave(2000);
  CHECK(world.power.sleeps == 1);
}

TEST_CASE("waking up when things have changed") {
  World world;
  start(world, 2);
  world.good();
  world.leave(200000);
  SUBCASE("no SD card") {
    world.storage.missing = true;
    world.wake();
    CHECK(world.app->screen() == Screen::kMessage);
    CHECK(world.power.light == Light::kFull);
    world.storage.missing = false;
    world.good();
    CHECK(world.app->screen() == Screen::kHome);
  }
  SUBCASE("another SD card") {
    auto config = world.storage.files["config.txt"];
    world.storage.files.clear();
    world.storage.files["config.txt"] = config;
    world.wake();
    CHECK(world.app->screen() == Screen::kHome);
  }
  SUBCASE("a page that isn't there") {
    world.power.place.page = 999;
    world.wake();
    CHECK(world.app->page() == 2);
  }
  SUBCASE("it was turned off instead") {
    world.cutPower();
    world.boot();
    CHECK(world.app->screen() == Screen::kHome);
    world.good();
    CHECK(world.app->session().current()->id == 1);
  }
}

// Battery

TEST_CASE("battery percentage") {
  CHECK(batteryPercent(0) == -1);
  CHECK(batteryPercent(2499) == -1);
  CHECK(batteryPercent(2500) == 0);
  CHECK(batteryPercent(3400) == 0);
  CHECK(batteryPercent(3750) == 35);
  CHECK(batteryPercent(4150) == 100);
  CHECK(batteryPercent(5000) == 100);
  for (int mv = 2500; mv < 4300; ++mv) {
    CHECK(batteryPercent(mv) <= batteryPercent(mv + 1));
    CHECK(batteryPercent(mv + 10) - batteryPercent(mv) <= 3);
  }
}

TEST_CASE("when the battery is too low") {
  CHECK(tooLowToSync({3399, false}));
  CHECK(tooLowToSync({2500, false}));
  CHECK_FALSE(tooLowToSync({3400, false}));
  CHECK_FALSE(tooLowToSync({3399, true}));   // USB is in
  CHECK_FALSE(tooLowToSync({2499, false}));  // no battery, so USB must be in
  CHECK_FALSE(tooLowToSync({0, false}));
}

// Buttons

// Looks every 5 ms, as the T4 does, and writes down what was reported and when.
struct Presses {
  ButtonReader reader;
  uint32_t now = 0xffffff00;  // the milliseconds wrap round soon
  std::string text;
  Presses& hold(uint8_t pressed, int ms) {
    for (int i = 0; i < ms; i += 5, now += 5) {
      ButtonEvent events[ButtonReader::kButtons];
      int count = reader.look(now, pressed, events);
      for (int event = 0; event < count; ++event) text += std::string(events[event].held ? "H" : "") + std::to_string(int(events[event].button)) + " ";
    }
    return *this;
  }
};
constexpr uint8_t kNone = 0, kGoodBit = 1 << 2, kEasyBit = 1 << 3, kUpBit = 1 << 4, kDownBit = 1 << 5;

TEST_CASE("a press counts once, after 30 steady milliseconds") {
  CHECK(Presses().hold(kNone, 100).hold(kGoodBit, 30).hold(kNone, 100).text == "");
  CHECK(Presses().hold(kNone, 100).hold(kGoodBit, 35).text == "2 ");
  CHECK(Presses().hold(kNone, 100).hold(kGoodBit, 5000).hold(kNone, 100).text == "2 ");
  Presses bouncing;
  bouncing.hold(kNone, 100);
  for (int press = 0; press < 3; ++press) {
    for (int i = 0; i < 6; ++i) bouncing.hold(kGoodBit, 5 + i % 3 * 5).hold(kNone, 5);
    bouncing.hold(kGoodBit, 100);
    for (int i = 0; i < 6; ++i) bouncing.hold(kNone, 5 + i % 3 * 5).hold(kGoodBit, 5);
    bouncing.hold(kNone, 100);
  }
  CHECK(bouncing.text == "2 2 2 ");
}

TEST_CASE("short false pulses are nothing") {
  Presses presses;
  presses.hold(kNone, 100);
  for (int i = 0; i < 200; ++i) presses.hold(kGoodBit | kUpBit, 5).hold(kNone, 5 + i % 4 * 5);
  CHECK(presses.text == "");
  presses.hold(kDownBit, 100);
  for (int i = 0; i < 200; ++i) presses.hold(kNone, 5).hold(kDownBit, 45);  // or in the middle of a hold
  CHECK(presses.text == "H5 ");
}

TEST_CASE("page down is a press when it's let go, or a hold, never both") {
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1000).text == "");
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1000).hold(kNone, 50).text == "5 ");
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1500).text == "");
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1505).text == "H5 ");
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 9000).hold(kNone, 100).hold(kDownBit, 100).hold(kNone, 100).text == "H5 5 ");
  // Let go just before it's a hold, and noticed just after.
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1490).hold(kNone, 100).text == "5 ");
}

TEST_CASE("a button that's down from the start doesn't count until it's let go") {
  CHECK(Presses().hold(kGoodBit | kUpBit, 2000).hold(kNone, 100).text == "");
  CHECK(Presses().hold(kDownBit, 5000).hold(kNone, 100).text == "");
  Presses presses;
  presses.hold(kGoodBit, 300);
  CHECK(presses.reader.down() == kGoodBit);
  CHECK(presses.hold(kNone, 100).hold(kGoodBit, 100).text == "2 ");
}

TEST_CASE("buttons don't get in each other's way") {
  CHECK(Presses().hold(kNone, 100).hold(kGoodBit, 100).hold(kGoodBit | kEasyBit, 100).hold(kEasyBit, 100).text == "2 3 ");
  CHECK(Presses().hold(kNone, 100).hold(kDownBit, 1000).hold(kDownBit | kUpBit, 1000).hold(kNone, 100).text == "4 H5 ");
}

// Random numbers

TEST_CASE("random bytes don't repeat, and every source changes them") {
  std::set<std::string> seen;
  auto take = [&](RandomPool& pool, size_t size) {
    std::vector<uint8_t> bytes(size);
    pool.take(bytes.data(), size);
    CHECK(seen.insert(toHex(bytes.data(), size)).second);
  };
  for (const char* source : {"", "a", "b"}) {
    RandomPool pool;
    pool.add(source, strlen(source));
    for (int i = 0; i < 1000; ++i) take(pool, 16);
    take(pool, 100);
    pool.add("same", 4);
    take(pool, 16);
  }
}

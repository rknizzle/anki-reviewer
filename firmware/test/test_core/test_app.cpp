// The whole device against the fake server: what the screens do, and that no answer is lost or counted twice.
#include <atomic>
#include <climits>
#include <thread>

#include "fakes.h"

using namespace core;

static void addPlainCards(World& world, int count) {
  for (int i = 1; i <= count; ++i) world.addCard(i, {3});
}

static int countRequests(World& world, const std::string& end) {
  return int(std::count_if(world.server.requests.begin(), world.server.requests.end(),
                           [&](const FakeServer::Got& got) { return FakeServer::isEnd(got.path, end); }));
}

// Screens and buttons

TEST_CASE("a card opens on its first page, flips to back_start and pages stop at the ends") {
  World world;
  world.addCard(1, {3});
  world.server.cards[0].front_pages = 2;
  world.server.cards[0].back_pages = 10;
  world.server.cards[0].back_start = 1;
  world.boot();
  CHECK(world.app->screen() == Screen::kHome);
  world.sync();
  REQUIRE(world.app->screen() == Screen::kHome);
  CHECK(world.app->session().left() == 1);
  world.press(Button::kPageDown);  // nothing to page
  world.press(Button::kHard);      // any front button starts
  REQUIRE(world.app->screen() == Screen::kFront);
  for (size_t page : {1, 1}) {
    world.press(Button::kPageDown);
    CHECK(world.app->page() == page);
  }
  world.press(Button::kPageUp);
  world.press(Button::kPageUp);
  CHECK(world.app->page() == 0);
  world.press(Button::kAgain);  // and any of them flips
  CHECK(world.app->screen() == Screen::kBack);
  CHECK(world.app->page() == 1);
  world.press(Button::kPageUp);
  world.press(Button::kPageUp);
  CHECK(world.app->page() == 0);
  for (int i = 0; i < 12; ++i) world.press(Button::kPageDown);
  CHECK(world.app->page() == 9);
  world.press(Button::kEasy);  // from any page
  CHECK(world.app->screen() == Screen::kHome);
  CHECK(world.display.shown.back() == "done");
  CHECK(world.app->journal().unsent == 1);
}

TEST_CASE("a double press can't rate the card") {
  World world;
  addPlainCards(world, 2);
  world.boot();
  world.sync();
  world.good();
  world.good();
  REQUIRE(world.app->screen() == Screen::kBack);
  world.clock.real_ms += 299;
  world.buttons.waiting.push_back({Button::kAgain, false});
  world.app->loop();
  CHECK(world.app->screen() == Screen::kBack);
  CHECK(world.app->journal().unsent == 0);
  world.clock.real_ms += 1;
  world.buttons.waiting.push_back({Button::kGood, false});
  world.app->loop();
  CHECK(world.app->journal().unsent == 1);
}

TEST_CASE("a card still in its steps comes back, also after turning off and on") {
  World world;
  world.addCard(1, {1, 3, 3}, 1, 2);
  world.addCard(2, {3, 3}, 2, 2);
  world.boot();
  world.sync();
  for (int i = 0; i < 5; ++i) {
    world.review(1);
    world.cutPower();
    world.boot();
  }
  CHECK(world.app->session().left() == 0);
  world.sync();
  world.checkHistory();
}

TEST_CASE("answers carry how long they took and the right time") {
  World world;
  addPlainCards(world, 1);
  world.boot();
  world.sync();
  world.good();
  world.press(Button::kPageDown);
  world.good();
  int64_t answered = world.clock.real_ms + 1000;
  world.good();
  world.sync();
  JsonDocument review;
  REQUIRE(world.server.reviews.size() == 1);
  deserializeJson(review, world.server.reviews.begin()->second);
  CHECK(std::abs(review["answered_at_ms"].as<int64_t>() - answered) < 100);
  CHECK(review["time_exact"] == true);
  CHECK(review["time_taken_ms"].as<int>() / 100 == 30);
}

TEST_CASE("time after the power was off is estimated, then corrected for that run only") {
  World world;
  addPlainCards(world, 3);
  world.boot();
  world.sync();
  std::map<int64_t, int64_t> really;
  int64_t before_cut = 0;
  for (int64_t id = 1; id <= 3; ++id) {
    world.review(1);
    really[id] = world.clock.real_ms;
    if (id == 1) before_cut = world.clock.real_ms;
    if (id < 3) {
      world.cutPower();
      world.clock.real_ms += 3600 * 1000;
      world.boot();
    }
  }
  world.sync();
  REQUIRE(world.server.reviews.size() == 3);
  for (auto& [review_id, json] : world.server.reviews) {
    JsonDocument review;
    deserializeJson(review, json);
    int64_t id = std::stoll(review["card_id"].as<std::string>());
    int64_t error = review["answered_at_ms"].as<int64_t>() - really[id];
    CAPTURE(id);
    CHECK(review["time_exact"] == (id != 2));
    if (id == 2) CHECK(review["answered_at_ms"].as<int64_t>() >= before_cut - 100);  // carries on from the last known time
    if (id == 2) CHECK(error < 0);
    else CHECK(std::abs(error) < 100);
  }
}

TEST_CASE("problems with the settings are shown and nothing is sent") {
  World world;
  world.storage.files["config.txt"].text = "wifi_ssid=a\nwifi_pass=b\n";
  world.boot();
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->message() == "Line 2 of config.txt: there's no setting called wifi_pass.");
  CHECK(world.server.requests.empty());
  world.good();
  CHECK(world.app->screen() == Screen::kHome);
}

TEST_CASE("a low battery refuses to sync, unless USB is in") {
  World world;
  world.boot();
  world.power.now = {3390, false};
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.server.requests.empty());
  world.good();
  for (Battery battery : {Battery{3390, true}, Battery{0, false}}) {
    size_t before = world.server.requests.size();
    world.power.now = battery;
    world.sync();
    CHECK(world.server.requests.size() > before);
  }
}

TEST_CASE("a bundle with no cards") {
  World world;
  world.boot();
  world.sync();
  CHECK(world.app->screen() == Screen::kHome);
  CHECK(world.app->journal().bundle_id == "bundle-1");
  CHECK(world.app->session().left() == 0);
  world.good();
  CHECK(world.app->screen() == Screen::kHome);
  world.addCard(1, {3});
  world.sync();
  CHECK(world.app->session().left() == 1);
}

TEST_CASE("what the server has to say is shown after a sync") {
  World world;
  addPlainCards(world, 1);
  world.server.message = "Pictures aren't in sync.";
  world.boot();
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->message() == "Pictures aren't in sync.");
  world.good();
  CHECK(world.app->session().left() == 1);
}

// Uploading

TEST_CASE("every error keeps every answer, and shows why") {
  for (int status : {400, 401, 404, 500, 503}) {
    for (const char* path : {"/status", "/reviews", "/bundles"}) {
      CAPTURE(status);
      CAPTURE(path);
      World world;
      addPlainCards(world, 3);
      world.boot();
      world.sync();
      world.review(2);
      world.server.answer_with[path] = status;
      world.sync();
      REQUIRE(world.app->screen() == Screen::kMessage);
      if (status == 401) CHECK(world.app->message().find("access_key") != std::string::npos);
      else if (status == 404) CHECK(world.app->message().find("server_url") != std::string::npos);
      else CHECK(world.app->message() == "A sentence from the server.");
      CHECK(world.app->journal().unsent == (std::string(path) == "/bundles" ? 0 : 2));
      CHECK(world.app->session().left() == 1);
      world.server.answer_with.clear();
      world.review(1);
      world.sync();
      world.checkHistory();
    }
  }
}

TEST_CASE("a lost reply to an upload counts each review once") {
  World world;
  addPlainCards(world, 5);
  world.boot();
  world.sync();
  world.review(3);
  world.server.lose_reply_at = int(world.server.requests.size()) + 1;  // status, then the upload
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->journal().unsent == 3);
  CHECK(world.server.reviews.size() == 3);
  world.review(2);
  world.sync();
  CHECK(world.app->journal().unsent == 0);
  world.checkHistory();
}

TEST_CASE("only the reviews the server names are dropped, and no bundle is asked for before all of them are") {
  World world;
  addPlainCards(world, 5);
  world.boot();
  world.sync();
  world.review(5);
  int asked = countRequests(world, "/bundles");
  world.server.forget_results = 2;
  world.server.on_request = [&](const std::string& path) {
    if (countRequests(world, "/reviews") == 2 && FakeServer::isEnd(path, "/reviews")) world.server.answer_with["/reviews"] = 503;
  };
  world.sync();
  CHECK(world.app->journal().unsent == 2);
  CHECK(countRequests(world, "/bundles") == asked);

  world.server.answer_with.clear();
  world.server.on_request = nullptr;
  world.server.forget_results = 2;  // names none of the two
  world.sync();
  CHECK(world.app->journal().unsent == 2);
  world.sync();
  CHECK(world.app->journal().unsent == 0);
  world.checkHistory();
}

TEST_CASE("uploads go in batches of 50") {
  World world;
  addPlainCards(world, 120);
  world.boot();
  world.sync();
  world.review(120);
  world.sync();
  CHECK(countRequests(world, "/reviews") == 3);
  world.checkHistory();
}

TEST_CASE("skipped and rejected answers are final") {
  World world;
  addPlainCards(world, 3);
  world.boot();
  world.sync();
  world.review(3);
  world.server.verdicts = {{1, "skipped"}, {2, "rejected"}};
  world.server.cards[0].due = world.server.cards[1].due = false;
  world.sync();
  CHECK(world.app->journal().unsent == 0);
  CHECK(world.server.cards[2].history == std::vector<int>{3});
  int before = countRequests(world, "/reviews");
  world.sync();
  CHECK(countRequests(world, "/reviews") == before);
}

// Downloading

TEST_CASE("an interrupted download resumes") {
  World world;
  addPlainCards(world, 20);
  world.boot();
  world.server.break_pack_after = 3000;
  world.sync();  // every try gets a bit further
  CHECK(world.app->session().left() == 20);
  int64_t last = -2;
  for (auto& got : world.server.requests) {
    if (!FakeServer::isEnd(got.path, "/pack")) continue;
    CHECK(got.range_from > last);
    if (last >= 0) CHECK(got.range_from == last + 3000);
    last = std::max<int64_t>(got.range_from, 0);
  }
  CHECK(world.server.corrupt_packs == 0);
}

TEST_CASE("a download carries on after the power was cut, or starts again if it was too long ago") {
  for (bool late : {false, true}) {
    World world;
    addPlainCards(world, 200);  // so that some of it was flushed
    world.server.cards[0].back_pages = 60;
    world.boot();
    int seen = 0;
    world.server.on_request = [&](const std::string& path) {
      if (FakeServer::isEnd(path, "/pack") && !seen++) world.storage.cut_at = world.storage.writes + 100;
    };
    CHECK_FALSE(world.survives([&] { world.sync(); }));
    if (late) world.clock.real_ms += 2 * 3600 * 1000;
    world.boot();
    world.sync();
    CHECK(world.app->session().left() == 200);
    CHECK(countRequests(world, "/bundles") == (late ? 2 : 1));
    CHECK(countRequests(world, "/manifest") == (late ? 2 : 1));
    CHECK((world.server.requests.end() - 2)->range_from == (late ? -1 : 66000));  // the last one is the status
  }
}

TEST_CASE("a server that ignores Range sends it all again") {
  World world;
  addPlainCards(world, 5);
  world.server.ignore_range = true;
  world.boot();
  world.server.break_pack_after = 3000;
  world.server.on_request = [&](const std::string& path) {
    if (FakeServer::isEnd(path, "/pack") && countRequests(world, "/pack") == 3) world.server.break_pack_after = -1;
  };
  world.sync();
  CHECK(world.app->session().left() == 5);
}

TEST_CASE("a corrupt download is tried once more, then thrown away while the old cards still work") {
  for (int corrupt : {1, 2}) {
    World world;
    addPlainCards(world, 4);
    world.boot();
    world.sync();
    world.review(1);
    world.server.corrupt_packs = corrupt;
    world.sync();
    CHECK(world.app->journal().unsent == 0);
    CHECK(world.app->session().left() == 3);
    CHECK(world.app->journal().bundle_id == (corrupt == 1 ? "bundle-2" : "bundle-1"));
    CHECK((world.app->screen() == Screen::kMessage) == (corrupt == 2));
    if (corrupt == 2) CHECK(world.storage.files.count("pack_b.bin") == 0);
    world.review(3);
    world.sync();
    CHECK(world.app->journal().bundle_id == "bundle-3");
    world.checkHistory();
  }
}

TEST_CASE("the user can cancel while the server is working, and the next sync carries on") {
  World world;
  addPlainCards(world, 3);
  world.server.build_polls = 400;  // minutes
  world.boot();
  world.server.on_request = [&](const std::string&) {
    if (world.server.requests.size() == 300) world.buttons.waiting.push_back({Button::kPageUp, false});
  };
  world.sync();
  CHECK(world.server.requests.size() == 300);
  CHECK(world.app->screen() == Screen::kHome);
  world.sync();
  CHECK(world.app->session().left() == 3);
  CHECK(countRequests(world, "/bundles") == 1);
}

// The server gives the same bundle again while it's still making it. Its cards were chosen before these answers.
TEST_CASE("a bundle whose cards were chosen before an upload is refused") {
  for (bool reply_lost : {false, true}) {
    for (bool cut : {false, true}) {
      World world;
      addPlainCards(world, 4);
      world.boot();
      world.sync();
      world.server.build_polls = 30;
      world.server.on_request = [&](const std::string& path) {
        if (countRequests(world, "/bundles") < 2) return;
        if (FakeServer::isEnd(path, "/bundles") && reply_lost) world.server.lose_reply_at = int(world.server.requests.size()) - 1;
        if (FakeServer::isEnd(path, "bundle-2")) world.buttons.waiting.push_back({Button::kPageUp, false});
      };
      world.sync();
      REQUIRE(world.server.building == "bundle-2");
      REQUIRE(world.app->journal().bundle_id == "bundle-1");
      world.review(2);
      world.server.on_request = [&](const std::string& path) {
        // The power goes while it waits for the one that will be refused.
        if (cut && FakeServer::isEnd(path, "bundle-2")) world.storage.cut_at = world.storage.writes;
      };
      world.syncOnce();
      CHECK((world.cuts > 0) == cut);
      world.server.on_request = nullptr;
      CHECK(world.app->journal().bundle_id == "bundle-3");
      CHECK(world.app->session().left() == 2);
      world.review(2);
      world.syncOnce();
      world.checkHistory();
    }
  }
}

TEST_CASE("a bundle that failed or is gone") {
  World world;
  addPlainCards(world, 2);
  world.boot();
  world.server.on_request = [&](const std::string& path) {
    if (FakeServer::isEnd(path, "bundle-1")) world.server.bundles["bundle-1"].failed = true;
  };
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  world.server.building.clear();
  // The server restarts and forgets the next one, so the device asks for another.
  world.server.on_request = [&](const std::string& path) {
    if (FakeServer::isEnd(path, "bundle-2")) world.server.bundles.erase("bundle-2"), world.server.building.clear();
  };
  world.sync();
  CHECK(world.app->journal().bundle_id == "bundle-3");
  CHECK(world.app->session().left() == 2);
}

// The SD card

TEST_CASE("a full card says the answer isn't saved, and saves it once there's room") {
  World world;
  addPlainCards(world, 3);
  world.boot();
  world.sync();
  size_t used = 0;
  for (auto& file : world.storage.files) used += file.second.text.size();
  for (size_t room : {0, 1, 40, 80}) {
    CAPTURE(room);
    world.storage.capacity = used + room;
    world.toCard();
    world.good();
    world.good();
    REQUIRE(world.app->screen() == Screen::kMessage);
    CHECK(world.app->message().find("isn't saved") != std::string::npos);
    world.good();
    CHECK(world.app->screen() == Screen::kMessage);
    world.sync();  // holding page down can't skip it either
    CHECK(world.app->screen() == Screen::kMessage);
    CHECK(world.app->session().left() == 3);
  }
  world.storage.capacity = SIZE_MAX;
  world.good();
  CHECK(world.app->screen() == Screen::kFront);
  CHECK(world.app->journal().unsent == 1);
  world.given[1] = {3};
  world.review(2);
  world.sync();
  world.checkHistory();
}

TEST_CASE("a card too full for the new bundle keeps the old one and room for answers") {
  World world;
  addPlainCards(world, 5);
  world.boot();
  world.sync();
  world.review(1);
  size_t used = 0;
  for (auto& file : world.storage.files) used += file.second.text.size();
  world.storage.capacity = used + 5000;
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->message().find("too full") != std::string::npos);
  CHECK(world.app->journal().unsent == 0);
  world.review(4);
  world.storage.capacity = SIZE_MAX;
  world.sync();
  world.checkHistory();
}

TEST_CASE("a missing SD card, from the start and in the middle") {
  World world;
  addPlainCards(world, 3);
  world.storage.missing = true;
  world.boot();
  CHECK(world.app->screen() == Screen::kMessage);
  world.good();
  CHECK(world.app->screen() == Screen::kMessage);
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.server.requests.empty());
  world.storage.missing = false;
  world.good();
  CHECK(world.app->screen() == Screen::kHome);
  world.storage.missing = true;
  world.sync();
  CHECK(world.app->message().find("Put the SD card in") == 0);
  world.storage.missing = false;
  world.sync();
  world.review(1);

  world.good();  // the back of the next card
  world.storage.missing = true;
  world.good();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->message().find("isn't saved") != std::string::npos);
  world.good();
  world.storage.missing = false;
  world.good();
  CHECK(world.app->journal().unsent == 2);
  world.given[2] = {3};
  world.review(1);
  world.sync();
  world.checkHistory();
}

TEST_CASE("damaged cards on the SD card don't lose answers") {
  World world;
  addPlainCards(world, 3);
  world.boot();
  world.sync();
  world.review(2);
  for (bool gone : {true, false}) {
    if (gone) world.storage.files.erase("manifest_a.json");
    else world.storage.files["manifest_b.json"].text.resize(50);
    world.boot();
    CHECK(world.app->session().left() == 0);
    world.sync();
    CHECK(world.app->session().left() == 1);
  }
  world.review(1);
  world.sync();
  world.checkHistory();
}

// Everything at once: an upload that works, a download after it that doesn't, more answers from the old bundle, and
// another sync, with the power going, the card failing or the network failing at every point.

static void addMixedCards(World& world) {
  world.addCard(1, {3});
  world.addCard(2, {1, 3});
  world.addCard(3, {3, 3}, 2, 2);
  world.addCard(4, {1, 1, 3, 3}, 1, 2);
  world.addCard(5, {4});
  world.addCard(6, {2});
}

static void runEverything(World& world) {
  world.display.decode = false;
  world.boot();
  world.syncOnce();
  world.review(2);
  world.nap();
  world.review(1);
  world.server.break_pack_after = 0;  // the upload works and the download doesn't
  world.syncOnce();
  world.review(3);
  world.server.break_pack_after = -1;
  if (!world.plan.count(7)) world.addCard(7, {1, 3});
  world.syncOnce();
  world.review(2);
  for (int i = 0; i < 4; ++i) {
    world.syncOnce();
    world.review(100);
  }
  world.syncOnce();
  CHECK(world.app->journal().unsent == 0);
  CHECK(world.app->session().left() == 0);
  world.checkHistory();
}

TEST_CASE("an upload that works before a download that doesn't keeps the session's progress") {
  World world;
  addMixedCards(world);
  world.boot();
  world.sync();
  world.review(3);
  world.server.break_pack_after = 0;
  world.sync();
  CHECK(world.app->screen() == Screen::kMessage);
  CHECK(world.app->journal().bundle_id == "bundle-1");
  CHECK(world.app->journal().unsent == 0);
  CHECK(world.app->session().left() == 5);
  world.cutPower();
  world.boot();
  CHECK(world.app->session().left() == 5);
  CHECK(world.app->session().current()->id == 4);
}

TEST_CASE("nothing goes wrong when nothing goes wrong") {
  World world;
  addMixedCards(world);
  runEverything(world);
  CHECK(world.cuts == 0);
}

// Runs one(at) for 0, 1, 2 and so on, on several threads, until it says that `at` was past the end. Returns the end.
static int sweep(const std::function<bool(int at)>& one) {
  std::atomic<int> next{0}, end{INT_MAX};
  std::vector<std::thread> threads;
  for (int i = 0; i < 6; ++i) {
    threads.emplace_back([&] {
      try {
        for (int at; (at = next++) < end;) {
          CAPTURE(at);
          if (one(at)) continue;
          int before = end;
          while (at < before && !end.compare_exchange_weak(before, at)) {
          }
        }
      } catch (...) {  // a failed REQUIRE, which has been reported
        end = 0;
      }
    });
  }
  for (auto& thread : threads) thread.join();
  return end;
}

TEST_CASE("a power cut at every write") {
  for (Lands lands : kAllLands) {
    CHECK(sweep([&](int at) {
            CAPTURE(int(lands));
            World world;
            addMixedCards(world);
            world.storage.lands = lands;
            world.storage.cut_at = at;
            runEverything(world);
            return world.cuts > 0;
          }) > 100);
  }
}

TEST_CASE("a second power cut soon after the first") {
  for (Lands lands : {Lands::kHalf, Lands::kEverything}) {
    sweep([&](int at) {
      CAPTURE(int(lands));
      int cuts = 0;
      for (int after : {0, 1, 2, 3, 5, 8}) {
        CAPTURE(after);
        World world;
        addMixedCards(world);
        world.storage.lands = lands;
        world.storage.cut_at = at;
        world.next_cut_after = after;
        runEverything(world);
        cuts += world.cuts;
      }
      return cuts > 0;
    });
  }
}

TEST_CASE("a write that fails at every write, without a power cut") {
  for (Lands lands : kAllLands) {
    sweep([&](int at) {
      CAPTURE(int(lands));
      World world;
      addMixedCards(world);
      world.storage.lands = lands;
      world.storage.fail_write_at = at;
      runEverything(world);
      return world.storage.writes > at;
    });
  }
}

TEST_CASE("a read that fails at every read") {
  sweep([](int at) {
    World world;
    addMixedCards(world);
    world.storage.fail_read_at = at;
    runEverything(world);
    return world.storage.reads > at;
  });
}

TEST_CASE("every request lost, before or after the server acts on it, and then a power cut") {
  for (bool acted : {true, false}) {
    sweep([&](int at) {
      bool reached = false;
      for (int cut_after : {-1, 0, 1, 2, 3}) {
        CAPTURE(acted);
        CAPTURE(cut_after);
        World world;
        addMixedCards(world);
        (acted ? world.server.lose_reply_at : world.server.refuse_at) = at;
        world.server.on_request = [&](const std::string&) {
          if (cut_after >= 0 && int(world.server.requests.size()) == at + 1) world.storage.cut_at = world.storage.writes + cut_after;
        };
        runEverything(world);
        reached = int(world.server.requests.size()) > at;
      }
      return reached;
    });
  }
}

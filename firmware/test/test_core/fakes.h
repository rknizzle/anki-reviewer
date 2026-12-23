// Stand-ins for the hardware and the server, with every fault we can think of.
#pragma once

#include <ArduinoJson.h>

#include <algorithm>
#include <deque>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <vector>

#include "app.h"
#include "blank_page.h"
#include "bundle.h"
#include "doctest.h"
#include "hash.h"

struct PowerCut {};  // thrown where the power goes. Everything in memory is then thrown away

// Which part of a write that hadn't been flushed is on the card after the power went.
enum class Lands { kNothing, kHalf, kAllButOne, kEverything, kHalfThenRubbish };
constexpr Lands kAllLands[] = {Lands::kNothing, Lands::kHalf, Lands::kAllButOne, Lands::kEverything, Lands::kHalfThenRubbish};

class FakeStorage : public core::Storage {
 public:
  struct Data {
    std::string text;
    size_t flushed = 0;
  };
  std::map<std::string, Data> files;

  int writes = 0, reads = 0;  // so far. Each of these numbers can be made to go wrong:
  int cut_at = -1;            // the power goes during this write
  int fail_write_at = -1, fail_read_at = -1;
  Lands lands = Lands::kNothing;
  bool missing = false;
  size_t capacity = SIZE_MAX;

  // The device is off: what wasn't flushed is lost, as far as `lands` says.
  void losePower() {
    off_ = true;
    for (auto& [path, data] : files) land(data);
  }
  void turnOn() { off_ = false; }

  bool mount() override { return !missing || fail(core::StorageProblem::kNoCard); }

  std::unique_ptr<core::File> open(const char* path, core::Mode mode) override {
    if (missing) return fail(core::StorageProblem::kNoCard), nullptr;
    bool exists = files.count(path);
    if (mode == core::Mode::kRead) {
      if (!exists || readFails()) return fail(core::StorageProblem::kFailed), nullptr;
    } else if (!exists || mode == core::Mode::kCreate) {
      if (!change([&] { files[path] = Data(); })) return nullptr;
    }
    return std::make_unique<Handle>(*this, path);
  }
  core::Found find(const char* path, uint32_t* size) override {
    if (missing || readFails()) return fail(core::StorageProblem::kNoCard), core::Found::kUnknown;
    auto file = files.find(path);
    if (file == files.end()) return core::Found::kNo;
    if (size) *size = uint32_t(file->second.text.size());
    return core::Found::kYes;
  }
  bool remove(const char* path) override {
    if (missing) return fail(core::StorageProblem::kNoCard);
    if (!files.count(path)) return fail(core::StorageProblem::kFailed);
    return change([&] { files.erase(path); });
  }
  core::StorageProblem problem() override { return problem_; }

 private:
  class Handle : public core::File {
   public:
    Handle(FakeStorage& storage, std::string path) : storage_(storage), path_(std::move(path)) {}
    int read(uint8_t* data, size_t size) override {
      if (storage_.missing || storage_.readFails()) return storage_.fail(core::StorageProblem::kFailed), -1;
      const std::string& text = storage_.files[path_].text;
      size = position_ < text.size() ? std::min(size, text.size() - position_) : 0;
      memcpy(data, text.data() + position_, size);
      position_ += size;
      return int(size);
    }
    bool seek(uint32_t position) override {
      position_ = position;
      return !storage_.missing;
    }
    bool write(const uint8_t* data, size_t size) override {
      if (storage_.missing) return storage_.fail(core::StorageProblem::kNoCard);
      Data& file = storage_.files[path_];
      std::string part(reinterpret_cast<const char*>(data), size);
      size_t used = 0;
      for (auto& other : storage_.files) used += other.second.text.size();
      if (used + size > storage_.capacity) {
        file.text += part.substr(0, storage_.capacity > used ? storage_.capacity - used : 0);
        return storage_.fail(core::StorageProblem::kFull);
      }
      return storage_.change([&] { file.text += part; }, &file, &part);
    }
    bool flush() override {
      if (storage_.missing) return storage_.fail(core::StorageProblem::kNoCard);
      Data& file = storage_.files[path_];
      return storage_.change([&] { file.flushed = file.text.size(); }, &file);
    }

   private:
    FakeStorage& storage_;
    std::string path_;
    size_t position_ = 0;
  };

  bool fail(core::StorageProblem problem) {
    problem_ = problem;
    return false;
  }
  bool readFails() { return !off_ && reads++ == fail_read_at; }

  void land(Data& data) {
    size_t loose = data.text.size() - data.flushed;
    if (!loose) return;
    size_t kept = lands == Lands::kNothing ? 0 : lands == Lands::kEverything ? loose : lands == Lands::kAllButOne ? loose - 1 : loose / 2;
    data.text.resize(data.flushed + kept);
    if (lands == Lands::kHalfThenRubbish) data.text += std::string("\0\xff\n\x01 7", 6);
    data.flushed = data.text.size();
  }

  // Everything that alters the card comes through here, so it's the place for the power to go or the card to fail.
  template <typename Change>
  bool change(Change make, Data* file = nullptr, const std::string* part = nullptr) {
    if (off_) return false;
    int number = writes++;
    bool cut = number == cut_at;
    if (!cut && number != fail_write_at) {
      make();
      return true;
    }
    if (part) make();  // how much of it stays is up to land()
    else if (!file && lands >= Lands::kAllButOne) make();  // removing or emptying a file happens or it doesn't
    if (cut) {
      losePower();
      throw PowerCut();
    }
    if (file) land(*file);
    return fail(core::StorageProblem::kFailed);
  }

  bool off_ = false;
  core::StorageProblem problem_ = core::StorageProblem::kFailed;
};

struct FakeClock : core::Clock {
  int64_t real_ms = 1790000000000;  // the true time, which the server has
  int64_t offset_ms = 0;
  core::ClockState state_ = core::ClockState::kUnknown;

  uint32_t ticks() override { return uint32_t(real_ms); }
  void sleep(uint32_t ms) override { real_ms += ms; }
  int64_t now() override { return state_ == core::ClockState::kUnknown ? 0 : real_ms + offset_ms; }
  core::ClockState state() override { return state_; }
  void set(int64_t now_ms, core::ClockState state) override {
    offset_ms = now_ms - real_ms;
    state_ = state;
  }
  void losePower() {
    state_ = core::ClockState::kUnknown;
    real_ms += 5 * 60 * 1000;  // off for a while
  }
};

struct FakeButtons : core::Buttons {
  std::deque<core::ButtonEvent> waiting;
  bool next(core::ButtonEvent& event) override {
    if (waiting.empty()) return false;
    event = waiting.front();
    waiting.pop_front();
    return true;
  }
  uint8_t pressed = 0;
  uint8_t down() override { return pressed; }
};

struct FakeDisplay : core::Display {
  std::vector<std::string> shown;
  std::string last_page;  // what comes after the picture: the card, the side, the page and the bundle
  bool decode = true;     // the tests that go through hundreds of thousands of pages can't wait for it
  bool page(core::File& pack, const core::Page& page) override {
    std::string bytes(page.length, 0);
    if (!pack.seek(page.offset) || pack.read(reinterpret_cast<uint8_t*>(&bytes[0]), page.length) != int(page.length)) return false;
    if (page.length < sizeof kBlankPage || memcmp(bytes.data(), kBlankPage, sizeof kBlankPage)) return false;
    last_page = bytes.substr(sizeof kBlankPage);
    return !decode || Display::page(pack, page);
  }
  void fill(int x, int y, int width, int height, uint16_t) override { check(x, y, width, height); }
  void pixels(int x, int y, int width, int height, const uint16_t*) override { check(x, y, width, height); }
  void show(const char* name) override { shown.push_back(name); }
  static void check(int x, int y, int width, int height) {
    bool inside = x >= 0 && y >= 0 && width >= 0 && height >= 0 && x + width <= core::kScreenWidth && y + height <= core::kScreenHeight;
    if (!inside) FAIL("drew outside the screen: ", x, " ", y, " ", width, " ", height);
  }
};

struct FakePower : core::Power {
  core::Battery now = {3900, false};
  core::Light light = core::Light::kOff;
  bool answers = true, kept_on = false, asleep = false;
  core::Place place = {};
  uint32_t wake_after_ms = 0;
  int sleeps = 0;
  core::Battery battery() override { return now; }
  bool chipAnswers() override { return answers; }
  void setLight(core::Light new_light) override { light = new_light; }
  void keepOn(bool keep) override { kept_on = keep; }
  void sleep(const core::Place& where, uint32_t ms) override { asleep = true, place = where, wake_after_ms = ms, ++sleeps; }
};

// The server and Anki behind it, as the protocol in docs/design.md describes them.
struct FakeServer : core::Http {
  struct AnkiCard {
    int64_t id;
    int steps_left = 1, fail_steps = 1;
    bool due = true;
    int front_pages = 1, back_pages = 2, back_start = 0;
    std::vector<int> history;  // the ratings applied
  };
  struct Bundle {
    std::string manifest, pack;
    int polls_left = 0;
    bool failed = false;
  };
  struct Got {
    std::string path, body;
    int64_t range_from;
  };

  explicit FakeServer(FakeClock& clock) : clock_(clock) {}

  std::vector<AnkiCard> cards;
  std::map<std::string, Bundle> bundles;
  std::map<std::string, std::string> reviews;  // every review_id ever dealt with, and its JSON
  std::vector<Got> requests;
  std::string building;
  int build_polls = 1;
  std::string message;
  bool offline = false;
  int lose_reply_at = -1;             // this request is carried out, but the reply never arrives
  int refuse_at = -1;                 // this one never reaches the server
  std::map<std::string, int> answer_with;  // the end of a path -> an error status for it
  std::map<int64_t, std::string> verdicts;  // card -> skipped or rejected
  int64_t break_pack_after = -1;      // each pack reply stops after this many bytes
  int corrupt_packs = 0;              // this many pack replies have a wrong byte
  bool ignore_range = false;
  int forget_results = 0;             // this many results are left out of the next reply
  std::function<void(const std::string& path)> on_request;

  bool connect(const core::Config&, core::HttpReceiver& receiver) override { return !offline && receiver.keepGoing(); }
  void disconnect() override {}

  bool send(const core::HttpRequest& request, core::HttpReceiver& receiver) override {
    clock_.sleep(40);
    int number = int(requests.size());
    requests.push_back({request.path, request.body ? request.body : "", request.range_from});
    if (on_request) on_request(request.path);
    if (!receiver.keepGoing()) return false;
    if (offline || number == refuse_at) return false;
    int64_t range_start = -1;
    auto [status, body] = answer(request, range_start);
    if (number == lose_reply_at) return false;
    if (!receiver.begin(status, range_start)) return false;
    bool pack = isEnd(request.path, "/pack") && status < 300;
    if (pack && corrupt_packs > 0 && !body.empty()) {
      --corrupt_packs;
      body[body.size() / 2] ^= 1;
    }
    size_t most = pack && break_pack_after >= 0 ? size_t(break_pack_after) : body.size();
    for (size_t at = 0; at < std::min(most, body.size()); at += 1000) {
      size_t size = std::min({size_t(1000), body.size() - at, most - at});
      if (!receiver.write(reinterpret_cast<const uint8_t*>(body.data()) + at, size)) return false;
    }
    return most >= body.size();
  }

  static bool isEnd(const std::string& path, const std::string& end) {
    return path.size() >= end.size() && path.compare(path.size() - end.size(), end.size(), end) == 0;
  }

 private:
  using Answer = std::pair<int, std::string>;
  static Answer error(int status) {
    return {status, "{\"error\":\"some_code\",\"message\":\"A sentence from the server.\"}"};
  }

  Answer answer(const core::HttpRequest& request, int64_t& range_start) {
    std::string path = request.path;
    for (auto& [end, status] : answer_with) {
      if (isEnd(path, end)) return error(status);
    }
    JsonDocument body;
    if (request.body) REQUIRE_FALSE(deserializeJson(body, request.body));
    if (path == "/api/v1/status") {
      return {200, "{\"server_time_ms\":" + std::to_string(clock_.real_ms) + ",\"due\":3,\"ankiweb\":\"ok\",\"message\":\"" + message + "\"}"};
    }
    if (path == "/api/v1/reviews") return {200, apply(body)};
    if (path == "/api/v1/bundles") {
      if (building.empty()) makeBundle();
      return {202, "{\"bundle_id\":\"" + building + "\",\"status\":\"building\"}"};
    }
    std::string rest = path.substr(strlen("/api/v1/bundles/"));
    std::string id = rest.substr(0, rest.find('/'));
    auto found = bundles.find(id);
    if (found == bundles.end()) return error(404);
    Bundle& bundle = found->second;
    if (rest == id) {
      if (bundle.failed) return {200, "{\"status\":\"failed\",\"done\":0,\"total\":0,\"error\":\"internal_error\"}"};
      if (bundle.polls_left-- > 0) return {200, "{\"status\":\"building\",\"done\":" + std::to_string(bundle.polls_left % 2) + ",\"total\":4,\"error\":null}"};
      if (building == id) building.clear();
      return {200, "{\"status\":\"ready\",\"done\":4,\"total\":4,\"error\":null}"};
    }
    if (building == id) return error(409);
    if (isEnd(rest, "/manifest")) return {200, bundle.manifest};
    if (request.range_from < 0 || ignore_range) return {200, bundle.pack};
    if (request.range_from >= int64_t(bundle.pack.size())) return error(416);
    range_start = request.range_from;
    return {206, bundle.pack.substr(size_t(range_start))};
  }

  std::string apply(const JsonDocument& body) {
    REQUIRE(body["device_id"] == "test");
    REQUIRE(body["reviews"].size() <= 50);
    std::string results;
    for (JsonObjectConst review : body["reviews"].as<JsonArrayConst>()) {
      std::string id = review["review_id"], status = "applied", json;
      int64_t card_id = std::stoll(review["card_id"].as<std::string>());
      REQUIRE(id.size() == 32);
      REQUIRE(review["answered_at_ms"].is<int64_t>());
      REQUIRE(review["time_exact"].is<bool>());
      REQUIRE(bundles.count(review["bundle_id"].as<std::string>()));
      serializeJson(review, json);
      if (reviews.count(id)) {
        status = "duplicate";
        CHECK(reviews[id] == json);  // an ID always means the same answer
      } else if (verdicts.count(card_id)) {
        status = verdicts[card_id];
      } else {
        auto card = std::find_if(cards.begin(), cards.end(), [&](AnkiCard& c) { return c.id == card_id; });
        REQUIRE(card != cards.end());
        int rating = review["rating"];
        card->history.push_back(rating);
        if (rating == 1) card->steps_left = card->fail_steps;
        else if (rating == 4 || card->steps_left == 1) card->steps_left = 0;
        else if (rating == 3) --card->steps_left;
        card->due = card->steps_left > 0;
      }
      if (!reviews.count(id)) reviews[id] = json;
      if (forget_results > 0) {
        --forget_results;
        continue;
      }
      results += std::string(results.empty() ? "" : ",") + "{\"review_id\":\"" + id + "\",\"status\":\"" + status + "\",\"reason\":null}";
    }
    return "{\"results\":[" + results + "]}";
  }

  void makeBundle() {
    Bundle bundle;
    building = "bundle-" + std::to_string(++made_);
    std::string list;
    auto pages = [&](int count, const std::string& mark) {
      std::string places;
      for (int i = 0; i < count; ++i) {
        std::string page(reinterpret_cast<const char*>(kBlankPage), sizeof kBlankPage);
        page += mark + std::to_string(i) + building;  // after the picture's end, so that no two are the same
        places += (i ? ",[" : "[") + std::to_string(bundle.pack.size()) + "," + std::to_string(page.size()) + "]";
        bundle.pack += page;
      }
      return "[" + places + "]";
    };
    for (AnkiCard& card : cards) {
      if (!card.due) continue;
      std::string id = std::to_string(card.id);
      list += std::string(list.empty() ? "" : ",") + "{\"card_id\":\"" + id + "\",\"front\":" + pages(card.front_pages, id + "f") +
              ",\"back\":" + pages(card.back_pages, id + "b") + ",\"back_start\":" + std::to_string(card.back_start) +
              ",\"steps_left\":" + std::to_string(card.steps_left) + ",\"fail_steps\":" + std::to_string(card.fail_steps) + "}";
    }
    core::Sha256 hash;
    hash.add(reinterpret_cast<const uint8_t*>(bundle.pack.data()), bundle.pack.size());
    bundle.manifest = "{\"version\":1,\"bundle_id\":\"" + building + "\",\"created_at_ms\":" + std::to_string(clock_.real_ms) +
                      ",\"pack_size\":" + std::to_string(bundle.pack.size()) + ",\"pack_sha256\":\"" + hash.hex() + "\",\"cards\":[" + list + "]}";
    bundle.polls_left = build_polls;
    bundles[building] = bundle;
  }

  FakeClock& clock_;
  int made_ = 0;
};

inline const char* kGoodConfig =
    "# a comment\nwifi_ssid = Home\nwifi_password=a password\nserver_url = http://192.168.1.2:3345/\naccess_key = key\n";

// A device, its server, and a user who knows what they've answered.
struct World {
  FakeStorage storage;
  FakeClock clock;
  FakeServer server{clock};
  FakeDisplay display;
  FakeButtons buttons;
  FakePower power;
  core::Platform platform{storage, server, display, clock, buttons, power, randomBytes, "test"};
  std::unique_ptr<core::App> app;

  std::map<int64_t, std::vector<int>> plan;   // what the user will answer to each card, until it's finished
  std::map<int64_t, std::vector<int>> given;  // what they have answered, once the device moved on
  int cuts = 0;
  int next_cut_after = -1;  // a second cut, this many writes after the first

  World() { storage.files["config.txt"] = {kGoodConfig, strlen(kGoodConfig)}; }

  static void randomBytes(uint8_t* data, size_t size) {
    static thread_local uint32_t state = 1;  // the same on every run
    for (size_t i = 0; i < size; ++i) {
      state = state * 1664525 + 1013904223;
      data[i] = uint8_t(state >> 24);
    }
  }

  void addCard(int64_t id, std::vector<int> answers, int steps_left = 1, int fail_steps = 1) {
    FakeServer::AnkiCard card;
    card.id = id;
    card.steps_left = steps_left;
    card.fail_steps = fail_steps;
    server.cards.push_back(card);
    plan[id] = std::move(answers);
  }

  // Turns on, again and again if the power keeps going.
  void boot() {
    for (;;) {
      app = std::make_unique<core::App>(platform);
      if (survives([&] { app->begin(); })) return;
    }
  }
  void cutPower() {
    storage.losePower();
    turnedOff();
  }
  void turnedOff() {
    ++cuts;
    app.reset();
    power.asleep = false;
    buttons.waiting.clear();
    clock.losePower();
    storage.turnOn();
    storage.cut_at = next_cut_after < 0 ? -1 : storage.writes + next_cut_after;
    next_cut_after = -1;
  }
  template <typename Action>
  bool survives(Action action) {
    try {
      action();
      return true;
    } catch (const PowerCut&) {
      turnedOff();
      return false;
    }
  }

  void press(core::Button button, bool held = false) {
    buttons.waiting.push_back({button, held});
    clock.real_ms += 1000;
    app->loop();
  }
  // Nobody touches it for this long. If it falls asleep, everything in memory is gone, as on the T4.
  void leave(int64_t ms) {
    for (int64_t step; ms > 0; ms -= step) {
      step = std::min<int64_t>(ms, 1000);
      clock.real_ms += step;
      if (app) app->loop();
      else if (power.wake_after_ms && clock.real_ms - slept_at >= power.wake_after_ms) wake(core::Start::kTimer);
      if (app && power.asleep) app.reset(), slept_at = clock.real_ms;
    }
  }
  void wake(core::Start start = core::Start::kButton) {
    REQUIRE(power.asleep);
    power.asleep = false;
    app = std::make_unique<core::App>(platform);
    app->begin(start, core::Place(power.place));
  }
  int64_t slept_at = 0;
  void nap() {
    if (!app) boot();
    leave(200000);
    if (!app) survives([&] { wake(); });
  }
  void good() { press(core::Button::kGood); }
  void sync() { press(core::Button::kPageDown, true); }

  // Gets past any message, and to a card's front if there is one.
  void toCard() {
    for (int i = 0; i < 10 && app->screen() != core::Screen::kFront; ++i) {
      if (app->screen() == core::Screen::kHome && !app->session().left()) return;
      good();
    }
  }

  // Answers up to `most` cards as planned. Survives power cuts, and checks that no finished card comes back.
  void review(int most) {
    while (most > 0) {
      if (!app) boot();
      if (!survives([&] { toCard(); })) continue;
      if (app->screen() != core::Screen::kFront) return;
      int64_t id = app->session().current()->id;
      REQUIRE(display.last_page == std::to_string(id) + "f0" + app->journal().bundle_id);
      size_t number = given[id].size();
      if (number >= plan[id].size()) FAIL("card ", id, " came back after it was finished");
      int rating = plan[id][number];
      int unsent = app->journal().unsent;
      bool rated = false;
      bool lived = survives([&] {
        good();
        if (app->screen() != core::Screen::kBack) return;  // its picture couldn't be read. Try again
        rated = true;
        press(core::Button(int(core::Button::kAgain) + rating - 1));
        for (int i = 0; i < 5 && app->screen() == core::Screen::kMessage; ++i) good();
        REQUIRE(app->screen() != core::Screen::kMessage);
      });
      if (!lived) {
        boot();
        if (app->journal().unsent == unsent) continue;  // it wasn't saved, and the user never saw another card
        REQUIRE(app->journal().unsent == unsent + 1);
      } else if (!rated) {
        continue;
      }
      given[id].push_back(rating);
      --most;
    }
  }
  void syncOnce() {
    do {
      if (!app) boot();
    } while (!survives([&] { sync(); }));
  }

  // Every answer is in Anki's history once, in order, and every card was finished.
  void checkHistory() {
    for (auto& card : server.cards) {
      CAPTURE(card.id);
      CHECK(card.history == given[card.id]);
      CHECK(given[card.id] == plan[card.id]);
    }
  }
};

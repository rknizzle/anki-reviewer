// The small parts: hashes, settings, manifests, session order.
#include "bundle.h"
#include "config.h"
#include "draw.h"
#include "fakes.h"
#include "session.h"

using namespace core;

static std::string sha256(const std::string& text, size_t part) {
  Sha256 hash;
  for (size_t at = 0; at < text.size(); at += part) {
    hash.add(reinterpret_cast<const uint8_t*>(text.data()) + at, std::min(part, text.size() - at));
  }
  return hash.hex();
}

TEST_CASE("hashes match the published test values") {
  CHECK(crc32("123456789", 9) == 0xcbf43926);
  CHECK(crc32("6789", 4, crc32("12345", 5)) == 0xcbf43926);
  CHECK(sha256("", 1) == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
  CHECK(sha256("abc", 1) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
  for (size_t part : {1, 63, 64, 65, 1000}) {
    CHECK(sha256(std::string(1000000, 'a'), part) == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
  }
}

static std::string configProblem(const std::string& text, Config& config) {
  FakeStorage storage;
  storage.files["config.txt"] = {text, text.size()};
  return readConfig(storage, config);
}

TEST_CASE("settings") {
  Config config;
  CHECK(configProblem(kGoodConfig, config) == "");
  CHECK(config.wifi_ssid == "Home");
  CHECK(config.wifi_password == "a password");
  CHECK(config.server_url == "http://192.168.1.2:3345");
  CHECK(config.access_key == "key");

  // As Windows Notepad may save it, and an open network.
  CHECK(configProblem("\xef\xbb\xbfwifi_ssid=a = b\r\nwifi_password=\r\nserver_url=http://mac.local:1\r\naccess_key=k", config) == "");
  CHECK(config.wifi_ssid == "a = b");
  CHECK(config.wifi_password == "");
  CHECK(config.access_key == "k");
}

TEST_CASE("a bad setting names its line") {
  Config config;
  auto with = [&](const std::string& line) { return configProblem("wifi_ssid=a\nwifi_password=\n" + line, config); };
  CHECK(with("") == "config.txt has no server_url line.");
  CHECK(with("server_url=http://a") == "config.txt has no access_key line.");
  CHECK(with("server_url") == "Line 3 of config.txt has no = in it.");
  CHECK(with("server_ulr=http://a") == "Line 3 of config.txt: there's no setting called server_ulr.");
  CHECK(with("server_url=https://a") == "Line 3 of config.txt: server_url must start with http://.");
  CHECK(with("server_url=192.168.1.2") == "Line 3 of config.txt: server_url must start with http://.");
  for (const char* bad : {"http://", "http:///", "http://a/b", "http://a b", "http://a?b"}) {
    CHECK(with(std::string("server_url=") + bad) == "Line 3 of config.txt: server_url isn't a server's address.");
  }
  CHECK(with("access_key=") == "Line 3 of config.txt: access_key is empty.");
  CHECK(with("access_key=a b") == "Line 3 of config.txt: access_key isn't an access key.");
  CHECK(with("wifi_ssid=b") == "Line 3 of config.txt sets wifi_ssid a second time.");
  CHECK(configProblem("wifi_password=short", config) == "Line 1 of config.txt: wifi_password must be 8 to 64 characters.");
  CHECK(configProblem(std::string("w\0i\0", 4), config) == "config.txt isn't a plain text file.");
  CHECK(configProblem(std::string(10000, '\n'), config) == "config.txt isn't a plain text file.");
  FakeStorage empty;
  CHECK(readConfig(empty, config).rfind("There's no config.txt", 0) == 0);
}

// Session order

static std::vector<Card> makeCards(int count, int steps_left = 1, int fail_steps = 1) {
  std::vector<Card> cards;
  for (int i = 0; i < count; ++i) cards.push_back({i, 0, uint16_t(steps_left), uint16_t(fail_steps)});
  return cards;
}

TEST_CASE("each rating follows the steps_left table") {
  auto left_after = [](int steps_left, std::vector<int> ratings) {
    Session session;
    session.start(makeCards(1, steps_left, 2));
    size_t used = 0;
    for (int rating : ratings) used += session.left(), session.answer(0, rating);
    CHECK(used == ratings.size());  // not finished before the last one
    return session.left();
  };
  CHECK(left_after(1, {3}) == 0);
  CHECK(left_after(1, {2}) == 0);
  CHECK(left_after(1, {4}) == 0);
  CHECK(left_after(1, {1}) == 1);
  CHECK(left_after(1, {1, 3}) == 1);  // becomes fail_steps, which is 2
  CHECK(left_after(1, {1, 3, 3}) == 0);
  CHECK(left_after(1, {1, 2, 2}) == 1);
  CHECK(left_after(1, {1, 3, 2}) == 0);
  CHECK(left_after(3, {3, 3}) == 1);
  CHECK(left_after(3, {3, 3, 3}) == 0);
  CHECK(left_after(3, {2}) == 1);
  CHECK(left_after(3, {4}) == 0);
}

TEST_CASE("an unfinished card comes back after 10 others, or at the end") {
  Session session;
  session.start(makeCards(13));
  std::vector<int64_t> order;
  bool failed = false;
  while (const Card* card = session.current()) {
    order.push_back(card->id);
    bool fail = card->id == 0 && !failed;
    failed = failed || fail;
    session.answer(card->id, fail ? 1 : 3);
  }
  CHECK(order == std::vector<int64_t>{0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 0, 11, 12});

  session.start(makeCards(3));
  session.answer(0, 1);
  session.answer(1, 3);
  CHECK(session.current()->id == 2);
  session.answer(2, 3);
  CHECK(session.current()->id == 0);
  session.answer(2, 1);  // already finished
  session.answer(99, 1);
  CHECK(session.left() == 1);
}

// Manifests

static const std::string kHead = R"({"version":1,"bundle_id":"b-1","created_at_ms":1790000000000,"pack_size":100,"pack_sha256":"ab",)";
static const std::string kCard = R"({"card_id":"1700000000000","front":[[0,60]],"back":[[60,30],[90,10]],"back_start":1,"steps_left":2,"fail_steps":3})";

static Checked check(const std::string& text, Manifest& manifest, std::vector<Card>& cards) {
  FakeStorage storage;
  storage.files["manifest_a.json"] = {text, text.size()};
  return readManifest(storage, 'a', manifest, cards);
}

TEST_CASE("manifests") {
  Manifest manifest;
  std::vector<Card> cards;
  CHECK(check(kHead + "\"cards\":[]}", manifest, cards) == Checked::kGood);
  CHECK(cards.empty());
  CHECK(manifest.created_at_ms == 1790000000000);

  // The order of the keys and the spacing don't matter.
  std::string text = "{ \"cards\" : [ " + kCard + " ,\n" + kCard + " ] , " + kHead.substr(1);
  text.back() = '}';
  FakeStorage storage;
  storage.files["manifest_a.json"] = {text, text.size()};
  REQUIRE(readManifest(storage, 'a', manifest, cards) == Checked::kGood);
  REQUIRE(cards.size() == 2);
  CHECK(cards[1].id == 1700000000000);
  CHECK(cards[1].steps_left == 2);
  CHECK(cards[1].fail_steps == 3);
  CardPages pages;
  REQUIRE(readPages(storage, 'a', cards[1], pages) == Checked::kGood);
  CHECK(pages.front.size() == 1);
  CHECK(pages.back.size() == 2);
  CHECK(pages.back[1].offset == 90);
  CHECK(pages.back_start == 1);
}

TEST_CASE("a manifest that's cut short or wrong anywhere is refused") {
  Manifest manifest;
  std::vector<Card> cards;
  std::string whole = kHead + "\"cards\":[" + kCard + "," + kCard + "]}";
  REQUIRE(check(whole, manifest, cards) == Checked::kGood);
  for (size_t size = 0; size < whole.size(); ++size) CHECK(check(whole.substr(0, size), manifest, cards) == Checked::kBad);

  const std::pair<const char*, const char*> changes[] = {
      {"\"version\":1", "\"version\":2"},     {"[90,10]", "[90,11]"},           {"[90,10]", "[101,1]"},     {"[90,10]", "[90,0]"},
      {"[90,10]", "[-1,10]"},                 {"[90,10]", "[90]"},              {"[[0,60]]", "[]"},         {"\"back_start\":1", "\"back_start\":2"},
      {"\"steps_left\":2", "\"steps_left\":0"}, {"\"fail_steps\":3", "\"x\":3"}, {"\"1700000000000\"", "1"}, {"\"1700000000000\"", "\"1x\""},
      {"\"cards\"", "\"card\""},              {"\"pack_size\":100", "\"pack_size\":-1"}};
  for (auto& change : changes) {
    const char *from = change.first, *to = change.second;
    CAPTURE(to);
    std::string text = whole;
    text.replace(text.find(from), strlen(from), to);
    CHECK(check(text, manifest, cards) == Checked::kBad);
  }
}

TEST_CASE("only 320x240 pictures are drawn") {
  FakeStorage storage;
  FakeDisplay display;
  std::string page(reinterpret_cast<const char*>(kBlankPage), sizeof kBlankPage);
  storage.files["pack"] = {"xx" + page, page.size() + 2};
  auto file = storage.open("pack", Mode::kRead);
  uint32_t size = uint32_t(page.size());
  CHECK(display.page(*file, {2, size}));
  CHECK_FALSE(display.page(*file, {0, size}));
  CHECK_FALSE(display.page(*file, {2, size / 2}));
}

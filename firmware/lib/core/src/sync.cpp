#include "sync.h"

#include <ArduinoJson.h>

#include <algorithm>

#include "bundle.h"
#include "hash.h"

namespace core {
namespace {

constexpr size_t kBatch = 50;
constexpr int kCards = 200;  // the most the protocol allows. Anki's own daily limits decide how many there are
constexpr uint32_t kUploadSilenceMs = 60000;  // the server may first try AnkiWeb for most of a minute
constexpr int kTries = 5;                     // in a row without getting anywhere
constexpr uint32_t kRetryMs = 2000, kPollMs = 1000;
constexpr int64_t kResumeMs = 60 * 60 * 1000;  // an older download has yesterday's cards, or soon will
constexpr size_t kMaxReply = 32 * 1024;
constexpr uint32_t kFlushBytes = 64 * 1024;

// Where a reply goes: errors and short replies into `text`, a successful download into `file`.
class Reply : public HttpReceiver {
 public:
  explicit Reply(SyncObserver& observer) : observer_(observer) {}

  // A download to `path`, carrying on after the first `have` bytes. It may be `size` bytes long in all.
  Reply(SyncObserver& observer, Storage& storage, std::string path, uint32_t have, uint32_t size, const char* step)
      : observer_(observer), storage_(&storage), path_(std::move(path)), have_(have), size_(size), step_(step) {}

  bool begin(int new_status, int64_t range_start) override {
    status = new_status;
    if (!storage_ || status >= 300) return true;
    if (status != 206) have_ = 0;  // it's sending the whole file again
    else if (range_start != int64_t(have_)) return !(wrong = true);
    file_ = storage_->open(path_.c_str(), have_ ? Mode::kAppend : Mode::kCreate);
    if (!file_) storage_failed = true;
    return file_ != nullptr;
  }

  bool write(const uint8_t* data, size_t length) override {
    if (!file_) {
      text.append(reinterpret_cast<const char*>(data), length);
      return text.size() <= kMaxReply;
    }
    if (length > size_ - have_) return !(wrong = true);
    if (!file_->write(data, length)) {
      storage_failed = true;
      return false;
    }
    have_ += uint32_t(length);
    received += uint32_t(length);
    unflushed_ += uint32_t(length);
    if (unflushed_ >= kFlushBytes && !flush()) return false;
    if (step_) observer_.progress(step_, size_ ? int(uint64_t(have_) * 100 / size_) : 100);
    return keepGoing();
  }

  bool keepGoing() override {
    if (!observer_.keepGoing()) cancelled = true;
    return !cancelled;
  }

  // Closes the file. What did arrive is worth keeping even if the rest didn't.
  void finish() {
    if (file_) flush();
    file_.reset();
  }

  int status = 0;
  std::string text;
  uint32_t received = 0;
  bool complete = false;
  bool cancelled = false;
  bool storage_failed = false;
  bool wrong = false;  // not the part that was asked for, or longer than it can be

 private:
  bool flush() {
    unflushed_ = 0;
    if (!file_->flush()) storage_failed = true;
    return !storage_failed;
  }

  SyncObserver& observer_;
  Storage* storage_ = nullptr;
  std::string path_;
  uint32_t have_ = 0, size_ = 0, unflushed_ = 0;
  const char* step_ = nullptr;
  std::unique_ptr<File> file_;
};

class Sync {
 public:
  Sync(Platform& platform, const Config& config, Journal& journal, SyncObserver& observer)
      : platform_(platform), config_(config), journal_(journal), observer_(observer) {}

  SyncResult run() {
    observer_.progress("Joining the Wi-Fi", -1);
    Reply connection(observer_);
    if (!platform_.http.connect(config_, connection)) {
      platform_.http.disconnect();
      if (connection.cancelled) return cancelled();
      return failed("Can't join the Wi-Fi called " + config_.wifi_ssid + ". Check wifi_ssid and wifi_password in config.txt.");
    }
    observer_.progress("Asking the server", -1);
    bool good = getStatus() && setClock() && upload() && download();
    // Asked again, because making the bundle may have changed it. Nothing depends on it, so a failure here is ignored.
    if (good && !getStatus()) server_message_.clear();
    platform_.http.disconnect();
    return good ? SyncResult{SyncResult::kDone, server_message_} : result_;
  }

 private:
  // Each step returns false after setting result_.

  bool stop(SyncResult result) {
    result_ = std::move(result);
    return false;
  }
  static SyncResult cancelled() { return {SyncResult::kCancelled, ""}; }
  static SyncResult failed(std::string message) { return {SyncResult::kFailed, std::move(message)}; }
  static SyncResult storageFailed() { return {SyncResult::kStorageFailed, ""}; }

  // Why a request didn't work, for the user.
  SyncResult explain(const Reply& reply) {
    if (reply.cancelled) return cancelled();
    if (reply.storage_failed) return storageFailed();
    if (reply.status == 0) return failed("Can't reach the server at " + config_.server_url + ". Is it running, and is the address right?");
    if (reply.status == 401) return failed("The server refused the access key. Check access_key in config.txt.");
    if (reply.status == 404) return failed("There's no Anki handheld server at " + config_.server_url + ". Check server_url in config.txt.");
    JsonDocument json;
    const char* message = nullptr;
    if (reply.complete && reply.status >= 400 && !deserializeJson(json, reply.text)) message = json["message"];
    if (message && *message) return failed(message);
    return failed(reply.complete ? "The server's answer made no sense. Is server_url in config.txt right?"
                                 : "The connection to the server broke. Try again.");
  }

  void send(const HttpRequest& request, Reply& reply) {
    reply.complete = platform_.http.send(request, reply);
    reply.finish();
  }

  // False if the user cancelled.
  bool wait(uint32_t ms) {
    for (uint32_t waited = 0; waited < ms; waited += 50) {
      if (!observer_.keepGoing()) return false;
      platform_.clock.sleep(50);
    }
    return true;
  }

  bool getStatus() {
    Reply reply(observer_);
    send({"/api/v1/status"}, reply);
    JsonDocument json;
    if (!reply.complete || reply.status != 200) return stop(explain(reply));
    if (deserializeJson(json, reply.text) || !json["server_time_ms"].is<int64_t>()) return stop(explain(reply));
    server_time_ms_ = json["server_time_ms"].as<int64_t>();
    const char* message = json["message"];
    server_message_ = message ? message : "";
    clock_offset_ms_ = server_time_ms_ - platform_.clock.now();
    return true;
  }

  bool setClock() {
    // The answers first: if that fails, the clock still has to count as estimated for the next try.
    if (journal_.state().estimated > 0 && !journal_.correctTimes(clock_offset_ms_)) return stop(storageFailed());
    platform_.clock.set(platform_.clock.now() + clock_offset_ms_, ClockState::kExact);
    return journal_.setTime(platform_.clock.now()) || stop(storageFailed());
  }

  bool upload() {
    const int total = journal_.state().unsent;
    if (total == 0) return true;
    while (journal_.state().unsent > 0) {
      int sent = total - journal_.state().unsent;
      observer_.progress("Sending " + std::to_string(total) + (total == 1 ? " answer" : " answers"), sent * 100 / total);
      std::vector<Review> reviews;
      if (!journal_.unsent(kBatch, reviews)) return stop(storageFailed());
      std::string body = uploadBody(reviews);
      Reply reply(observer_);
      HttpRequest request{"/api/v1/reviews", body.c_str()};
      request.silence_ms = kUploadSilenceMs;
      send(request, reply);
      if (!reply.complete || reply.status != 200) return stop(explain(reply));
      std::vector<std::string> named = namedBy(reply.text, reviews);
      if (named.empty()) return stop(failed("The server didn't say what became of the answers. They're kept. Try again."));
      if (!journal_.markSent(named)) return stop(storageFailed());
    }
    // The server's time now is later than every answer it has just applied. See floor in download().
    return getStatus();
  }

  std::string uploadBody(const std::vector<Review>& reviews) {
    JsonDocument json;
    json["device_id"] = platform_.device_id;
    JsonArray list = json["reviews"].to<JsonArray>();
    for (const Review& review : reviews) {
      JsonObject item = list.add<JsonObject>();
      item["review_id"] = review.id;
      item["bundle_id"] = review.bundle_id;
      item["card_id"] = std::to_string(review.card_id);
      item["rating"] = review.rating;
      item["answered_at_ms"] = review.answered_at_ms;
      item["time_exact"] = review.time_exact;
      item["time_taken_ms"] = review.time_taken_ms;
    }
    std::string body;
    serializeJson(json, body);
    return body;
  }

  // The reviews the server has finished with. All four statuses are final, and nothing else is.
  static std::vector<std::string> namedBy(const std::string& text, const std::vector<Review>& reviews) {
    std::vector<std::string> named;
    JsonDocument json;
    if (deserializeJson(json, text)) return named;
    for (JsonObjectConst result : json["results"].as<JsonArrayConst>()) {
      std::string id = result["review_id"] | "", status = result["status"] | "";
      if (status != "applied" && status != "duplicate" && status != "skipped" && status != "rejected") continue;
      if (std::any_of(reviews.begin(), reviews.end(), [&](const Review& review) { return review.id == id; })) named.push_back(id);
    }
    return named;
  }

  // Downloading

  enum class Step {
    kGood,
    kAskAgain,  // this bundle is no use
    kDamaged,   // what arrived isn't right
    kStop,      // result_ is set
  };

  // Starts with `floor`: the server's time after the last upload. The server may still be making a bundle that was
  // asked for earlier, and gives that one again. If its cards were chosen before our answers were applied, they'd come
  // back and be counted twice, so such a bundle is refused.
  bool download() {
    const JournalState& state = journal_.state();
    slot_ = state.slot == 'a' ? 'b' : 'a';
    const int64_t age = server_time_ms_ - state.download_floor_ms;
    bool resuming = !state.download_id.empty() && age >= 0 && age < kResumeMs;
    bool damaged = false;
    for (int round = 0; round < 4; ++round) {
      if (!resuming && !askForBundle()) return false;
      resuming = false;
      Step step = waitUntilReady();
      if (step == Step::kGood) step = fetchManifest();
      if (step == Step::kGood) step = fetchPack();
      if (step == Step::kStop) return false;
      if (step == Step::kAskAgain) continue;
      if (step == Step::kGood) step = checkPack();
      if (step == Step::kStop) return false;
      if (step == Step::kGood) {
        if (!journal_.useBundle(manifest_.bundle_id, slot_, platform_.clock.now())) return stop(storageFailed());
        journal_.compact();  // if this fails, it's done the next time
        return true;
      }
      // Once can be bad luck. Twice, and the bundle itself may be bad, so the next sync asks for another.
      if (!clearSlot()) return stop(storageFailed());
      if (damaged) {
        if (!journal_.dropDownload()) return stop(storageFailed());
        break;
      }
      damaged = true;
      resuming = true;
    }
    return stop(failed(damaged ? "The new cards arrived damaged, so they were thrown away. Your old ones still work. Try again."
                               : "The server couldn't give us new cards. Try again in a few minutes."));
  }

  bool clearSlot() {
    for (const std::string& path : {packPath(slot_), manifestPath(slot_)}) {
      Found found = platform_.storage.find(path.c_str());
      if (found == Found::kUnknown || (found == Found::kYes && !platform_.storage.remove(path.c_str()))) return false;
    }
    return true;
  }

  // Leaves room on the card for answers.
  SyncResult downloadStorageFailed() {
    StorageProblem problem = platform_.storage.problem();
    clearSlot();
    if (problem != StorageProblem::kFull) return storageFailed();
    return failed("The SD card is too full for the new cards. Your old ones still work. Make room on it from a computer, then sync again.");
  }

  bool askForBundle() {
    observer_.progress("Asking for new cards", -1);
    Reply reply(observer_);
    std::string body = "{\"limit\":" + std::to_string(kCards) + "}";
    send({"/api/v1/bundles", body.c_str()}, reply);
    if (!reply.complete || reply.status != 202) return stop(explain(reply));
    JsonDocument json;
    std::string id;
    if (!deserializeJson(json, reply.text)) id = json["bundle_id"] | "";
    if (!isBundleId(id) || id == journal_.state().bundle_id) return stop(explain(reply));
    // Emptied before the journal names the download, so that what's there always belongs to it.
    if (!clearSlot() || !journal_.startDownload(id, server_time_ms_)) return stop(storageFailed());
    return true;
  }

  std::string address(const char* part) { return "/api/v1/bundles/" + journal_.state().download_id + part; }

  Step waitUntilReady() {
    for (int failures = 0; failures < kTries;) {
      Reply reply(observer_);
      std::string path = address("");
      send({path.c_str()}, reply);
      if (reply.cancelled) return stopStep(cancelled());
      JsonDocument json;
      if (reply.complete && reply.status == 404) return Step::kAskAgain;  // the server restarted, or deleted it
      if (reply.complete && reply.status == 200 && !deserializeJson(json, reply.text)) {
        std::string status = json["status"] | "";
        if (status == "ready") return Step::kGood;
        if (status == "failed") {
          if (!journal_.dropDownload()) return stopStep(storageFailed());
          std::string error = json["error"] | "";
          return stopStep(failed(error == "collection_busy"
                                     ? "The Anki collection is open somewhere else. Close Anki and try again."
                                     : "The server couldn't make the new cards. Its log says why."));
        }
        if (status == "building") {
          failures = 0;
          int done = json["done"] | 0, total = json["total"] | 0;
          if (done > 0 && total > 0) {
            observer_.progress("The server is making " + std::to_string(total) + " cards", int(int64_t(done) * 100 / total));
          } else {
            observer_.progress("The server is getting your cards ready. This can take a few minutes", -1);
          }
          if (!wait(kPollMs)) return stopStep(cancelled());
          continue;
        }
      }
      if (reply.complete && reply.status == 401) return stopStep(explain(reply));
      if (++failures == kTries) return stopStep(explain(reply));
      if (!wait(kRetryMs)) return stopStep(cancelled());
    }
    return Step::kStop;  // not reached
  }

  Step stopStep(SyncResult result) {
    stop(std::move(result));
    return Step::kStop;
  }

  Step fetchManifest() {
    std::vector<Card> cards;  // not needed yet: this is for the checks
    bool arrived = false;
    for (int failures = 0;; ++failures) {
      Checked checked = Checked::kBad;
      Found found = platform_.storage.find(manifestPath(slot_).c_str());
      if (found == Found::kYes) checked = readManifest(platform_.storage, slot_, manifest_, cards);
      if (found == Found::kUnknown || checked == Checked::kStorageFailed) return stopStep(storageFailed());
      if (checked == Checked::kGood && manifest_.bundle_id == journal_.state().download_id) {
        if (manifest_.created_at_ms >= journal_.state().download_floor_ms) return Step::kGood;
        return Step::kAskAgain;
      }
      if (arrived) return Step::kDamaged;
      observer_.progress("Getting the list of cards", -1);
      Reply reply(observer_, platform_.storage, manifestPath(slot_), 0, UINT32_MAX, nullptr);
      std::string path = address("/manifest");
      send({path.c_str()}, reply);
      if (reply.cancelled) return stopStep(cancelled());
      if (reply.storage_failed) return stopStep(downloadStorageFailed());
      if (reply.status == 404) return Step::kAskAgain;
      arrived = reply.complete && reply.status == 200;
      if (arrived) continue;  // to the checks above
      if (failures + 1 >= kTries) return stopStep(explain(reply));
      if (!wait(kRetryMs)) return stopStep(cancelled());
    }
  }

  Step fetchPack() {
    const std::string file = packPath(slot_);
    const char* step = "Getting the cards";
    for (int failures = 0;;) {
      uint32_t have = 0;
      Found found = platform_.storage.find(file.c_str(), &have);
      if (found == Found::kUnknown) return stopStep(storageFailed());
      if (found == Found::kYes && have == manifest_.pack_size) return Step::kGood;
      if (have > manifest_.pack_size) {
        if (!platform_.storage.remove(file.c_str())) return stopStep(storageFailed());
        have = 0;
      }
      observer_.progress(step, manifest_.pack_size ? int(uint64_t(have) * 100 / manifest_.pack_size) : 100);
      Reply reply(observer_, platform_.storage, file, have, manifest_.pack_size, step);
      std::string path = address("/pack");
      HttpRequest request{path.c_str()};
      if (have > 0) request.range_from = have;
      send(request, reply);
      if (reply.cancelled) return stopStep(cancelled());
      if (reply.storage_failed) return stopStep(downloadStorageFailed());
      if (reply.status == 404) return Step::kAskAgain;
      if (reply.wrong || reply.status == 416) return Step::kDamaged;
      if (reply.complete && reply.status < 300) {
        // All of it arrived, so if it's too short it isn't the manifest's pack.
        uint32_t size = 0;
        found = platform_.storage.find(file.c_str(), &size);
        if (found == Found::kUnknown) return stopStep(storageFailed());
        return size == manifest_.pack_size ? Step::kGood : Step::kDamaged;
      }
      if (reply.received > 0) failures = 0;
      if (++failures >= kTries) return stopStep(explain(reply));
      if (!wait(kRetryMs)) return stopStep(cancelled());
    }
  }

  // What's on the card, not what came over the network: that way it also finds a card that doesn't keep what it's given.
  Step checkPack() {
    observer_.progress("Checking the cards", -1);
    auto file = platform_.storage.open(packPath(slot_).c_str(), Mode::kRead);
    Sha256 hash;
    std::vector<uint8_t> part(4096);
    int got = -1;
    while (file && (got = file->read(part.data(), part.size())) > 0) {
      hash.add(part.data(), size_t(got));
      if (!observer_.keepGoing()) return stopStep(cancelled());
    }
    if (got < 0) return stopStep(storageFailed());
    return hash.hex() == manifest_.pack_sha256 ? Step::kGood : Step::kDamaged;
  }

  Platform& platform_;
  const Config& config_;
  Journal& journal_;
  SyncObserver& observer_;
  SyncResult result_{SyncResult::kFailed, ""};
  std::string server_message_;
  int64_t server_time_ms_ = 0;
  int64_t clock_offset_ms_ = 0;
  char slot_ = 'a';
  Manifest manifest_;
};

}  // namespace

SyncResult sync(Platform& platform, const Config& config, Journal& journal, SyncObserver& observer) {
  return Sync(platform, config, journal, observer).run();
}

}  // namespace core

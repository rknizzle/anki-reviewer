// The whole device: which screen is showing and what each button does there.
#pragma once

#include <string>

#include "config.h"
#include "journal.h"
#include "platform.h"
#include "session.h"
#include "sync.h"

namespace core {

enum class Screen { kHome, kFront, kBack, kSyncing, kMessage };

// Why the device is starting.
enum class Start {
  kTurnedOn,
  kButton,  // a front button woke it from sleep
  kTimer,   // it has slept for kOffAfterMs
};

// Without a press for this long it dims, and then sleeps. After that long asleep, it lets the power chip turn it off.
constexpr uint32_t kDimAfterMs = 60 * 1000, kSleepAfterMs = 3 * 60 * 1000, kOffAfterMs = 60 * 60 * 1000;

class App : private SyncObserver {
 public:
  explicit App(Platform& platform) : platform_(platform), journal_(platform.storage) {}

  // Once, first. `place` is what Power::sleep() was given, if it's waking up.
  void begin(Start start = Start::kTurnedOn, const Place& place = {});
  // Over and over: handles one button press, or dims and sleeps if there hasn't been one. A sync happens inside it.
  void loop();

  // For the simulator and the tests.
  Screen screen() const { return screen_; }
  const Session& session() const { return session_; }
  const JournalState& journal() const { return journal_.state(); }
  size_t page() const { return page_; }
  size_t pages() const { return screen_ == Screen::kFront ? pages_.front.size() : pages_.back.size(); }
  const std::string& message() const { return message_; }

 private:
  enum class After { kHome, kReload, kSaveAgain };  // what a button does on a message

  bool reload();
  void rest();
  Place place() const;
  // The only copy of an answer is in memory, where neither sleep nor turning off would leave it.
  bool unsaved() const { return screen_ == Screen::kMessage && after_ == After::kSaveAgain; }
  void goHome();
  void showHome();
  void showCard(const Place* place = nullptr);  // the next card, or where it was before it slept
  void showPage();
  void turnPage(int by);
  void rate(int rating);
  void save();
  void runSync();
  void showMessage(const std::string& title, const std::string& text, After after);
  void showStorageProblem(After after);
  void press(Button button);

  // SyncObserver
  bool keepGoing() override;
  void progress(const std::string& step, int percent) override;

  Platform& platform_;
  Journal journal_;
  Session session_;
  std::string config_problem_;
  Config config_;
  bool cards_damaged_ = false;

  Screen screen_ = Screen::kHome;
  After after_ = After::kHome;
  std::string message_;
  CardPages pages_;
  size_t page_ = 0;
  uint32_t shown_at_ = 0, flipped_at_ = 0, pressed_at_ = 0;

  Review answer_;  // the one being saved
  bool cancelled_ = false;
  std::string step_;
  int percent_ = 0;
};

}  // namespace core

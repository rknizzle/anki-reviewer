#include "app.h"

#include <algorithm>

#include "battery.h"
#include "draw.h"
#include "hash.h"

namespace core {
namespace {

constexpr uint32_t kIgnoreAfterFlipMs = 300;  // so that a double press can't rate the card
constexpr int kMiddle = kScreenWidth / 2;
constexpr const char* kChargeMe = "Charge me";

void clear(Display& display) { display.fill(0, 0, kScreenWidth, kScreenHeight, kWhite); }

void drawFrontButtons(Display& display, int y) {
  const uint16_t colors[] = {kAgainColor, kHardColor, kGoodColor, kEasyColor};
  for (int i = 0; i < 4; ++i) drawDot(display, kMiddle - 36 + i * 24, y, 7, colors[i]);
}

std::string count(size_t number, const char* one, const char* many) {
  return std::to_string(number) + " " + (number == 1 ? one : many);
}

std::string lastSync(int64_t age_ms, bool exact) {
  int64_t minutes = age_ms < 0 ? 0 : age_ms / 60000;
  std::string age = minutes < 1     ? "just now"
                    : minutes < 60  ? count(size_t(minutes), "minute ago", "minutes ago")
                    : minutes < 2880 ? count(size_t(minutes / 60), "hour ago", "hours ago")
                                    : count(size_t(minutes / 1440), "day ago", "days ago");
  // While the clock was off, time went by that we don't know of.
  return exact ? "Last synced " + age : minutes < 1 ? "Last synced a while ago" : "Last synced over " + age;
}

}  // namespace

void App::begin(Start start, const Place& place) {
  Power& power = platform_.power;
  if (start == Start::kTimer) {
    // Everything that has to be kept is on the SD card, or it wouldn't have slept. A front button still wakes it until
    // the power chip turns it off.
    power.keepOn(false);
    return power.sleep(place, 0);
  }
  power.keepOn(true);  // also after waking up, when it may just have been told the opposite
  pressed_at_ = platform_.clock.ticks();
  if (!reload()) showStorageProblem(After::kReload);
  else if (start == Start::kButton && session_.current() && session_.current()->id == place.card_id) showCard(&place);
  else goHome();
  power.setLight(Light::kFull);
}

// Nobody has pressed anything.
void App::rest() {
  uint32_t idle = platform_.clock.ticks() - pressed_at_;
  if (idle >= kSleepAfterMs && !unsaved()) {
    platform_.power.setLight(Light::kOff);
    platform_.power.sleep(place(), kOffAfterMs);
  } else if (idle >= kDimAfterMs) {
    platform_.power.setLight(Light::kDim);
  }
}

Place App::place() const {
  Place place = {};
  if (screen_ != Screen::kFront && screen_ != Screen::kBack) return place;
  place.card_id = session_.current()->id;
  // Up to the last press. What came after it was the wait for sleep.
  place.looked_ms = uint32_t(std::max(int32_t(pressed_at_ - shown_at_), int32_t(0)));
  place.page = uint16_t(page_);
  place.back = screen_ == Screen::kBack;
  return place;
}

// Works everything out again from what's on the SD card.
bool App::reload() {
  session_.start({});
  cards_damaged_ = false;
  if (!platform_.storage.mount() || !journal_.load()) return false;
  const JournalState& state = journal_.state();
  if (platform_.clock.state() == ClockState::kUnknown) {
    // Written down first, so that only answers from here on are corrected when the time is known.
    if (!journal_.clockLost(state.last_time_ms)) return false;
    platform_.clock.set(state.last_time_ms, ClockState::kEstimated);
  }
  config_problem_ = readConfig(platform_.storage, config_);
  if (state.bundle_id.empty()) return true;
  Manifest manifest;
  std::vector<Card> cards;
  Checked checked = readManifest(platform_.storage, state.slot, manifest, cards);
  if (checked == Checked::kStorageFailed) {
    // A missing file is damage. Anything else can be the card itself.
    if (platform_.storage.find(manifestPath(state.slot).c_str()) != Found::kNo) return false;
    checked = Checked::kBad;
  }
  if (checked == Checked::kBad || manifest.bundle_id != state.bundle_id) {
    cards_damaged_ = true;
    return true;
  }
  session_.start(std::move(cards));
  return journal_.answers([&](int64_t card_id, int rating) { session_.answer(card_id, rating); });
}

void App::loop() {
  ButtonEvent event;
  if (!platform_.buttons.next(event)) return rest();
  pressed_at_ = platform_.clock.ticks();
  platform_.power.setLight(Light::kFull);
  if (!event.held) {
    press(event.button);
  } else if (event.button == Button::kPageDown) {
    // An answer that isn't on the SD card yet comes first.
    if (unsaved()) press(Button::kGood);
    else runSync();
    pressed_at_ = platform_.clock.ticks();  // a sync can take longer than it stays awake
  }
}

void App::press(Button button) {
  if (button == Button::kPageUp || button == Button::kPageDown) {
    if (screen_ == Screen::kFront || screen_ == Screen::kBack) turnPage(button == Button::kPageUp ? -1 : 1);
    return;
  }
  switch (screen_) {
    case Screen::kHome:
      if (session_.left()) showCard();
      break;
    case Screen::kFront:
      screen_ = Screen::kBack;
      page_ = pages_.back_start;
      showPage();
      flipped_at_ = platform_.clock.ticks();
      break;
    case Screen::kBack:
      if (platform_.clock.ticks() - flipped_at_ >= kIgnoreAfterFlipMs) rate(int(button) - int(Button::kAgain) + 1);
      break;
    case Screen::kMessage:
      if (after_ == After::kSaveAgain) save();
      else if (after_ == After::kReload && !reload()) showStorageProblem(After::kReload);
      else goHome();
      break;
    case Screen::kSyncing:
      break;
  }
}

// Reviewing

void App::showCard(const Place* place) {
  const Card* card = session_.current();
  if (!card) return goHome();
  Checked checked = readPages(platform_.storage, journal_.state().slot, *card, pages_);
  if (checked == Checked::kStorageFailed) return showStorageProblem(After::kReload);
  if (checked == Checked::kBad) {
    return showMessage("Can't show this card", "Its file on the SD card is damaged. Hold page down to sync for new cards.", After::kHome);
  }
  screen_ = place && place->back ? Screen::kBack : Screen::kFront;
  page_ = place ? std::min<size_t>(place->page, pages() - 1) : 0;
  shown_at_ = platform_.clock.ticks() - (place ? place->looked_ms : 0);
  showPage();
  flipped_at_ = platform_.clock.ticks();
}

void App::showPage() {
  const std::vector<Page>& side = screen_ == Screen::kFront ? pages_.front : pages_.back;
  auto pack = platform_.storage.open(packPath(journal_.state().slot).c_str(), Mode::kRead);
  if (!pack) return showStorageProblem(After::kReload);
  if (!platform_.display.page(*pack, side[page_])) {
    return showMessage("Can't show this card",
                       "Its picture can't be read from the SD card. Try again, or hold page down to sync for new cards.", After::kReload);
  }
  if (page_ > 0) drawMoreAbove(platform_.display);
  if (page_ + 1 < side.size()) drawMoreBelow(platform_.display);
  platform_.display.show(screen_ == Screen::kFront ? "front" : "back");
}

void App::turnPage(int by) {
  if (by < 0 ? page_ == 0 : page_ + 1 >= pages()) return;
  page_ += size_t(by);
  showPage();
}

void App::rate(int rating) {
  uint8_t id[16];
  platform_.random(id, sizeof id);
  answer_ = Review();
  answer_.id = toHex(id, sizeof id);
  answer_.bundle_id = journal_.state().bundle_id;
  answer_.card_id = session_.current()->id;
  answer_.rating = rating;
  answer_.answered_at_ms = platform_.clock.now();
  answer_.time_exact = platform_.clock.state() == ClockState::kExact;
  answer_.time_taken_ms = platform_.clock.ticks() - shown_at_;
  if (!journal_.add(answer_)) return showStorageProblem(After::kSaveAgain);
  session_.answer(answer_.card_id, rating);
  showCard();
}

// After a failure, when the answer may or may not be on the SD card, and the card may have been changed on a computer.
// Adding it again is harmless, because the journal only counts it once.
void App::save() {
  if (!reload() || !journal_.add(answer_) || !reload()) return showStorageProblem(After::kSaveAgain);
  showCard();
}

// Syncing

void App::runSync() {
  if (tooLowToSync(platform_.power.battery())) {
    return showMessage(kChargeMe, "The battery is too low to sync. Your answers are safe.", After::kHome);
  }
  // Everything again, because it may be a different SD card by now, or another config.txt.
  if (!reload()) return showStorageProblem(After::kReload);
  if (!config_problem_.empty()) return showMessage("Can't sync", config_problem_, After::kHome);

  screen_ = Screen::kSyncing;
  cancelled_ = false;
  step_.clear();
  SyncResult result = sync(platform_, config_, journal_, *this);
  StorageProblem problem = platform_.storage.problem();
  bool loaded = reload();
  if (!loaded) return showStorageProblem(After::kReload);
  if (result.outcome == SyncResult::kStorageFailed) {
    return showMessage("Can't sync", problem == StorageProblem::kFull
                                         ? "The SD card is full. Make room on it from a computer, then try again. Your answers are safe."
                                         : "The SD card didn't work for a moment. Try again. Your answers are safe.",
                       After::kHome);
  }
  if (result.outcome == SyncResult::kFailed) return showMessage("Can't sync", result.message, After::kHome);
  if (result.outcome == SyncResult::kDone && !result.message.empty()) return showMessage("Synced, with a note", result.message, After::kHome);
  goHome();
}

bool App::keepGoing() {
  ButtonEvent event;
  while (platform_.buttons.next(event)) {
    if (event.button == Button::kPageUp) cancelled_ = true;
  }
  return !cancelled_;
}

void App::progress(const std::string& step, int percent) {
  if (percent >= 0) percent = percent < 100 ? percent / 5 * 5 : 100;  // drawing takes time
  if (step == step_ && percent == percent_) return;
  step_ = step;
  percent_ = percent;
  Display& display = platform_.display;
  clear(display);
  drawText(display, kLargeFont, kMiddle, 40, "Syncing", kBlack, Align::kCenter);
  drawParagraph(display, kSmallFont, 92, step, kBlack, 3, Align::kCenter);
  if (percent >= 0) {
    display.fill(40, 166, 240, 8, kLight);
    display.fill(40, 166, 240 * percent / 100, 8, kGoodColor);
  }
  drawText(display, kSmallFont, kMiddle, 206, "Page up cancels", kQuiet, Align::kCenter);
  display.show("syncing");
}

// Home and messages

void App::goHome() {
  screen_ = Screen::kHome;
  showHome();
}

void App::showHome() {
  Display& display = platform_.display;
  const JournalState& state = journal_.state();
  const size_t left = session_.left();
  clear(display);
  Battery battery = platform_.power.battery();
  const bool low = tooLowToSync(battery);
  int percent = batteryPercent(battery.millivolts);
  std::string charge = low ? kChargeMe : percent < 0 ? "" : "Battery " + std::to_string(percent) + "%";
  drawText(display, kSmallFont, kScreenWidth - 14, 10, charge, low ? kAgainColor : kQuiet, Align::kRight);

  std::string title, detail;
  if (left) {
    title = count(left, "card left", "cards left");
    detail = "Press a colored button";
    drawFrontButtons(display, 140);
  } else if (cards_damaged_) {
    title = "Cards damaged";
    detail = "Sync to get them again";
  } else if (state.bundle_id.empty()) {
    title = "No cards yet";
  } else {
    title = session_.total() ? "All done" : "Nothing to study";
  }
  drawText(display, kLargeFont, kMiddle, 58, title, kBlack, Align::kCenter);
  if (!detail.empty()) drawText(display, kSmallFont, kMiddle, 100, detail, kBlack, Align::kCenter);

  if (!config_problem_.empty()) {
    drawParagraph(display, kSmallFont, 162, config_problem_, kAgainColor, 3, Align::kCenter);
  } else {
    int64_t age = platform_.clock.now() - state.synced_at_ms;
    std::string synced = state.synced_at_ms ? lastSync(age, platform_.clock.state() == ClockState::kExact) : "Never synced";
    if (state.unsent) drawText(display, kSmallFont, kMiddle, 160, count(size_t(state.unsent), "answer to send", "answers to send"), kQuiet, Align::kCenter);
    drawText(display, kSmallFont, kMiddle, 183, synced, kQuiet, Align::kCenter);
    drawText(display, kSmallFont, kMiddle, 206, "Hold page down to sync", kBlack, Align::kCenter);
  }
  display.show(left || !session_.total() ? "home" : "done");
}

void App::showMessage(const std::string& title, const std::string& text, After after) {
  screen_ = Screen::kMessage;
  after_ = after;
  message_ = text;
  Display& display = platform_.display;
  clear(display);
  drawParagraph(display, kLargeFont, 20, title, kBlack, 1);
  drawParagraph(display, kSmallFont, 62, text, kBlack, 6);
  drawFrontButtons(display, 218);
  display.show("message");
}

void App::showStorageProblem(After after) {
  std::string text;
  const char* title = "SD card problem";
  switch (platform_.storage.problem()) {
    case StorageProblem::kNoCard:
      title = "No SD card";
      text = "Put the SD card in, then press a colored button.";
      break;
    case StorageProblem::kFull:
      title = "SD card full";
      text = "Make room on the SD card from a computer, put it back, then press a colored button.";
      break;
    case StorageProblem::kFailed:
      text = "The SD card can't be read or written. Take it out, put it back, then press a colored button.";
      break;
  }
  if (after == After::kSaveAgain) text = "Your last answer isn't saved yet, so leave the device on. " + text;
  showMessage(title, text, after);
}

}  // namespace core

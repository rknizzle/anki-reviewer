// The handheld on a Mac: lib/core with a folder as the SD card. --help says how to use it.

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <fstream>
#include <functional>
#include <map>
#include <poll.h>
#include <sstream>
#include <string>
#include <termios.h>
#include <time.h>
#include <unistd.h>
#include <vector>

#include "app.h"
#include "faulty_http.h"
#include "folder_storage.h"
#include "screen.h"
#include "self_test.h"

namespace {

const char* kHelp = R"(Usage: program --sd FOLDER [--out FOLDER] [--self-test] (--interactive | --script FILE | COMMAND...)

The folder given with --sd is the SD card, and needs a config.txt. --out is where a PNG of every screen goes.
The device starts as if it had just been turned on. A script has the same commands, with # for comments.
--self-test turns it on with page up held, which opens the self-test.

Buttons:        again hard good easy (all of them also flip a card), up, down, hold-down (syncs)
Time:           wait MS (nothing really waits). The device dims after 60000 and sleeps after 180000. After 3600000 more
                it turns off, and then only power-button turns it on. A front button wakes it from sleep
Power:          power-button (starts it again), power-cut, or cut-at-write N: the power goes halfway through the Nth write to the SD card from now.
                The program then ends with exit code 9. Run it again with the same folder to turn it back on.
                battery MV (millivolts. Under 3400 it won't sync, and 0 is no battery), usb-in, usb-out
Network:        offline, online
                lose-reply (the next upload arrives, but its reply doesn't)
                break-download N (the next download of the cards stops after N bytes)
                corrupt-download N (the next N downloads of the cards have a wrong byte)
                up-after MS (page up is pressed that long after the next command starts, to cancel a sync)
SD card:        sd-remove, sd-insert, sd-full, sd-ok
Several times:  COMMAND*N

Keys with --interactive: 1 2 3 4 are the front buttons, the arrows or u and d page up and down, s holds page down.
c cuts the power, o goes offline or online, r takes the SD card out or puts it in, and q ends it.
)";

int64_t realMs() { return int64_t(clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1000000); }

struct SimClock : core::Clock {
  int64_t skipped = 0, offset = 0;
  bool hurry = false;
  core::ClockState now_is = core::ClockState::kUnknown;

  int64_t elapsed() const { return realMs() + skipped; }
  uint32_t ticks() override { return uint32_t(elapsed()); }
  // A script asks the server ten times as often. Only `wait` moves the time on, so that it never gets ahead of the
  // server's by itself.
  void sleep(uint32_t ms) override { usleep(ms * (hurry ? 100 : 1000)); }
  int64_t now() override { return elapsed() + offset; }
  core::ClockState state() override { return now_is; }
  void set(int64_t now_ms, core::ClockState state) override {
    offset += now_ms - now();
    now_is = state;
  }
};

struct SimButtons : core::Buttons {
  std::deque<core::ButtonEvent> waiting;
  int64_t up_at = 0;
  std::function<void()> read_keys;

  bool next(core::ButtonEvent& event) override {
    if (up_at && realMs() >= up_at) {
      up_at = 0;
      waiting.push_back({core::Button::kPageUp, false});
    }
    if (read_keys) read_keys();
    if (waiting.empty()) return false;
    event = waiting.front();
    waiting.pop_front();
    return true;
  }
  uint8_t pressed = 0;
  uint8_t down() override { return pressed; }
};

// The battery, the light, and a power chip that turns everything off after half a minute asleep, if it's allowed to.
// Nobody knows yet how long the real one takes.
struct SimPower : core::Power {
  static constexpr int64_t kTurnsOffAfterMs = 30000;
  core::Battery now = {3900, false};
  core::Light light = core::Light::kOff;
  bool kept_on = false, asleep = false, off = false;
  core::Place place = {};
  uint32_t wake_after_ms = 0;

  core::Battery battery() override { return now; }
  bool chipAnswers() override { return true; }
  void setLight(core::Light new_light) override { light = new_light; }
  void keepOn(bool keep) override { kept_on = keep; }
  void sleep(const core::Place& where, uint32_t ms) override { asleep = true, place = where, wake_after_ms = ms; }
};

const std::map<std::string, core::Button> kButtons = {{"again", core::Button::kAgain}, {"hard", core::Button::kHard},
                                                      {"good", core::Button::kGood},   {"easy", core::Button::kEasy},
                                                      {"up", core::Button::kPageUp},   {"down", core::Button::kPageDown}};

class Simulator {
 public:
  Simulator(const std::string& sd, const std::string& out, bool interactive)
      : storage_(sd),
        screen_(out, interactive),
        platform_{storage_, http_, screen_, clock_, buttons_, power_,
                  [](uint8_t* data, size_t size) { arc4random_buf(data, size); }, "simulator"} {
    clock_.hurry = !interactive;
  }

  void turnOn() {
    self_test_.reset();
    clock_.now_is = core::ClockState::kUnknown;
    power_.place = {};
    start(core::Start::kTurnedOn);
  }

  // As turnOn() with page up held.
  void selfTest() {
    clock_.now_is = core::ClockState::kUnknown;
    self_test_ = std::make_unique<core::SelfTest>(platform_);
    self_test_->begin();
  }

  // False if there's no such command.
  bool run(const std::string& name, int64_t number) {
    auto button = kButtons.find(name);
    if (button != kButtons.end()) press({button->second, false});
    else if (name == "hold-down") press({core::Button::kPageDown, true});
    else if (name == "wait") wait(number);
    else if (name == "power-cut" || name == "power-button") turnOn();
    else if (name == "battery") power_.now.millivolts = int(number);
    else if (name == "usb-in" || name == "usb-out") power_.now.charging = name == "usb-in";
    else if (name == "cut-at-write") storage_.cut_at_write = int(number);
    else if (name == "offline" || name == "online") http_.offline = name == "offline";
    else if (name == "lose-reply") http_.lose_reply = true;
    else if (name == "break-download") http_.break_download_at = number;
    else if (name == "corrupt-download") http_.corrupt_downloads = int(number);
    else if (name == "up-after") buttons_.up_at = realMs() + number;
    else if (name == "sd-remove" || name == "sd-insert") storage_.removed = name == "sd-remove";
    else if (name == "sd-full" || name == "sd-ok") storage_.full = name == "sd-full";
    else return false;
    while (!buttons_.waiting.empty()) pass();
    return true;
  }

  std::string state() const {
    static const char* const kNames[] = {"home", "front", "back", "syncing", "message"};
    std::ostringstream text;
    if (self_test_) return "screen=self-test";
    if (!app_) return power_.off ? "screen=off" : "screen=asleep";
    const core::JournalState& journal = app_->journal();
    text << "screen=" << kNames[int(app_->screen())] << " left=" << app_->session().left() << " unsent=" << journal.unsent
         << " bundle=" << (journal.bundle_id.empty() ? "-" : journal.bundle_id) << " light=" << (power_.light == core::Light::kDim ? "dim" : "full");
    if (app_->screen() == core::Screen::kFront || app_->screen() == core::Screen::kBack) {
      text << " card=" << app_->session().current()->id << " page=" << app_->page() + 1 << "/" << app_->pages();
    }
    if (app_->screen() == core::Screen::kMessage) text << " message=" << app_->message();
    return text.str();
  }

  void interact(bool self_test) {
    termios before;
    tcgetattr(STDIN_FILENO, &before);
    termios raw = before;
    raw.c_lflag &= ~tcflag_t(ICANON | ECHO);
    tcsetattr(STDIN_FILENO, TCSANOW, &raw);
    buttons_.read_keys = [this] { readKeys(); };
    if (self_test) selfTest();
    else turnOn();
    status();
    while (!quit_) {
      if (cut_) {
        cut_ = false;
        turnOn();
        status();
      }
      const std::string before = state();
      pass();
      if (before != state()) status();
      usleep(20000);
    }
    tcsetattr(STDIN_FILENO, TCSANOW, &before);
  }

 private:
  void start(core::Start start) {
    power_.asleep = power_.off = false;
    buttons_.waiting.clear();
    app_ = std::make_unique<core::App>(platform_);
    app_->begin(start, core::Place(power_.place));
    fallAsleep();
  }

  // On the T4, sleeping doesn't return, and what was in memory is gone.
  void fallAsleep() {
    if (!power_.asleep) return;
    app_.reset();
    slept_at_ = clock_.elapsed();
  }

  void press(core::ButtonEvent event) {
    if (app_ || self_test_) buttons_.waiting.push_back(event);
    else if (!power_.off && event.button <= core::Button::kEasy) start(core::Start::kButton);  // and that's all it does
  }

  // One turn of the loop, awake or not.
  void pass() {
    if (self_test_) {
      // Its buttons light up while they're down.
      buttons_.pressed = buttons_.waiting.empty() ? 0 : uint8_t(1 << int(buttons_.waiting.front().button));
      if (self_test_->loop()) return;
      self_test_.reset();
      return turnOn();
    }
    if (app_) {
      app_->loop();
      return fallAsleep();
    }
    if (buttons_.read_keys) buttons_.read_keys();
    if (app_) return;  // that woke it
    const int64_t asleep = clock_.elapsed() - slept_at_;
    if (!power_.off && power_.wake_after_ms && asleep >= power_.wake_after_ms) start(core::Start::kTimer);
    else if (!power_.kept_on && asleep >= SimPower::kTurnsOffAfterMs) power_.off = true;
  }

  void wait(int64_t ms) {
    for (int64_t step; ms > 0; ms -= step) {
      clock_.skipped += step = std::min<int64_t>(ms, 1000);
      pass();
    }
  }

  void status() {
    printf("%s%s%s\r\n1 2 3 4: again hard good easy   u d: page   s: sync   o: on/offline   r: SD card   c: cut power   q: quit\r\n",
           state().c_str(), http_.offline ? "  OFFLINE" : "", storage_.removed ? "  NO SD CARD" : "");
    fflush(stdout);
  }

  void readKeys() {
    pollfd input{STDIN_FILENO, POLLIN, 0};
    while (poll(&input, 1, 0) > 0) {
      char keys[8];
      ssize_t got = read(STDIN_FILENO, keys, sizeof keys);
      if (got <= 0) quit_ = true;
      if (got <= 0) return;
      std::string text(keys, size_t(got));
      if (text == "\x1b[A") text = "u";
      if (text == "\x1b[B") text = "d";
      for (char key : text) {
        size_t button = std::string("1234ud").find(key);
        if (button != std::string::npos) press({core::Button(button), false});
        else if (key == 's') press({core::Button::kPageDown, true});
        else if (key == 'c') cut_ = true;
        else if (key == 'o') http_.offline = !http_.offline, status();
        else if (key == 'r') storage_.removed = !storage_.removed, status();
        else if (key == 'q') quit_ = true;
      }
    }
  }

  FolderStorage storage_;
  Screen screen_;
  SimClock clock_;
  FaultyHttp http_{clock_};
  SimButtons buttons_;
  SimPower power_;
  core::Platform platform_;
  std::unique_ptr<core::App> app_;
  std::unique_ptr<core::SelfTest> self_test_;
  int64_t slept_at_ = 0;
  bool quit_ = false, cut_ = false;
};

int usage(const std::string& problem) {
  fprintf(stderr, "%s\nTry --help.\n", problem.c_str());
  return 2;
}

}  // namespace

int main(int count, char** arguments) {
  std::string sd, out, script;
  bool interactive = false, self_test = false;
  std::vector<std::string> words;
  for (int i = 1; i < count; ++i) {
    std::string argument = arguments[i];
    if (argument == "--help") return fputs(kHelp, stdout), 0;
    if (argument == "--interactive") interactive = true;
    else if (argument == "--self-test") self_test = true;
    else if (argument == "--sd" || argument == "--out" || argument == "--script") {
      if (++i == count) return usage(argument + " needs a value.");
      (argument == "--sd" ? sd : argument == "--out" ? out : script) = arguments[i];
    } else words.push_back(argument);
  }
  if (sd.empty()) return usage("--sd is missing.");
  if (!script.empty()) {
    std::ifstream file(script);
    if (!file) return usage("Can't read " + script + ".");
    for (std::string line; std::getline(file, line);) {
      std::istringstream parts(line.substr(0, line.find('#')));
      for (std::string word; parts >> word;) words.push_back(word);
    }
  }

  setvbuf(stdout, nullptr, _IOLBF, 0);
  Simulator simulator(sd, out, interactive);
  if (interactive) return simulator.interact(self_test), 0;

  if (self_test) simulator.selfTest();
  else simulator.turnOn();
  printf("on: %s\n", simulator.state().c_str());
  for (size_t i = 0; i < words.size(); ++i) {
    std::string name = words[i];
    int times = 1;
    size_t star = name.find('*');
    if (star != std::string::npos) times = atoi(name.c_str() + star + 1), name.resize(star);
    int64_t number = 0;
    for (const char* takes_number : {"wait", "battery", "cut-at-write", "break-download", "corrupt-download", "up-after"}) {
      if (name != takes_number) continue;
      if (i + 1 == words.size() || words[i + 1].find_first_not_of("0123456789") != std::string::npos) return usage(name + " needs a number.");
      number = atoll(words[++i].c_str());
    }
    for (int time = 0; time < times; ++time) {
      if (!simulator.run(name, number)) return usage("There's no command called " + name + ".");
      printf("%s: %s\n", name.c_str(), simulator.state().c_str());
    }
  }
  return 0;
}

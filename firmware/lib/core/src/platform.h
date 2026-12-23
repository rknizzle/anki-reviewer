// What the device's logic needs from the hardware. The simulator and the tests have their own versions of these.
// Nothing here or in the rest of lib/core throws, and nothing needs exceptions or RTTI.
#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>

namespace core {

struct Config;
struct Page;

constexpr int kScreenWidth = 320;
constexpr int kScreenHeight = 240;

// SD card

class File {
 public:
  virtual ~File() = default;  // closes it
  // Bytes read, 0 at the end, -1 if the card can't be read.
  virtual int read(uint8_t* data, size_t size) = 0;
  virtual bool seek(uint32_t position) = 0;
  // False unless everything was written.
  virtual bool write(const uint8_t* data, size_t size) = 0;
  // Once this returns true, everything written so far survives a power cut.
  virtual bool flush() = 0;
};

enum class Mode { kRead, kAppend, kCreate };  // kAppend makes a missing file, kCreate empties an existing one
enum class Found { kYes, kNo, kUnknown };     // kUnknown: the card can't be read
enum class StorageProblem { kFailed, kNoCard, kFull };

// Files are all in the card's root. There is no rename: on FAT a power cut during one can leave two names for the
// same data, and deleting either then destroys both.
class Storage {
 public:
  virtual ~Storage() = default;
  // Finds the card, forgetting anything cached about one that was there before. Called again after every problem.
  virtual bool mount() = 0;
  virtual std::unique_ptr<File> open(const char* path, Mode mode) = 0;  // null if it can't
  virtual Found find(const char* path, uint32_t* size = nullptr) = 0;
  virtual bool remove(const char* path) = 0;
  // Why the last call that failed did.
  virtual StorageProblem problem() = 0;
};

// Network

class HttpReceiver {
 public:
  virtual ~HttpReceiver() = default;
  // The reply has started. range_start is the first byte in Content-Range, or -1. False: stop, it isn't wanted.
  virtual bool begin(int status, int64_t range_start) = 0;
  virtual bool write(const uint8_t* data, size_t size) = 0;  // part of the body. False: stop
  // Called several times a second for as long as a request or a connection takes. False: give up now.
  virtual bool keepGoing() = 0;
};

struct HttpRequest {
  const char* path = "";
  const char* body = nullptr;  // a JSON body makes it a POST, otherwise it's a GET
  int64_t range_from = -1;     // Range: bytes=<range_from>-
  uint32_t silence_ms = 30000;  // give up after this long without a byte from the server
};

class Http {
 public:
  virtual ~Http() = default;
  // Joins the Wi-Fi. The rest of the settings are for send(), which adds server_url and the access key.
  virtual bool connect(const Config& config, HttpReceiver& receiver) = 0;
  virtual void disconnect() = 0;
  // True only if the whole reply arrived and was accepted, whatever its status.
  virtual bool send(const HttpRequest& request, HttpReceiver& receiver) = 0;
};

// Screen. Colors are RGB565.

class Display {
 public:
  virtual ~Display() = default;
  virtual void fill(int x, int y, int width, int height, uint16_t color) = 0;
  virtual void pixels(int x, int y, int width, int height, const uint16_t* colors) = 0;  // row by row
  // One page of a card, over the whole screen. False if it can't be read or isn't a 320x240 baseline JPEG. This one
  // decodes it in small blocks through pixels(). Replace it if the hardware has a faster way.
  virtual bool page(File& pack, const Page& page);
  virtual void show(const char* name) = 0;  // the screen is complete. The name is for the simulator's files
};

// Time

enum class ClockState {
  kUnknown,    // the power was off, so now() means nothing
  kEstimated,  // running, but from a guess
  kExact,      // set from the server
};

class Clock {
 public:
  virtual ~Clock() = default;
  virtual uint32_t ticks() = 0;  // milliseconds, from any start. Wraps
  virtual void sleep(uint32_t ms) = 0;
  // Milliseconds since 1970. This and state() have to carry on through deep sleep, and be lost together.
  virtual int64_t now() = 0;
  virtual ClockState state() = 0;
  virtual void set(int64_t now_ms, ClockState state) = 0;
};

// Buttons

enum class Button { kAgain, kHard, kGood, kEasy, kPageUp, kPageDown };

struct ButtonEvent {
  Button button;
  // Page down held for 1.5 seconds. A page down that turns into a hold must not also be reported as a press, so its
  // press is reported when it's let go. The others are reported when pressed.
  bool held;
};

class Buttons {
 public:
  virtual ~Buttons() = default;
  // The oldest press not yet reported, debounced. Doesn't wait. A button that was already down when the device started,
  // such as the one that woke it, isn't reported until it's let go and pressed again.
  virtual bool next(ButtonEvent& event) = 0;
  virtual uint8_t down() = 0;  // the ones that are down now, those too: bit n is Button(n). For the self-test
};

// Power

struct Battery {
  int millivolts;  // the battery's own voltage, averaged
  bool charging;   // the power chip says that USB is charging it, or that it's full
};

enum class Light { kOff, kDim, kFull };

// Where the device was when it went to sleep. It's kept in memory that lasts through deep sleep, so it's plain data.
struct Place {
  int64_t card_id;     // 0: no card was showing
  uint32_t looked_ms;  // how long the card had been looked at
  uint16_t page;
  bool back;
};

class Power {
 public:
  virtual ~Power() = default;
  virtual Battery battery() = 0;
  virtual bool chipAnswers() = 0;
  virtual void setLight(Light light) = 0;
  // Whether the power chip has to stay on when the device uses next to nothing, or may turn everything off.
  virtual void keepOn(bool keep) = 0;
  // Sleeps until a front button is pressed or, if wake_after_ms isn't 0, for that long. On the T4 this doesn't return:
  // the chip starts again, and App::begin() is told why and given the place.
  virtual void sleep(const Place& place, uint32_t wake_after_ms) = 0;
};

struct Platform {
  Storage& storage;
  Http& http;
  Display& display;
  Clock& clock;
  Buttons& buttons;
  Power& power;
  void (*random)(uint8_t* data, size_t size);  // must not repeat after a restart
  const char* device_id;                       // 1 to 64 characters
};

}  // namespace core

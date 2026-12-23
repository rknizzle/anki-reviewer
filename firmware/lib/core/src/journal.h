// The one record of everything that must survive a power cut: answers, which bundle is in use, and the time.
//
// The format is under "On the SD card" in docs/design.md. In short: one line per event with a checksum, added to the
// end and flushed. Lines are only ever dropped by writing the whole journal to the other of two files.
#pragma once

#include <functional>
#include <string>
#include <vector>

#include "platform.h"

namespace core {

struct Review {
  std::string id;  // 32 hex digits
  std::string bundle_id;
  int64_t card_id = 0;
  int rating = 0;
  int64_t answered_at_ms = 0;
  bool time_exact = false;
  int64_t time_taken_ms = 0;
};

// What the lines add up to.
struct JournalState {
  std::string bundle_id;  // the bundle in use, or empty
  char slot = 0;          // where it is: 'a' or 'b'
  int64_t synced_at_ms = 0;
  int64_t last_time_ms = 0;  // the last time that was written down
  int unsent = 0;
  int estimated = 0;  // unsent answers whose time can still be corrected: given since the clock last lost the time

  // The download that was started last, if nothing has been answered since. Otherwise it's useless: its cards were
  // chosen without those answers.
  std::string download_id;
  int64_t download_floor_ms = 0;
};

bool isBundleId(const std::string& text);

class Journal {
 public:
  explicit Journal(Storage& storage) : storage_(storage) {}

  // Every bool here is false if the SD card failed. After that nothing more is written until load() has worked again.
  bool load();
  bool loaded() const { return loaded_; }
  const JournalState& state() const { return state_; }

  // Every answer given to a card of the bundle in use, sent or not, in order.
  bool answers(const std::function<void(int64_t card_id, int rating)>& each);
  bool unsent(size_t most, std::vector<Review>& reviews);  // the oldest ones

  // Adding the same review again does nothing more, so a failed add() can be repeated.
  bool add(const Review& review);
  bool clockLost(int64_t estimate_ms);  // the power was off. Answers from here on have estimated times
  bool setTime(int64_t now_ms);
  bool startDownload(const std::string& bundle_id, int64_t floor_ms);
  bool dropDownload();
  bool useBundle(const std::string& bundle_id, char slot, int64_t now_ms);

  bool markSent(const std::vector<std::string>& review_ids);
  bool correctTimes(int64_t add_ms);  // for the answers counted by state().estimated
  bool compact();                     // drops what's no longer needed

 private:
  struct Line {
    char type;
    std::vector<std::string> fields;
  };
  struct Contents {
    JournalState state;
    int lines = 0;
    int answers = 0;
    int generation = 0;  // 0: the file was never finished
    int bundle_line = 0, clock_line = 0, download_line = 0;
    bool clean_end = true;
    uint32_t crc = 0;
  };
  using Edit = std::function<void(Line& line)>;

  static Line split(const std::string& text, size_t end);
  bool readLines(char file, const std::function<bool(Line& line, int number)>& each, Contents* contents);
  bool read(char file, Contents& contents);
  static void apply(const Line& line, Contents& contents);
  bool append(const std::string& line);
  bool rewrite(const Edit& edit);

  Storage& storage_;
  bool loaded_ = false;
  char file_ = 0;
  Contents contents_;
  JournalState& state_ = contents_.state;
};

}  // namespace core

#include "journal.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>

#include "hash.h"

namespace core {
namespace {

// Lines are "<type> <fields> <CRC-32 of what's before the last space>".
constexpr char kUnsent = 'R';    // review_id bundle_id card_id rating answered_at_ms time_exact time_taken_ms
constexpr char kSent = 'S';      // review_id bundle_id card_id rating
constexpr char kBundle = 'B';    // bundle_id slot now_ms
constexpr char kDownload = 'D';  // bundle_id floor_ms, or "- 0" for none
constexpr char kClock = 'C';     // estimated now_ms: the clock had lost the time
constexpr char kTime = 'T';      // now_ms
constexpr char kWhole = 'J';     // generation: the lines above are all the older file had

constexpr size_t kMaxLine = 256;  // the longest is under 200

std::string path(char file) { return std::string("reviews_") + file + ".log"; }

int64_t number(const std::string& text) { return strtoll(text.c_str(), nullptr, 10); }

std::string sealed(const std::string& text) {
  char crc[16];
  snprintf(crc, sizeof crc, " %08lx\n", static_cast<unsigned long>(crc32(text.data(), text.size())));
  return text + crc;
}

size_t fieldCount(char type) {
  switch (type) {
    case kUnsent: return 7;
    case kSent: return 4;
    case kBundle: return 3;
    case kDownload: return 2;
    default: return 1;
  }
}

std::string join(char type, const std::vector<std::string>& fields) {
  std::string text(1, type);
  for (auto& field : fields) text += " " + field;
  return sealed(text);
}

std::string reviewLine(const Review& r) {
  return join(kUnsent, {r.id, r.bundle_id, std::to_string(r.card_id), std::to_string(r.rating), std::to_string(r.answered_at_ms),
                        r.time_exact ? "1" : "0", std::to_string(r.time_taken_ms)});
}

}  // namespace

bool isBundleId(const std::string& text) {
  if (text.empty() || text.size() > 64) return false;
  return std::all_of(text.begin(), text.end(), [](char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' || c == '-';
  });
}

// Reading

// Calls each() with every undamaged line, until it returns false. A damaged line is skipped.
bool Journal::readLines(char name, const std::function<bool(Line&, int)>& each, Contents* contents) {
  auto file = storage_.open(path(name).c_str(), Mode::kRead);
  if (!file) return false;
  std::string text;
  std::string last_review;
  bool too_long = false;
  uint32_t crc = 0;
  char last = '\n';
  int count = 0;

  // Handles the line in `text`. False if each() has had enough.
  auto endLine = [&] {
    std::string raw;
    raw.swap(text);
    size_t seal = raw.rfind(' ');
    bool good = !too_long && seal != std::string::npos && sealed(raw.substr(0, seal)) == raw + "\n";
    too_long = false;
    if (!good) return true;
    Line line = split(raw, seal);
    if (line.fields.size() < fieldCount(line.type)) return true;
    ++count;
    if (line.type == kUnsent || line.type == kSent) {
      // The same review twice in a row: the first time, the SD card said it had failed.
      if (line.fields[0] == last_review) return true;
      last_review = line.fields[0];
    }
    return each(line, count);
  };

  uint8_t part[256];
  int got;
  while ((got = file->read(part, sizeof part)) > 0) {
    crc = crc32(part, size_t(got), crc);
    last = char(part[got - 1]);
    for (int i = 0; i < got; ++i) {
      if (part[i] == '\n') {
        if (!endLine()) return true;
      } else if (text.size() < kMaxLine) {
        text += char(part[i]);
      } else {
        too_long = true;
      }
    }
  }
  if (got < 0) return false;
  // A power cut may have taken only the last line's newline. It has to count now, because it will once the next line
  // has been added after a newline of its own.
  endLine();
  if (contents) {
    contents->crc = crc;
    contents->clean_end = last == '\n';
  }
  return true;
}

// `end` is where the checksum's space is.
Journal::Line Journal::split(const std::string& text, size_t end) {
  Line line{end ? text[0] : '\0', {}};
  for (size_t start = 2; start <= end;) {
    size_t next = std::min(text.find(' ', start), end);
    line.fields.push_back(text.substr(start, next - start));
    start = next + 1;
  }
  return line;
}

void Journal::apply(const Line& line, Contents& contents) {
  JournalState& state = contents.state;
  const auto& fields = line.fields;
  switch (line.type) {
    case kUnsent:
      ++state.unsent;
      if (fields[5] == "0") ++state.estimated;
      state.last_time_ms = number(fields[4]);
      [[fallthrough]];
    case kSent:
      ++contents.answers;
      state.download_id.clear();
      break;
    case kBundle:
      state.bundle_id = fields[0];
      state.slot = fields[1][0];
      state.synced_at_ms = state.last_time_ms = number(fields[2]);
      state.download_id.clear();
      contents.bundle_line = contents.lines;
      break;
    case kDownload:
      state.download_id = fields[0] == "-" ? "" : fields[0];
      state.download_floor_ms = number(fields[1]);
      contents.download_line = contents.lines;
      break;
    case kClock:
      state.last_time_ms = number(fields[0]);
      state.estimated = 0;
      contents.clock_line = contents.lines;
      break;
    case kTime:
      state.last_time_ms = number(fields[0]);
      break;
    case kWhole:
      contents.generation = int(number(fields[0]));
      break;
  }
}

bool Journal::read(char file, Contents& contents) {
  contents = Contents();
  return readLines(
      file,
      [&](Line& line, int number) {
        contents.lines = number;
        apply(line, contents);
        return true;
      },
      &contents);
}

bool Journal::load() {
  loaded_ = false;
  file_ = 0;
  contents_ = Contents();
  bool both = true;
  for (char file : {'a', 'b'}) {
    Found found = storage_.find(path(file).c_str());
    if (found == Found::kUnknown) return false;
    if (found == Found::kNo) {
      both = false;
      continue;
    }
    Contents contents;
    if (!read(file, contents)) return false;
    // The newest finished one. If neither is, which takes damage and not only a power cut, the one with more answers.
    bool better = contents.generation != contents_.generation ? contents.generation > contents_.generation
                                                               : contents.answers > contents_.answers;
    if (!file_ || better) {
      file_ = file;
      contents_ = contents;
    }
  }
  if (!file_ || !contents_.generation) return rewrite(nullptr);
  // Without this, damage to the newer one could one day bring the older one back.
  if (both && !storage_.remove(path(file_ == 'a' ? 'b' : 'a').c_str())) return false;
  loaded_ = true;
  return true;
}

bool Journal::answers(const std::function<void(int64_t, int)>& each) {
  if (!loaded_) return false;
  return readLines(
      file_,
      [&](Line& line, int) {
        bool answer = line.type == kUnsent || line.type == kSent;
        if (answer && line.fields[1] == state_.bundle_id) each(number(line.fields[2]), int(number(line.fields[3])));
        return true;
      },
      nullptr);
}

bool Journal::unsent(size_t most, std::vector<Review>& reviews) {
  reviews.clear();
  if (!loaded_) return false;
  return readLines(
      file_,
      [&](Line& line, int) {
        if (line.type != kUnsent) return true;
        auto& f = line.fields;
        reviews.push_back({f[0], f[1], number(f[2]), int(number(f[3])), number(f[4]), f[5] == "1", number(f[6])});
        return reviews.size() < most;
      },
      nullptr);
}

// Adding a line

bool Journal::append(const std::string& line) {
  if (!loaded_) return false;
  auto file = storage_.open(path(file_).c_str(), Mode::kAppend);
  // The rest of a line that was cut short would spoil this one.
  std::string text = contents_.clean_end ? line : "\n" + line;
  if (!file || !file->write(reinterpret_cast<const uint8_t*>(text.data()), text.size()) || !file->flush()) {
    // Some or all of it may be on the card, so only reading it again can tell what the journal says now.
    loaded_ = false;
    return false;
  }
  contents_.clean_end = true;
  ++contents_.lines;
  apply(split(line, line.rfind(' ')), contents_);
  return true;
}

bool Journal::add(const Review& review) { return append(reviewLine(review)); }
bool Journal::clockLost(int64_t estimate_ms) { return append(join(kClock, {std::to_string(estimate_ms)})); }
bool Journal::setTime(int64_t now_ms) { return append(join(kTime, {std::to_string(now_ms)})); }
bool Journal::dropDownload() { return append(join(kDownload, {"-", "0"})); }

bool Journal::startDownload(const std::string& bundle_id, int64_t floor_ms) {
  return append(join(kDownload, {bundle_id, std::to_string(floor_ms)}));
}

bool Journal::useBundle(const std::string& bundle_id, char slot, int64_t now_ms) {
  return append(join(kBundle, {bundle_id, std::string(1, slot), std::to_string(now_ms)}));
}

// Rewriting

bool Journal::compact() { return loaded_ && rewrite(nullptr); }

bool Journal::markSent(const std::vector<std::string>& review_ids) {
  return loaded_ && rewrite([&](Line& line) {
           if (line.type != kUnsent || std::find(review_ids.begin(), review_ids.end(), line.fields[0]) == review_ids.end()) return;
           // Kept without what the server needed, because the session's progress is worked out from it.
           line.type = kSent;
           line.fields.resize(fieldCount(kSent));
         });
}

bool Journal::correctTimes(int64_t add_ms) {
  bool since_clock_lost = contents_.clock_line == 0;
  return loaded_ && rewrite([&](Line& line) {
           if (line.type == kClock) since_clock_lost = true;  // only the last such line is kept
           if (line.type != kUnsent || !since_clock_lost || line.fields[5] != "0") return;
           line.fields[4] = std::to_string(number(line.fields[4]) + add_ms);
           line.fields[5] = "1";
         });
}

// Writes the lines that still matter to the other file, then switches to it. The new file only counts once its last
// line is there, and from then on it wins, so a power cut at any point leaves exactly one of the two in charge.
bool Journal::rewrite(const Edit& edit) {
  loaded_ = false;
  const char old_file = file_;
  const char new_file = old_file == 'a' ? 'b' : 'a';
  const std::string new_path = path(new_file);
  uint32_t crc = 0;
  auto write = [&](File& file, const std::string& text) {
    crc = crc32(text.data(), text.size(), crc);
    return file.write(reinterpret_cast<const uint8_t*>(text.data()), text.size());
  };
  {
    auto file = storage_.open(new_path.c_str(), Mode::kCreate);
    bool good = file != nullptr;
    std::string buffer;
    if (good && old_file) {
      bool read_all = readLines(
          old_file,
          [&](Line& line, int number) {
            const auto& f = line.fields;
            switch (line.type) {
              case kWhole:
              case kTime: return true;  // written again below
              case kBundle:
                if (number != contents_.bundle_line) return true;
                break;
              case kClock:
                if (number != contents_.clock_line) return true;
                break;
              case kDownload:
                if (number != contents_.download_line || state_.download_id.empty()) return true;
                break;
              case kSent:
                if (f[1] != state_.bundle_id) return true;
                break;
            }
            if (edit) edit(line);
            buffer += join(line.type, line.fields);
            if (buffer.size() >= 1024) {
              good = write(*file, buffer);
              buffer.clear();
            }
            return good;
          },
          nullptr);
      good = good && read_all;
    }
    buffer += join(kTime, {std::to_string(state_.last_time_ms)});
    if (!good || !write(*file, buffer) || !file->flush()) {
      file.reset();
      storage_.remove(new_path.c_str());  // gives a full card its room back. load() ignores it if this fails
      return false;
    }
  }
  // Read it back before the older one goes: a worn SD card can take a write and lose it.
  Contents contents;
  if (!read(new_file, contents) || contents.crc != crc) return false;
  file_ = new_file;
  const int generation = contents_.generation + 1;
  contents_ = contents;
  loaded_ = true;
  // If this fails, load() has to find out which file is in charge.
  if (!append(join(kWhole, {std::to_string(generation)}))) return false;
  if (old_file && !storage_.remove(path(old_file).c_str())) {
    loaded_ = false;
    return false;
  }
  return true;
}

}  // namespace core

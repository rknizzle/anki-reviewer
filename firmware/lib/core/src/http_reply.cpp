#include "http_reply.h"

#include <algorithm>

namespace core {
namespace {

constexpr size_t kLongestLine = 1024;  // what's past this in a header is ignored

bool isDigit(char c) { return c >= '0' && c <= '9'; }

// The number at `at`, or -1.
int64_t number(const std::string& text, size_t at) {
  if (at >= text.size() || !isDigit(text[at])) return -1;
  int64_t value = 0;
  for (; at < text.size() && isDigit(text[at]); ++at) {
    value = value * 10 + (text[at] - '0');
    if (value > UINT32_MAX) return -1;
  }
  return value;
}

}  // namespace

bool HttpReply::bad() {
  part_ = Part::kBad;
  return false;
}

bool HttpReply::take(const uint8_t* data, size_t size) {
  while (size > 0) {
    if (part_ == Part::kDone) return true;  // nothing more belongs to it
    if (part_ == Part::kBad) return false;
    if (part_ == Part::kBody || part_ == Part::kChunk) {
      size_t part = length_ < 0 ? size : size_t(std::min<int64_t>(length_, int64_t(size)));
      if (!receiver_.write(data, part)) return bad();
      data += part, size -= part;
      if (length_ < 0) continue;
      length_ -= int64_t(part);
      if (length_ == 0) part_ = part_ == Part::kChunk ? Part::kChunkEnd : Part::kDone;
      continue;
    }
    char c = char(*data++);
    --size;
    if (c != '\n') {
      if (line_.size() < kLongestLine) line_ += c;
      continue;
    }
    if (!line_.empty() && line_.back() == '\r') line_.pop_back();
    if (!line()) return bad();
    line_.clear();
  }
  return true;
}

void HttpReply::closed() {
  if (part_ == Part::kBody && length_ < 0) part_ = Part::kDone;
}

bool HttpReply::line() {
  switch (part_) {
    case Part::kStatus: {
      size_t space = line_.find(' ');
      if (line_.compare(0, 7, "HTTP/1.") || space == std::string::npos) return false;
      status_ = int(number(line_, space + 1));
      part_ = Part::kHeaders;
      return status_ >= 100 && status_ <= 599;
    }
    case Part::kHeaders:
      return line_.empty() ? headersEnd() : header();
    case Part::kChunkSize: {
      size_t digits = 0;
      int64_t size = 0;
      for (; digits < line_.size() && isxdigit(static_cast<unsigned char>(line_[digits])); ++digits) {
        char c = line_[digits];
        size = size * 16 + (isDigit(c) ? c - '0' : (c | 0x20) - 'a' + 10);
        if (size > UINT32_MAX) return false;
      }
      length_ = size;
      part_ = size ? Part::kChunk : Part::kTrailers;
      return digits > 0;
    }
    case Part::kChunkEnd:
      part_ = Part::kChunkSize;
      return line_.empty();
    case Part::kTrailers:
      if (line_.empty()) part_ = Part::kDone;
      return true;
    default:
      return false;
  }
}

bool HttpReply::header() {
  size_t colon = line_.find(':');
  if (colon == std::string::npos) return false;
  std::string text = line_;
  for (char& c : text) c = c >= 'A' && c <= 'Z' ? char(c + 32) : c;
  size_t value = text.find_first_not_of(" \t", colon + 1);
  if (value == std::string::npos) return true;
  std::string name = text.substr(0, colon);
  if (name == "content-length") {
    length_ = number(text, value);
    return length_ >= 0;
  }
  if (name == "transfer-encoding") chunked_ = text.find("chunked", value) != std::string::npos;
  if (name == "content-range" && text.compare(value, 6, "bytes ") == 0) range_start_ = number(text, value + 6);
  return true;
}

bool HttpReply::headersEnd() {
  if (status_ < 200) {  // "carry on" and the like. The real reply follows
    part_ = Part::kStatus;
    return true;
  }
  if (!receiver_.begin(status_, range_start_)) return false;
  if (status_ == 204 || status_ == 304) part_ = Part::kDone;
  else if (chunked_) part_ = Part::kChunkSize;
  else part_ = length_ == 0 ? Part::kDone : Part::kBody;
  return true;
}

}  // namespace core

// Takes an HTTP/1.1 reply apart as it arrives, in pieces of any size, and gives it to an HttpReceiver.
#pragma once

#include <string>

#include "platform.h"

namespace core {

class HttpReply {
 public:
  explicit HttpReply(HttpReceiver& receiver) : receiver_(receiver) {}

  // The next bytes from the server. False: stop, because the receiver doesn't want it or it isn't HTTP.
  bool take(const uint8_t* data, size_t size);
  // The server closed the connection. For a reply that doesn't say how long it is, that's its end.
  void closed();
  bool complete() const { return part_ == Part::kDone; }

 private:
  enum class Part { kStatus, kHeaders, kBody, kChunkSize, kChunk, kChunkEnd, kTrailers, kDone, kBad };

  bool line();
  bool header();
  bool headersEnd();
  bool bad();

  HttpReceiver& receiver_;
  Part part_ = Part::kStatus;
  std::string line_;
  int status_ = 0;
  int64_t length_ = -1;  // left of the body or of this chunk. -1: until the connection closes
  int64_t range_start_ = -1;
  bool chunked_ = false;
};

}  // namespace core

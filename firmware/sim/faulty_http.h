// The T4's own HTTP, on the Mac's network, with the faults that a script asks for.
#pragma once

#include "socket_http.h"

class FaultyHttp : public core::SocketHttp {
 public:
  using SocketHttp::SocketHttp;

  bool offline = false;
  bool lose_reply = false;         // the next upload arrives, but its reply doesn't
  int64_t break_download_at = -1;  // the next pack stops after this many bytes
  int corrupt_downloads = 0;       // this many packs have a wrong byte

  bool connect(const core::Config& config, core::HttpReceiver& receiver) override;
  void disconnect() override {}
  bool send(const core::HttpRequest& request, core::HttpReceiver& receiver) override;
};

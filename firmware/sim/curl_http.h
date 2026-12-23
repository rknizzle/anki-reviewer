// HTTP with libcurl, and the things that go wrong with a network.
#pragma once

#include <string>

#include "config.h"
#include "platform.h"

class CurlHttp : public core::Http {
 public:
  CurlHttp();
  ~CurlHttp() override;

  bool offline = false;
  bool lose_reply = false;         // the next upload reaches the server, but its reply never arrives
  int64_t break_download_at = -1;  // the next pack stops after this many bytes
  int corrupt_downloads = 0;       // this many packs arrive with a wrong byte

  bool connect(const core::Config& config, core::HttpReceiver& receiver) override;
  void disconnect() override {}
  bool send(const core::HttpRequest& request, core::HttpReceiver& receiver) override;

 private:
  void* multi_;
  std::string url_, key_;
};

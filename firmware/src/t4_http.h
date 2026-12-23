// The Wi-Fi. What goes over it is up to core::SocketHttp.
#pragma once

#include "socket_http.h"

class T4Http : public core::SocketHttp {
 public:
  using SocketHttp::SocketHttp;
  bool connect(const core::Config& config, core::HttpReceiver& receiver) override;
  void disconnect() override;
  bool send(const core::HttpRequest& request, core::HttpReceiver& receiver) override;

 protected:
  bool lookUp(const std::string& host, uint32_t& address, core::HttpReceiver& receiver) override;
};

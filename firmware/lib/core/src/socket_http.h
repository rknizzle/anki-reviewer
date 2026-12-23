// HTTP over plain sockets, which the ESP32 and the Mac both have. So the simulator and the tests run the very code that
// the T4 does, all but joining the Wi-Fi.
#pragma once

#include <string>

#include "config.h"
#include "platform.h"

namespace core {

class SocketHttp : public Http {
 public:
  explicit SocketHttp(Clock& clock) : clock_(clock) {}
  bool send(const HttpRequest& request, HttpReceiver& receiver) override;

 protected:
  void useServer(const Config& config);
  // The host's IPv4 address, as it goes over the network. This one can't be cancelled while it looks.
  virtual bool lookUp(const std::string& host, uint32_t& address, HttpReceiver& receiver);

 private:
  bool wait(int socket, bool to_write, uint32_t most_ms, HttpReceiver& receiver);
  int connectTo(uint32_t address, uint32_t most_ms, HttpReceiver& receiver);

  Clock& clock_;
  std::string host_, key_;
  uint16_t port_ = 80;
};

}  // namespace core

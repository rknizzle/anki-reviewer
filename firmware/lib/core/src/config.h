// The settings in config.txt, which the user writes on the SD card.
#pragma once

#include <string>

#include "platform.h"

namespace core {

struct Config {
  std::string wifi_ssid;
  std::string wifi_password;  // empty for an open network
  std::string server_url;     // http://<host>[:<port>], without a slash at the end
  std::string access_key;
};

// An empty string if it worked, otherwise a sentence for the user that names the line that's wrong.
std::string readConfig(Storage& storage, Config& config);

}  // namespace core

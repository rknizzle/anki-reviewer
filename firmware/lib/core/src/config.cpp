#include "config.h"

#include <cstring>

namespace core {
namespace {

constexpr size_t kMaxFile = 4096;

std::string trim(const std::string& text) {
  const char* space = " \t\r";
  size_t start = text.find_first_not_of(space);
  if (start == std::string::npos) return "";
  return text.substr(start, text.find_last_not_of(space) - start + 1);
}

bool isPlain(const std::string& text) {
  for (char c : text) {
    if (c <= ' ' || c > '~') return false;
  }
  return true;
}

// What's wrong with a value, or null.
const char* check(const std::string& name, std::string& value) {
  if (value.empty()) return name == "wifi_password" ? nullptr : "is empty";
  if (name == "wifi_ssid" && value.size() > 32) return "is too long for a Wi-Fi name";
  if (name == "wifi_password" && (value.size() < 8 || value.size() > 64)) return "must be 8 to 64 characters";
  if (name == "access_key" && (value.size() > 200 || !isPlain(value))) return "isn't an access key";
  if (name == "server_url") {
    if (value.rfind("http://", 0) != 0) return "must start with http://";
    while (value.back() == '/') value.pop_back();
    if (value.size() <= strlen("http:/") + 1 || value.size() > 200 || !isPlain(value) ||
        value.find_first_of("/?#@", strlen("http://")) != std::string::npos) {
      return "isn't a server's address";
    }
  }
  return nullptr;
}

}  // namespace

std::string readConfig(Storage& storage, Config& config) {
  config = Config();
  if (storage.find("config.txt") == Found::kNo) {
    return "There's no config.txt on the SD card. Copy config.example.txt to it and fill it in.";
  }
  std::string text;
  auto file = storage.open("config.txt", Mode::kRead);
  uint8_t part[128];
  int got = -1;
  while (file && (got = file->read(part, sizeof part)) > 0 && text.size() <= kMaxFile) {
    text.append(reinterpret_cast<char*>(part), size_t(got));
  }
  if (got < 0) return "config.txt can't be read from the SD card.";
  if (text.size() > kMaxFile || text.find('\0') != std::string::npos) return "config.txt isn't a plain text file.";
  if (text.rfind("\xef\xbb\xbf", 0) == 0) text.erase(0, 3);

  struct {
    const char* name;
    std::string* value;
    bool seen;
  } settings[] = {{"wifi_ssid", &config.wifi_ssid, false},
                  {"wifi_password", &config.wifi_password, false},
                  {"server_url", &config.server_url, false},
                  {"access_key", &config.access_key, false}};

  int number = 0;
  for (size_t start = 0; start < text.size();) {
    size_t end = text.find('\n', start);
    if (end == std::string::npos) end = text.size();
    std::string line = trim(text.substr(start, end - start));
    start = end + 1;
    ++number;
    if (line.empty() || line[0] == '#') continue;
    std::string where = "Line " + std::to_string(number) + " of config.txt";
    size_t equals = line.find('=');
    if (equals == std::string::npos) return where + " has no = in it.";
    std::string name = trim(line.substr(0, equals));
    bool known = false;
    for (auto& setting : settings) {
      if (name != setting.name) continue;
      known = true;
      if (setting.seen) return where + " sets " + name + " a second time.";
      setting.seen = true;
      *setting.value = trim(line.substr(equals + 1));
      if (const char* problem = check(name, *setting.value)) return where + ": " + name + " " + problem + ".";
    }
    if (!known) return where + ": there's no setting called " + name.substr(0, 30) + ".";
  }
  for (auto& setting : settings) {
    if (!setting.seen) return std::string("config.txt has no ") + setting.name + " line.";
  }
  return "";
}

}  // namespace core

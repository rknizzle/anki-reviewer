#include "t4_http.h"

#include <Arduino.h>
#include <WiFi.h>
#include <esp_netif.h>
#include <lwip/dns.h>
#include <lwip/inet.h>

#include <atomic>

namespace {

constexpr uint32_t kJoinMs = 20000, kLookUpMs = 15000, kPollMs = 50;

// An answer can still arrive after we've stopped waiting for it, so nothing here ever goes away, and each question has
// a number.
struct Question {
  const char* host;
  uint32_t number;
  err_t error;
};
std::atomic<uint32_t> asked{0}, answered{0}, found{0};

void onAnswer(const char*, const ip_addr_t* address, void* number) {
  if (uint32_t(uintptr_t(number)) != asked) return;
  found = address ? ip_2_ip4(address)->addr : 0;
  answered = asked.load();
}

esp_err_t ask(void* context) {
  auto& question = *static_cast<Question*>(context);
  ip_addr_t address;
  question.error = dns_gethostbyname(question.host, &address, onAnswer, reinterpret_cast<void*>(uintptr_t(question.number)));
  if (question.error == ERR_OK) onAnswer(nullptr, &address, reinterpret_cast<void*>(uintptr_t(question.number)));
  return ESP_OK;
}

}  // namespace

bool T4Http::connect(const core::Config& config, core::HttpReceiver& receiver) {
  useServer(config);
  Serial.printf("Wi-Fi: joining, with %u bytes free\n", unsigned(ESP.getFreeHeap()));
  WiFi.persistent(false);  // the password stays on the SD card
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setMinSecurity(WIFI_AUTH_WPA_PSK);
  WiFi.begin(config.wifi_ssid.c_str(), config.wifi_password.empty() ? nullptr : config.wifi_password.c_str());
  for (const uint32_t started = millis(); millis() - started < kJoinMs; delay(kPollMs)) {
    if (WiFi.status() == WL_CONNECTED) {
      Serial.printf("Wi-Fi: joined after %u ms, signal %d dBm\n", unsigned(millis() - started), int(WiFi.RSSI()));
      return true;
    }
    if (!receiver.keepGoing()) return false;
  }
  // 1: no network with that name. 4 or 6: often the password.
  Serial.printf("Wi-Fi: can't join, status %d\n", int(WiFi.status()));
  return false;
}

void T4Http::disconnect() {
  // The least there ever was, so after a sync it says how close that came to running out.
  Serial.printf("Wi-Fi: off. Least memory free so far: %u bytes, and %u of the stack\n", unsigned(ESP.getMinFreeHeap()),
                unsigned(uxTaskGetStackHighWaterMark(nullptr)));
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);
}

bool T4Http::send(const core::HttpRequest& request, core::HttpReceiver& receiver) {
  const uint32_t started = millis();
  bool good = SocketHttp::send(request, receiver);
  Serial.printf("%s %s: %s after %u ms\n", request.body ? "POST" : "GET", request.path, good ? "answered" : "no whole answer", unsigned(millis() - started));
  return good;
}

// getaddrinfo() would do, but it can block for 14 seconds, and then page up couldn't cancel. Names that end in .local
// work too.
bool T4Http::lookUp(const std::string& host, uint32_t& address, core::HttpReceiver& receiver) {
  Question question{host.c_str(), ++asked, ERR_OK};
  if (esp_netif_tcpip_exec(ask, &question) != ESP_OK) return false;
  if (question.error != ERR_OK && question.error != ERR_INPROGRESS) return false;
  for (const uint32_t started = millis(); answered != question.number; delay(kPollMs)) {
    if (!receiver.keepGoing() || millis() - started > kLookUpMs) return false;
  }
  address = found;
  return address != 0;
}

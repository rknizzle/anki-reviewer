#include "curl_http.h"

#include <cstring>
#include <curl/curl.h>
#include <vector>

namespace {

struct Transfer {
  CURL* curl;
  core::HttpReceiver& receiver;
  bool begun = false;
  bool accepted = true;
  int64_t range_start = -1;
  int64_t stop_after = -1;
  bool corrupt = false;
  bool discard = false;

  bool begin() {
    if (begun) return accepted;
    begun = true;
    long status = 0;
    curl_easy_getinfo(curl, CURLINFO_RESPONSE_CODE, &status);
    return accepted = receiver.begin(int(status), range_start);
  }
};

size_t onHeader(char* data, size_t, size_t size, void* context) {
  std::string line(data, size);
  long long start;
  if (strncasecmp(line.c_str(), "content-range:", 14) == 0 && sscanf(line.c_str() + 14, " bytes %lld-", &start) == 1) {
    static_cast<Transfer*>(context)->range_start = start;
  }
  return size;
}

size_t onBody(char* data, size_t, size_t size, void* context) {
  auto& transfer = *static_cast<Transfer*>(context);
  if (transfer.discard) return size;
  if (!transfer.begin()) return 0;
  std::vector<uint8_t> bytes(data, data + size);
  if (transfer.corrupt) {
    bytes[size / 2] ^= 1;
    transfer.corrupt = false;
  }
  size_t wanted = size;
  if (transfer.stop_after >= 0) {
    wanted = size_t(std::min<int64_t>(transfer.stop_after, int64_t(size)));
    transfer.stop_after -= int64_t(wanted);
  }
  if (wanted && !transfer.receiver.write(bytes.data(), wanted)) return 0;
  return wanted;
}

}  // namespace

CurlHttp::CurlHttp() {
  curl_global_init(CURL_GLOBAL_DEFAULT);
  multi_ = curl_multi_init();
}

CurlHttp::~CurlHttp() {
  curl_multi_cleanup(multi_);
  curl_global_cleanup();
}

bool CurlHttp::connect(const core::Config& config, core::HttpReceiver& receiver) {
  url_ = config.server_url;
  key_ = config.access_key;
  return !offline && receiver.keepGoing();
}

bool CurlHttp::send(const core::HttpRequest& request, core::HttpReceiver& receiver) {
  if (offline) return false;
  CURL* curl = curl_easy_init();
  Transfer transfer{curl, receiver};
  const bool is_pack = strlen(request.path) > 5 && strcmp(request.path + strlen(request.path) - 5, "/pack") == 0;
  if (is_pack) {
    transfer.stop_after = break_download_at;
    break_download_at = -1;
    transfer.corrupt = corrupt_downloads > 0 && corrupt_downloads--;
  }
  if (lose_reply && strcmp(request.path, "/api/v1/reviews") == 0) {
    transfer.discard = true;
    lose_reply = false;
  }

  std::string url = url_ + request.path;
  curl_slist* headers = curl_slist_append(nullptr, ("Authorization: Bearer " + key_).c_str());
  if (request.body) {
    headers = curl_slist_append(headers, "Content-Type: application/json");
    curl_easy_setopt(curl, CURLOPT_POSTFIELDS, request.body);
  }
  std::string range = std::to_string(request.range_from) + "-";
  if (request.range_from >= 0) curl_easy_setopt(curl, CURLOPT_RANGE, range.c_str());
  curl_easy_setopt(curl, CURLOPT_URL, url.c_str());
  curl_easy_setopt(curl, CURLOPT_PROTOCOLS_STR, "http");
  curl_easy_setopt(curl, CURLOPT_PROXY, "");  // the handheld has none, whatever this computer uses
  curl_easy_setopt(curl, CURLOPT_HTTPHEADER, headers);
  curl_easy_setopt(curl, CURLOPT_HEADERFUNCTION, onHeader);
  curl_easy_setopt(curl, CURLOPT_HEADERDATA, &transfer);
  curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, onBody);
  curl_easy_setopt(curl, CURLOPT_WRITEDATA, &transfer);
  curl_easy_setopt(curl, CURLOPT_CONNECTTIMEOUT, 10L);
  curl_easy_setopt(curl, CURLOPT_LOW_SPEED_LIMIT, 1L);
  curl_easy_setopt(curl, CURLOPT_LOW_SPEED_TIME, long(request.silence_ms / 1000));

  curl_multi_add_handle(multi_, curl);
  bool done = false, good = false;
  while (!done && receiver.keepGoing()) {
    int running = 0, left = 0;
    curl_multi_perform(multi_, &running);
    while (CURLMsg* message = curl_multi_info_read(multi_, &left)) {
      if (message->msg != CURLMSG_DONE) continue;
      done = true;
      good = message->data.result == CURLE_OK && !transfer.discard && transfer.begin();  // begin() for an empty body
    }
    if (!done) curl_multi_poll(multi_, nullptr, 0, 50, nullptr);
  }
  curl_multi_remove_handle(multi_, curl);
  curl_easy_cleanup(curl);
  curl_slist_free_all(headers);
  return good;
}

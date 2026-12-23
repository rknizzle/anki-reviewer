#include "faulty_http.h"

#include <algorithm>
#include <string>
#include <vector>

namespace {

struct Faults : core::HttpReceiver {
  explicit Faults(core::HttpReceiver& receiver) : to(receiver) {}

  core::HttpReceiver& to;
  bool discard = false, corrupt = false;
  int64_t stop_after = -1;

  bool begin(int status, int64_t range_start) override { return discard || to.begin(status, range_start); }
  bool write(const uint8_t* data, size_t size) override {
    if (discard) return true;
    std::vector<uint8_t> bytes(data, data + size);
    if (corrupt) bytes[size / 2] ^= 1;
    corrupt = false;
    size_t wanted = stop_after < 0 ? size : size_t(std::min<int64_t>(stop_after, int64_t(size)));
    if (stop_after >= 0) stop_after -= int64_t(wanted);
    if (wanted && !to.write(bytes.data(), wanted)) return false;
    return wanted == size;
  }
  bool keepGoing() override { return to.keepGoing(); }
};

bool isEnd(const std::string& path, const std::string& end) {
  return path.size() >= end.size() && path.compare(path.size() - end.size(), end.size(), end) == 0;
}

}  // namespace

bool FaultyHttp::connect(const core::Config& config, core::HttpReceiver& receiver) {
  useServer(config);
  return !offline && receiver.keepGoing();
}

bool FaultyHttp::send(const core::HttpRequest& request, core::HttpReceiver& receiver) {
  if (offline) return false;
  Faults faults(receiver);
  if (isEnd(request.path, "/pack")) {
    faults.stop_after = break_download_at;
    break_download_at = -1;
    faults.corrupt = corrupt_downloads > 0 && corrupt_downloads--;
  }
  if (isEnd(request.path, "/reviews")) {
    faults.discard = lose_reply;
    lose_reply = false;
  }
  return SocketHttp::send(request, faults) && !faults.discard;
}

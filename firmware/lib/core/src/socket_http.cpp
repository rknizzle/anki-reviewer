#include "socket_http.h"

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <netinet/in.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <unistd.h>

#include <algorithm>
#include <cstdlib>
#include <cstring>
#include <vector>

#include "http_reply.h"

namespace core {
namespace {

constexpr uint32_t kConnectMs = 10000;
constexpr uint32_t kSliceMs = 100;  // how often the user can cancel
constexpr size_t kPiece = 2048;

struct Socket {
  int number;
  ~Socket() {
    if (number >= 0) close(number);
  }
};

bool wouldWait() { return errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR; }

}  // namespace

void SocketHttp::useServer(const Config& config) {
  // config.cpp has checked it: http://<host>[:<port>]
  std::string address = config.server_url.substr(strlen("http://"));
  size_t colon = address.find(':');
  host_ = address.substr(0, colon);
  port_ = colon == std::string::npos ? 80 : uint16_t(atoi(address.c_str() + colon + 1));
  key_ = config.access_key;
}

bool SocketHttp::lookUp(const std::string& host, uint32_t& address, HttpReceiver&) {
  addrinfo wanted{}, *found = nullptr;
  wanted.ai_family = AF_INET;
  wanted.ai_socktype = SOCK_STREAM;
  if (getaddrinfo(host.c_str(), nullptr, &wanted, &found) || !found) return false;
  address = reinterpret_cast<sockaddr_in*>(found->ai_addr)->sin_addr.s_addr;
  freeaddrinfo(found);
  return true;
}

// Until the socket can be read or written. False: it took too long, or the user cancelled.
bool SocketHttp::wait(int socket, bool to_write, uint32_t most_ms, HttpReceiver& receiver) {
  const uint32_t started = clock_.ticks();
  while (receiver.keepGoing()) {
    fd_set set;
    FD_ZERO(&set);
    FD_SET(socket, &set);
    timeval slice{0, kSliceMs * 1000};
    int ready = select(socket + 1, to_write ? nullptr : &set, to_write ? &set : nullptr, nullptr, &slice);
    if (ready > 0) return true;
    if ((ready < 0 && errno != EINTR) || clock_.ticks() - started >= most_ms) return false;
  }
  return false;
}

int SocketHttp::connectTo(uint32_t address, uint32_t most_ms, HttpReceiver& receiver) {
  Socket made{socket(AF_INET, SOCK_STREAM, 0)};
  if (made.number < 0) return -1;
#ifdef SO_NOSIGPIPE
  int yes = 1;
  setsockopt(made.number, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof yes);
#endif
  fcntl(made.number, F_SETFL, fcntl(made.number, F_GETFL, 0) | O_NONBLOCK);
  sockaddr_in server{};
  server.sin_family = AF_INET;
  server.sin_port = htons(port_);
  server.sin_addr.s_addr = address;
  if (::connect(made.number, reinterpret_cast<sockaddr*>(&server), sizeof server) != 0) {
    int error = 0;
    socklen_t size = sizeof error;
    if (errno != EINPROGRESS || !wait(made.number, true, most_ms, receiver)) return -1;
    if (getsockopt(made.number, SOL_SOCKET, SO_ERROR, &error, &size) != 0 || error != 0) return -1;
  }
  int number = made.number;
  made.number = -1;
  return number;
}

bool SocketHttp::send(const HttpRequest& request, HttpReceiver& receiver) {
  uint32_t address;
  if (!receiver.keepGoing() || !lookUp(host_, address, receiver)) return false;
  Socket socket{connectTo(address, std::min(kConnectMs, request.silence_ms), receiver)};
  if (socket.number < 0) return false;

  const size_t body_size = request.body ? strlen(request.body) : 0;
  std::string out = std::string(request.body ? "POST " : "GET ") + request.path + " HTTP/1.1\r\nHost: " + host_ + ":" + std::to_string(port_) +
                    "\r\nAuthorization: Bearer " + key_ + "\r\nConnection: close\r\n";
  if (request.range_from >= 0) out += "Range: bytes=" + std::to_string(request.range_from) + "-\r\n";
  if (request.body) out += "Content-Type: application/json\r\nContent-Length: " + std::to_string(body_size) + "\r\n";
  out += "\r\n";
  // The body isn't copied: 50 answers are 10 kB.
  const std::pair<const char*, size_t> parts[] = {{out.data(), out.size()}, {request.body, body_size}};
  for (auto [data, size] : parts) {
    while (size > 0) {
      ssize_t sent = ::send(socket.number, data, size, 0);
      if (sent > 0) data += sent, size -= size_t(sent);
      else if (!wouldWait() || !wait(socket.number, true, request.silence_ms, receiver)) return false;
    }
  }

  HttpReply reply(receiver);
  std::vector<uint8_t> piece(kPiece);
  while (!reply.complete()) {
    ssize_t got = recv(socket.number, piece.data(), piece.size(), 0);
    if (got > 0) {
      if (!reply.take(piece.data(), size_t(got))) return false;
    } else if (got == 0) {
      reply.closed();
      break;
    } else if (!wouldWait() || !wait(socket.number, false, request.silence_ms, receiver)) {
      return false;
    }
  }
  return reply.complete();
}

}  // namespace core

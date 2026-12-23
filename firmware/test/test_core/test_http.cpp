// The HTTP client: replies cut into pieces anywhere, and real sockets on this computer.
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <unistd.h>

#include <functional>
#include <thread>

#include "fakes.h"
#include "http_reply.h"
#include "socket_http.h"

using namespace core;

namespace {

struct Got : HttpReceiver {
  int status = 0, polls = 0, polls_left = -1;
  int64_t range_start = -2;
  std::string body;
  bool begin(int new_status, int64_t start) override {
    status = new_status, range_start = start;
    return true;
  }
  bool write(const uint8_t* data, size_t size) override {
    body.append(reinterpret_cast<const char*>(data), size);
    return true;
  }
  bool keepGoing() override { return ++polls, polls_left < 0 || polls_left-- > 0; }
};

// "" if it isn't a whole reply, otherwise "<status> <range start> <body>". Whether it's cut up can't matter.
std::string parse(const std::string& text) {
  std::string first;
  for (size_t piece : {text.size() + 1, size_t(1), size_t(3)}) {
    Got got;
    HttpReply reply(got);
    bool good = true;
    for (size_t at = 0; good && at < text.size(); at += piece) {
      good = reply.take(reinterpret_cast<const uint8_t*>(text.data()) + at, std::min(piece, text.size() - at));
    }
    reply.closed();
    std::string result = good && reply.complete() ? std::to_string(got.status) + " " + std::to_string(got.range_start) + " " + got.body : "";
    if (piece > text.size()) first = result;
    CHECK(result == first);
  }
  return first;
}

struct RealClock : FakeClock {
  uint32_t ticks() override {
    return uint32_t(std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now().time_since_epoch()).count());
  }
};

struct TestHttp : SocketHttp {
  using SocketHttp::SocketHttp;
  bool connect(const Config& config, HttpReceiver&) override { return useServer(config), true; }
  void disconnect() override {}
};

// A server for one request, on a port the system picks. `answer` gets the socket.
struct OneRequest {
  int listener = socket(AF_INET, SOCK_STREAM, 0);
  int port = 0;
  std::thread thread;
  explicit OneRequest(std::function<void(int)> answer) {
    sockaddr_in address{};
    address.sin_family = AF_INET;
    address.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    socklen_t size = sizeof address;
    REQUIRE(bind(listener, reinterpret_cast<sockaddr*>(&address), size) == 0);
    REQUIRE(listen(listener, 1) == 0);
    getsockname(listener, reinterpret_cast<sockaddr*>(&address), &size);
    port = ntohs(address.sin_port);
    thread = std::thread([this, answer] {
      int client = accept(listener, nullptr, nullptr);
      if (client < 0) return;
      answer(client);
      close(client);
    });
  }
  ~OneRequest() {
    thread.join();
    close(listener);
  }
};

Config configFor(int port) {
  Config config;
  config.server_url = "http://127.0.0.1:" + std::to_string(port);
  config.access_key = "a-key";
  return config;
}

std::string readUntil(int client, const std::string& end) {
  std::string text;
  char c;
  while (!FakeServer::isEnd(text, end) && read(client, &c, 1) == 1) text += c;
  return text;
}

}  // namespace

TEST_CASE("replies") {
  CHECK(parse("HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello") == "200 -1 hello");
  CHECK(parse("HTTP/1.1 200 OK\r\nCONTENT-LENGTH:5\r\n\r\nhello and more") == "200 -1 hello");
  CHECK(parse("HTTP/1.0 401 \nContent-Length: 0\n\n") == "401 -1 ");
  CHECK(parse("HTTP/1.1 206 Partial\r\nContent-Range: bytes 3000-3004/9000\r\nContent-Length: 2\r\n\r\nab") == "206 3000 ab");
  CHECK(parse("HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nContent-Length: 1\r\n\r\na") == "200 -1 a");
  CHECK(parse("HTTP/1.1 204 No Content\r\n\r\n") == "204 -1 ");
  CHECK(parse("HTTP/1.1 200 OK\r\nX: " + std::string(5000, 'x') + "\r\nContent-Length: 1\r\n\r\na") == "200 -1 a");
  CHECK(parse("HTTP/1.1 200 OK\r\n\r\nuntil it closes") == "200 -1 until it closes");
  CHECK(parse("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\nA;x=y\r\n, chunks!!\r\n0\r\nX: y\r\n\r\n") == "200 -1 hello, chunks!!");
}

TEST_CASE("replies that stop early or aren't HTTP are never complete") {
  for (std::string whole : {"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello", "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\nhello\r\n0\r\n\r\n"}) {
    // Without its length, what came before the headers ended can't pass for a reply either.
    for (size_t size = 0; size < whole.size(); ++size) {
      CAPTURE(size);
      CHECK(parse(whole.substr(0, size)) == "");
    }
  }
  CHECK(parse("SSH-2.0-OpenSSH\r\n\r\n") == "");
  CHECK(parse("HTTP/1.1 OK\r\n\r\n") == "");
  CHECK(parse("HTTP/1.1 200 OK\r\nContent-Length: lots\r\n\r\n") == "");
  CHECK(parse("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nxyz\r\n") == "");
  CHECK(parse("HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n2\r\nhello\r\n0\r\n\r\n") == "");
}

TEST_CASE("a request over a real socket") {
  std::string asked, body(200000, 'b');
  OneRequest server([&](int client) {
    asked = readUntil(client, "\r\n\r\n");
    std::string got(body.size(), 0);
    for (size_t at = 0; at < got.size();) {
      ssize_t part = read(client, &got[at], got.size() - at);
      if (part <= 0) return;
      at += size_t(part);
    }
    if (got != body) return;
    const char reply[] = "HTTP/1.1 206 OK\r\nContent-Range: bytes 7-8/9\r\nContent-Length: 2\r\n\r\nok";
    CHECK(write(client, reply, sizeof reply - 1) == sizeof reply - 1);
  });
  RealClock clock;
  TestHttp http(clock);
  Got got;
  http.connect(configFor(server.port), got);
  HttpRequest request{"/api/v1/x", body.c_str(), 7};
  CHECK(http.send(request, got));
  CHECK(got.status == 206);
  CHECK(got.range_start == 7);
  CHECK(got.body == "ok");
  CHECK(asked.rfind("POST /api/v1/x HTTP/1.1\r\nHost: 127.0.0.1:", 0) == 0);
  for (const char* line : {"\r\nAuthorization: Bearer a-key\r\n", "\r\nRange: bytes=7-\r\n", "\r\nContent-Length: 200000\r\n", "\r\nConnection: close\r\n"}) {
    CHECK(asked.find(line) != std::string::npos);
  }
}

TEST_CASE("a silent server is given up on, and waiting for it can be cancelled") {
  for (bool cancel : {false, true}) {
    OneRequest server([](int client) { readUntil(client, "never comes"); });  // until the other side closes
    RealClock clock;
    TestHttp http(clock);
    Got got;
    http.connect(configFor(server.port), got);
    if (cancel) got.polls_left = 4;
    HttpRequest request{"/"};
    request.silence_ms = cancel ? 60000 : 350;
    uint32_t started = clock.ticks();
    CHECK_FALSE(http.send(request, got));
    CHECK(got.polls >= 4);
    CHECK(clock.ticks() - started < 5000);
    CHECK(got.status == 0);
  }
}

TEST_CASE("a server that isn't there") {
  int port;
  {
    OneRequest server([](int) {});
    port = server.port;
    Got got;
    RealClock clock;
    TestHttp http(clock);
    http.connect(configFor(port), got);
    CHECK_FALSE(http.send({"/"}, got));  // it closes without a word
  }
  Got got;
  RealClock clock;
  TestHttp http(clock);
  http.connect(configFor(port), got);
  CHECK_FALSE(http.send({"/"}, got));
  CHECK(got.status == 0);
}

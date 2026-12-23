#include "bundle.h"

#include <ArduinoJson.h>

#include <cstdlib>
#include <cstring>

namespace core {
namespace {

constexpr size_t kMaxCards = 200;  // the most the protocol allows

// What ArduinoJson reads from. It takes one byte at a time, and never one past the end of an object.
class Reader {
 public:
  explicit Reader(std::unique_ptr<File> file) : file_(std::move(file)) {}

  int read() {
    if (next_ == size_) {
      int got = file_ ? file_->read(buffer_, sizeof buffer_) : -1;
      if (got < 0) failed_ = true;
      if (got <= 0) return -1;
      start_ += size_;
      size_ = size_t(got);
      next_ = 0;
    }
    return buffer_[next_++];
  }
  size_t readBytes(char* data, size_t size) {
    size_t count = 0;
    for (int c; count < size && (c = read()) >= 0;) data[count++] = char(c);
    return count;
  }
  bool seek(uint32_t position) {
    if (!file_ || !file_->seek(position)) failed_ = true;
    start_ = position;
    size_ = next_ = 0;
    return !failed_;
  }
  uint32_t position() const { return start_ + uint32_t(next_); }
  bool failed() const { return failed_; }
  Checked problem() const { return failed_ ? Checked::kStorageFailed : Checked::kBad; }

 private:
  std::unique_ptr<File> file_;
  uint8_t buffer_[256];
  size_t size_ = 0, next_ = 0;
  uint32_t start_ = 0;
  bool failed_ = false;
};

int skipSpace(Reader& reader) {
  int c;
  do c = reader.read();
  while (c == ' ' || c == '\t' || c == '\r' || c == '\n');
  return c;
}

// Moves to just after the [ of "cards": [
bool findCards(Reader& reader) {
  const char* key = "\"cards\"";
  size_t matched = 0;
  for (int c; (c = reader.read()) >= 0;) {
    matched = c == key[matched] ? matched + 1 : c == '"' ? 1 : 0;
    if (matched < strlen(key)) continue;
    matched = 0;
    if (skipSpace(reader) == ':') return skipSpace(reader) == '[';
  }
  return false;
}

bool parsePages(JsonVariantConst value, uint32_t pack_size, std::vector<Page>& pages) {
  pages.clear();
  JsonArrayConst list = value.as<JsonArrayConst>();
  for (JsonVariantConst place : list) {
    if (place.size() != 2 || !place[0].is<uint32_t>() || !place[1].is<uint32_t>()) return false;
    Page page{place[0].as<uint32_t>(), place[1].as<uint32_t>()};
    if (page.length == 0 || page.offset > pack_size || page.length > pack_size - page.offset) return false;
    pages.push_back(page);
  }
  return !pages.empty();
}

bool parseCard(JsonDocument& json, uint32_t pack_size, Card& card, CardPages& pages) {
  const char* id = json["card_id"].is<const char*>() ? json["card_id"].as<const char*>() : "";
  size_t digits = strspn(id, "0123456789");
  if (digits == 0 || digits > 19 || id[digits]) return false;
  card.id = strtoll(id, nullptr, 10);
  if (!json["steps_left"].is<uint16_t>() || !json["fail_steps"].is<uint16_t>()) return false;
  card.steps_left = json["steps_left"].as<uint16_t>();
  card.fail_steps = json["fail_steps"].as<uint16_t>();
  if (!card.steps_left || !card.fail_steps) return false;
  if (!parsePages(json["front"], pack_size, pages.front) || !parsePages(json["back"], pack_size, pages.back)) return false;
  if (!json["back_start"].is<uint16_t>()) return false;
  pages.back_start = json["back_start"].as<uint16_t>();
  return pages.back_start < pages.back.size();
}

}  // namespace

std::string manifestPath(char slot) { return std::string("manifest_") + slot + ".json"; }
std::string packPath(char slot) { return std::string("pack_") + slot + ".bin"; }

Checked readManifest(Storage& storage, char slot, Manifest& manifest, std::vector<Card>& cards) {
  manifest = Manifest();
  cards.clear();
  Reader reader(storage.open(manifestPath(slot).c_str(), Mode::kRead));
  JsonDocument json;
  {
    JsonDocument wanted;
    for (const char* name : {"version", "bundle_id", "created_at_ms", "pack_size", "pack_sha256"}) wanted[name] = true;
    if (deserializeJson(json, reader, DeserializationOption::Filter(wanted))) return reader.problem();
  }
  if (json["version"] != 1 || !json["bundle_id"].is<const char*>() || !json["created_at_ms"].is<int64_t>() ||
      !json["pack_size"].is<uint32_t>() || !json["pack_sha256"].is<const char*>()) {
    return Checked::kBad;
  }
  manifest.bundle_id = json["bundle_id"].as<const char*>();
  manifest.created_at_ms = json["created_at_ms"].as<int64_t>();
  manifest.pack_size = json["pack_size"].as<uint32_t>();
  manifest.pack_sha256 = json["pack_sha256"].as<const char*>();

  if (!reader.seek(0) || !findCards(reader)) return reader.problem();
  CardPages pages;
  int c = skipSpace(reader);
  while (c != ']') {
    if (c != '{') return reader.problem();
    uint32_t place = reader.position() - 1;
    if (!reader.seek(place) || deserializeJson(json, reader)) return reader.problem();
    Card card{};
    card.place = place;
    if (cards.size() == kMaxCards || !parseCard(json, manifest.pack_size, card, pages)) return Checked::kBad;
    cards.push_back(card);
    c = skipSpace(reader);
    if (c == ',') c = skipSpace(reader);
    else if (c != ']') return reader.problem();
  }
  return Checked::kGood;
}

Checked readPages(Storage& storage, char slot, const Card& card, CardPages& pages) {
  Reader reader(storage.open(manifestPath(slot).c_str(), Mode::kRead));
  JsonDocument json;
  Card again{};
  if (!reader.seek(card.place) || deserializeJson(json, reader)) return reader.problem();
  // The places were checked against the pack's size when the manifest was read.
  return parseCard(json, UINT32_MAX, again, pages) && again.id == card.id ? Checked::kGood : Checked::kBad;
}

}  // namespace core

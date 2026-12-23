// A downloaded bundle: manifest_<slot>.json and pack_<slot>.bin. The manifest can be larger than the ESP32's free
// memory once parsed, so it stays on the card, and only a few numbers for each card are kept.
#pragma once

#include <string>
#include <vector>

#include "platform.h"

namespace core {

struct Page {
  uint32_t offset;
  uint32_t length;
};

struct Card {
  int64_t id;
  uint32_t place;  // where its object starts in the manifest
  uint16_t steps_left;
  uint16_t fail_steps;
};

struct Manifest {
  std::string bundle_id;
  int64_t created_at_ms = 0;
  uint32_t pack_size = 0;
  std::string pack_sha256;
};

struct CardPages {
  std::vector<Page> front, back;
  size_t back_start = 0;
};

enum class Checked { kGood, kBad, kStorageFailed };

std::string manifestPath(char slot);
std::string packPath(char slot);

// Reads and checks every part of the manifest, so that a card can't turn out to be unusable halfway through a session.
Checked readManifest(Storage& storage, char slot, Manifest& manifest, std::vector<Card>& cards);
Checked readPages(Storage& storage, char slot, const Card& card, CardPages& pages);

}  // namespace core

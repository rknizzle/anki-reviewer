#include "session.h"

#include <algorithm>

namespace core {
namespace {

constexpr size_t kCardsBetween = 10;

}  // namespace

void Session::start(std::vector<Card> cards) {
  cards_ = std::move(cards);
  queue_.clear();
  for (size_t i = 0; i < cards_.size(); ++i) queue_.push_back(uint16_t(i));
}

void Session::answer(int64_t card_id, int rating) {
  auto place = std::find_if(queue_.begin(), queue_.end(), [&](uint16_t i) { return cards_[i].id == card_id; });
  if (place == queue_.end()) return;
  uint16_t index = *place;
  uint16_t& steps = cards_[index].steps_left;
  switch (rating) {
    case 1: steps = cards_[index].fail_steps; break;
    case 2: steps = steps == 1 ? 0 : steps; break;
    case 3: --steps; break;
    case 4: steps = 0; break;
    default: return;
  }
  queue_.erase(place);
  if (steps) queue_.insert(queue_.begin() + std::min(kCardsBetween, queue_.size()), index);
}

}  // namespace core

// Which card comes next. The same answers in the same order always give the same session, which is how it's worked
// out again from the journal.
#pragma once

#include <vector>

#include "bundle.h"

namespace core {

class Session {
 public:
  void start(std::vector<Card> cards);
  void answer(int64_t card_id, int rating);
  const Card* current() const { return queue_.empty() ? nullptr : &cards_[queue_.front()]; }
  size_t left() const { return queue_.size(); }  // cards that aren't finished
  size_t total() const { return cards_.size(); }

 private:
  std::vector<Card> cards_;
  std::vector<uint16_t> queue_;  // places in cards_, the next one first
};

}  // namespace core

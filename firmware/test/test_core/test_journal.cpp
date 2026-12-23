#include "journal.h"

#include "fakes.h"

using namespace core;

static Review makeReview(int number, const std::string& bundle = "b1", bool exact = true) {
  char id[33];
  snprintf(id, sizeof id, "%032x", unsigned(number));
  return {id, bundle, 1700000000000 + number, 1 + number % 4, 1790000000000 + number, exact, 4200};
}

static std::vector<std::string> ids(Journal& journal, size_t most = 1000) {
  std::vector<Review> reviews;
  REQUIRE(journal.unsent(most, reviews));
  std::vector<std::string> result;
  for (auto& review : reviews) result.push_back(review.id);
  return result;
}

static std::vector<int64_t> answered(Journal& journal) {
  std::vector<int64_t> cards;
  REQUIRE(journal.answers([&](int64_t card, int) { cards.push_back(card - 1700000000000); }));
  return cards;
}

TEST_CASE("the journal gives back what was added") {
  FakeStorage storage;
  Journal journal(storage);
  CHECK_FALSE(journal.add(makeReview(1)));  // not loaded yet
  REQUIRE(journal.load());
  Review longest = makeReview(7, std::string(64, 'x'), false);
  longest.card_id = INT64_MAX;
  longest.answered_at_ms = INT64_MAX - 1;
  longest.time_taken_ms = UINT32_MAX;
  REQUIRE(journal.useBundle(longest.bundle_id, 'b', 1790000000000));
  REQUIRE(journal.add(longest));

  Journal again(storage);
  REQUIRE(again.load());
  CHECK(again.state().bundle_id == longest.bundle_id);
  CHECK(again.state().slot == 'b');
  CHECK(again.state().synced_at_ms == 1790000000000);
  CHECK(again.state().last_time_ms == longest.answered_at_ms);
  std::vector<Review> reviews;
  REQUIRE(again.unsent(10, reviews));
  REQUIRE(reviews.size() == 1);
  CHECK(reviews[0].id == longest.id);
  CHECK(reviews[0].bundle_id == longest.bundle_id);
  CHECK(reviews[0].card_id == longest.card_id);
  CHECK(reviews[0].rating == longest.rating);
  CHECK(reviews[0].answered_at_ms == longest.answered_at_ms);
  CHECK(reviews[0].time_exact == false);
  CHECK(reviews[0].time_taken_ms == longest.time_taken_ms);
}

TEST_CASE("a damaged line is skipped, and the ones before and after it count") {
  for (size_t cut = 0;; ++cut) {
    FakeStorage storage;
    Journal journal(storage);
    REQUIRE(journal.load());
    REQUIRE(journal.add(makeReview(1)));
    REQUIRE(journal.add(makeReview(2)));
    std::string& text = storage.files["reviews_a.log"].text;
    size_t last_line = text.size() - text.rfind('\n', text.size() - 2) - 1;
    if (cut > last_line) break;
    text.resize(text.size() - cut);  // the end of the last line is gone
    Journal again(storage);
    REQUIRE(again.load());
    // Without only its newline the line is whole, and has to count from the start: if it came back later, the card
    // would have been answered again by then.
    std::vector<std::string> expected{makeReview(1).id};
    if (cut <= 1) expected.push_back(makeReview(2).id);
    CHECK(ids(again) == expected);
    REQUIRE(again.add(makeReview(3)));
    expected.push_back(makeReview(3).id);
    Journal last(storage);
    REQUIRE(last.load());
    CHECK(ids(last) == expected);
  }
}

TEST_CASE("one changed character is noticed") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.add(makeReview(1)));
  REQUIRE(journal.add(makeReview(2)));
  const std::string good = storage.files["reviews_a.log"].text;
  size_t start = good.find("R ");
  for (size_t i = start; i < good.find('\n', start); ++i) {
    storage.files["reviews_a.log"].text[i] ^= 1;
    Journal again(storage);
    REQUIRE(again.load());
    CHECK(ids(again) == std::vector<std::string>{makeReview(2).id});
    storage.files["reviews_a.log"].text = good;
  }
}

TEST_CASE("after a failed write nothing more is written until the journal was read again") {
  FakeStorage storage;
  storage.lands = Lands::kEverything;  // it says it failed, but it's all there
  Journal journal(storage);
  REQUIRE(journal.load());
  storage.fail_write_at = storage.writes + 1;
  CHECK_FALSE(journal.add(makeReview(1)));
  CHECK_FALSE(journal.add(makeReview(2)));
  CHECK_FALSE(journal.markSent({makeReview(1).id}));
  REQUIRE(journal.load());
  CHECK(ids(journal) == std::vector<std::string>{makeReview(1).id});
}

TEST_CASE("a review that was added twice counts once") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.useBundle("b1", 'a', 1));
  REQUIRE(journal.add(makeReview(1)));
  REQUIRE(journal.add(makeReview(1)));
  REQUIRE(journal.load());
  CHECK(journal.state().unsent == 1);
  CHECK(ids(journal).size() == 1);
  CHECK(answered(journal).size() == 1);
  REQUIRE(journal.markSent({makeReview(1).id}));
  CHECK(journal.state().unsent == 0);
  CHECK(answered(journal).size() == 1);
}

TEST_CASE("sent answers stay for as long as their bundle is in use") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.useBundle("b1", 'a', 1));
  for (int i = 1; i <= 4; ++i) REQUIRE(journal.add(makeReview(i)));
  REQUIRE(journal.markSent({makeReview(1).id, makeReview(3).id}));
  CHECK(journal.state().unsent == 2);
  CHECK(ids(journal) == std::vector<std::string>{makeReview(2).id, makeReview(4).id});
  CHECK(ids(journal, 1) == std::vector<std::string>{makeReview(2).id});
  CHECK(answered(journal) == std::vector<int64_t>{1, 2, 3, 4});  // still in order

  REQUIRE(journal.useBundle("b2", 'b', 2));
  CHECK(answered(journal).empty());
  REQUIRE(journal.add(makeReview(5, "b2")));
  REQUIRE(journal.compact());
  CHECK(answered(journal) == std::vector<int64_t>{5});
  CHECK(ids(journal) == std::vector<std::string>{makeReview(2).id, makeReview(4).id, makeReview(5).id});
  CHECK(storage.files["reviews_a.log"].text.find(makeReview(1).id) == std::string::npos);
  CHECK(storage.files.count("reviews_b.log") == 0);
}

TEST_CASE("only answers since the clock was lost are corrected") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.clockLost(5));
  REQUIRE(journal.add(makeReview(1, "b1", false)));
  REQUIRE(journal.clockLost(6));
  CHECK(journal.state().estimated == 0);
  REQUIRE(journal.add(makeReview(2, "b1", false)));
  REQUIRE(journal.add(makeReview(3, "b1", true)));
  CHECK(journal.state().estimated == 1);
  REQUIRE(journal.correctTimes(1000));
  CHECK(journal.state().estimated == 0);
  std::vector<Review> reviews;
  REQUIRE(journal.unsent(10, reviews));
  CHECK(reviews[0].answered_at_ms == makeReview(1).answered_at_ms);
  CHECK_FALSE(reviews[0].time_exact);
  CHECK(reviews[1].answered_at_ms == makeReview(2).answered_at_ms + 1000);
  CHECK(reviews[1].time_exact);
  CHECK(reviews[2].answered_at_ms == makeReview(3).answered_at_ms);
}

TEST_CASE("a review that was added twice doesn't hide a lost clock") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.useBundle("b1", 'a', 1));
  REQUIRE(journal.add(makeReview(1)));
  REQUIRE(journal.add(makeReview(1)));  // the first time, the SD card said it had failed
  REQUIRE(journal.load());
  REQUIRE(journal.clockLost(5));
  REQUIRE(journal.add(makeReview(2, "b1", false)));
  REQUIRE(journal.correctTimes(1000));
  CHECK(journal.state().estimated == 0);
  std::vector<Review> reviews;
  REQUIRE(journal.unsent(10, reviews));
  REQUIRE(reviews.size() == 2);
  CHECK(reviews[1].answered_at_ms == makeReview(2).answered_at_ms + 1000);
  CHECK(reviews[1].time_exact);
}

TEST_CASE("a download only counts until something is answered") {
  FakeStorage storage;
  Journal journal(storage);
  REQUIRE(journal.load());
  REQUIRE(journal.startDownload("b2", 77));
  REQUIRE(journal.compact());
  CHECK(journal.state().download_id == "b2");
  CHECK(journal.state().download_floor_ms == 77);
  REQUIRE(journal.add(makeReview(1)));
  CHECK(journal.state().download_id == "");
  REQUIRE(journal.markSent({makeReview(1).id}));
  REQUIRE(journal.load());
  CHECK(journal.state().download_id == "");
  REQUIRE(journal.startDownload("b3", 78));
  REQUIRE(journal.dropDownload());
  CHECK(journal.state().download_id == "");
}

// A review that was reported saved is never lost, and a review is never sent after it was marked sent, whatever fails.
TEST_CASE("the journal survives a power cut or a failure at every write") {
  for (bool cut : {true, false}) {
    for (Lands lands : kAllLands) {
      for (int at = 0;; ++at) {
        FakeStorage storage;
        storage.lands = lands;
        (cut ? storage.cut_at : storage.fail_write_at) = at;
        CAPTURE(cut);
        CAPTURE(int(lands));
        CAPTURE(at);
        std::vector<std::string> saved, sent;
        std::string trying;
        bool ended = false;
        auto steps = [&] {
          Journal journal(storage);
          auto must = [&](bool good) {
            if (!good) ended = true;
            return good;
          };
          if (!must(journal.load()) || !must(journal.useBundle("b1", 'a', 1))) return;
          for (int i = 0; i < 6; ++i) {
            trying = makeReview(i).id;
            if (!must(journal.add(makeReview(i)))) return;
            saved.push_back(trying);
            trying.clear();
            if (i % 3 == 2) {
              std::vector<std::string> batch(saved.end() - 3, saved.end() - 1);
              if (!must(journal.markSent(batch))) return;
              sent.insert(sent.end(), batch.begin(), batch.end());
            }
          }
        };
        try {
          steps();
        } catch (const PowerCut&) {
          ended = true;
        }
        if (!ended) break;  // past the last write
        storage.turnOn();
        storage.cut_at = storage.fail_write_at = -1;
        Journal journal(storage);
        REQUIRE(journal.load());
        std::vector<std::string> unsent = ids(journal);
        size_t count = answered(journal).size();
        if (journal.state().bundle_id == "b1") {
          bool extra = !trying.empty() && std::find(unsent.begin(), unsent.end(), trying) != unsent.end();
          CHECK(count == saved.size() + extra);
        } else {
          CHECK(saved.empty());
        }
        for (auto& id : sent) CHECK(std::find(unsent.begin(), unsent.end(), id) == unsent.end());
        std::vector<std::string> marking;  // it may or may not have got as far as this
        if (saved.size() % 3 == 0 && saved.size() / 3 * 2 > sent.size()) marking.assign(saved.end() - 3, saved.end() - 1);
        for (auto& id : saved) {
          auto in = [&](const std::vector<std::string>& list) { return std::find(list.begin(), list.end(), id) != list.end(); };
          if (!in(sent) && !in(marking)) CHECK(in(unsent));
        }
        // And it still works.
        REQUIRE(journal.add(makeReview(100)));
        REQUIRE(journal.load());
        CHECK(ids(journal).back() == makeReview(100).id);
      }
    }
  }
}

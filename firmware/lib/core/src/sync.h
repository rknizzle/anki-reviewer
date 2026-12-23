// One sync: send the answers, then fetch a new bundle. The steps are under "How the device syncs" in docs/design.md.
#pragma once

#include <string>

#include "config.h"
#include "journal.h"
#include "platform.h"

namespace core {

class SyncObserver {
 public:
  virtual ~SyncObserver() = default;
  virtual bool keepGoing() = 0;  // false once the user has cancelled
  virtual void progress(const std::string& step, int percent) = 0;  // percent is -1 if it isn't known
};

struct SyncResult {
  enum Outcome { kDone, kCancelled, kFailed, kStorageFailed } outcome;
  std::string message;  // for the user: what went wrong, or after kDone what the server has to say, if anything
};

// Whatever it returns, the caller has to load the journal and the bundle again.
SyncResult sync(Platform& platform, const Config& config, Journal& journal, SyncObserver& observer);

}  // namespace core

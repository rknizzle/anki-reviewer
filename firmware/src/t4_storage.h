// The SD card.
#pragma once

#include <SPI.h>

#include "platform.h"

class T4Storage : public core::Storage {
 public:
  bool mount() override;
  std::unique_ptr<core::File> open(const char* path, core::Mode mode) override;
  core::Found find(const char* path, uint32_t* size) override;
  bool remove(const char* path) override;
  core::StorageProblem problem() override { return problem_; }

 private:
  class Handle;
  static constexpr uint8_t kNoDrive = 0xff;

  void unmount();
  bool tryMount(core::StorageProblem& problem);
  // Works out and remembers what's wrong, from errno. Always false.
  bool fail(const char* what, bool full = false);

  SPIClass spi_{HSPI};
  bool started_ = false;
  uint8_t drive_ = kNoDrive;
  bool slow_ = false;
  core::StorageProblem problem_ = core::StorageProblem::kNoCard;
};

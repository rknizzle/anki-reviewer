// A folder on the Mac as the SD card, with the things that go wrong with one.
#pragma once

#include <string>

#include "platform.h"

class FolderStorage : public core::Storage {
 public:
  explicit FolderStorage(std::string folder) : folder_(std::move(folder)) {}

  bool removed = false;
  bool full = false;
  int cut_at_write = 0;  // the power goes during this write, counting from 1. The program ends there with kPowerCut
  static constexpr int kPowerCut = 9;

  bool mount() override;
  std::unique_ptr<core::File> open(const char* path, core::Mode mode) override;
  core::Found find(const char* path, uint32_t* size) override;
  bool remove(const char* path) override;
  core::StorageProblem problem() override { return problem_; }

 private:
  class Handle;

  bool fail(core::StorageProblem problem);
  bool powerGoes() { return cut_at_write > 0 && --cut_at_write == 0; }

  std::string folder_;
  core::StorageProblem problem_ = core::StorageProblem::kFailed;
};

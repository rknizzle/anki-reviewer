#include "folder_storage.h"

#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

using core::Found;
using core::Mode;
using core::StorageProblem;

namespace {

[[noreturn]] void cutPower() {
  printf("The power went during a write to the SD card.\n");
  fflush(stdout);
  _exit(FolderStorage::kPowerCut);  // nothing is cleaned up, as when the power really goes
}

}  // namespace

// Writes go straight to the file, so what was written before a power cut is there after it.
class FolderStorage::Handle : public core::File {
 public:
  Handle(FolderStorage& storage, int file) : storage_(storage), file_(file) {}
  ~Handle() override { close(file_); }

  int read(uint8_t* data, size_t size) override {
    int got = storage_.removed ? -1 : int(::read(file_, data, size));
    if (got < 0) storage_.fail(StorageProblem::kFailed);
    return got;
  }
  bool seek(uint32_t position) override {
    return (!storage_.removed && lseek(file_, off_t(position), SEEK_SET) >= 0) || storage_.fail(StorageProblem::kFailed);
  }
  bool write(const uint8_t* data, size_t size) override {
    if (storage_.removed) return storage_.fail(StorageProblem::kNoCard);
    const bool cut = storage_.powerGoes();
    if (cut || storage_.full) size /= 2;
    bool good = ::write(file_, data, size) == ssize_t(size);
    if (cut) cutPower();
    if (storage_.full || (!good && errno == ENOSPC)) return storage_.fail(StorageProblem::kFull);
    return good || storage_.fail(StorageProblem::kFailed);
  }
  bool flush() override {
    if (storage_.powerGoes()) cutPower();
    return !storage_.removed || storage_.fail(StorageProblem::kNoCard);
  }

 private:
  FolderStorage& storage_;
  int file_;
};

bool FolderStorage::fail(StorageProblem problem) {
  problem_ = removed ? StorageProblem::kNoCard : problem;
  return false;
}

bool FolderStorage::mount() {
  struct stat info;
  return (!removed && stat(folder_.c_str(), &info) == 0 && S_ISDIR(info.st_mode)) || fail(StorageProblem::kNoCard);
}

std::unique_ptr<core::File> FolderStorage::open(const char* path, Mode mode) {
  if (mode == Mode::kCreate && powerGoes()) cutPower();
  int flags = mode == Mode::kRead ? O_RDONLY : mode == Mode::kAppend ? O_WRONLY | O_CREAT | O_APPEND : O_WRONLY | O_CREAT | O_TRUNC;
  int file = removed ? -1 : ::open((folder_ + "/" + path).c_str(), flags, 0644);
  if (file < 0) return fail(StorageProblem::kFailed), nullptr;
  return std::make_unique<Handle>(*this, file);
}

Found FolderStorage::find(const char* path, uint32_t* size) {
  struct stat info;
  if (removed) return fail(StorageProblem::kNoCard), Found::kUnknown;
  if (stat((folder_ + "/" + path).c_str(), &info) == 0) {
    if (size) *size = uint32_t(info.st_size);
    return Found::kYes;
  }
  if (errno == ENOENT) return Found::kNo;
  return fail(StorageProblem::kFailed), Found::kUnknown;
}

bool FolderStorage::remove(const char* path) {
  if (powerGoes()) cutPower();
  return (!removed && unlink((folder_ + "/" + path).c_str()) == 0) || fail(StorageProblem::kFailed);
}

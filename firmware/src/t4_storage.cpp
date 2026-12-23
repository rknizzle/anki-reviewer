#include "t4_storage.h"

#include <Arduino.h>
#include <errno.h>
#include <fcntl.h>
#include <ff.h>  // before diskio.h, which needs its types

#include <diskio.h>
#include <sd_defines.h>
#include <sd_diskio.h>
#include <sys/stat.h>
#include <unistd.h>

#include "pins.h"

using core::Found;
using core::Mode;
using core::StorageProblem;

namespace {

constexpr const char* kRoot = "/sd";
constexpr int kFast = 20000000, kSlow = 4000000;
constexpr uint8_t kMostFiles = 4;

std::string full(const char* path) { return std::string(kRoot) + "/" + path; }

}  // namespace

// Straight to the FAT driver, with none of C's own buffers in between, so flush() is only about the card.
class T4Storage::Handle : public core::File {
 public:
  Handle(T4Storage& storage, int file) : storage_(storage), file_(file) {}
  ~Handle() override { close(file_); }

  int read(uint8_t* data, size_t size) override {
    int got = ::read(file_, data, size);
    if (got < 0) storage_.fail("read");
    return got;
  }
  bool seek(uint32_t position) override { return lseek(file_, off_t(position), SEEK_SET) >= 0 || storage_.fail("seek"); }
  bool write(const uint8_t* data, size_t size) override {
    errno = 0;
    ssize_t written = ::write(file_, data, size);
    if (written == ssize_t(size)) return true;
    // Without an error, it stopped because there was no more room.
    return storage_.fail("write", errno == ENOSPC || (written >= 0 && errno == 0));
  }
  bool flush() override { return fsync(file_) == 0 || storage_.fail("flush"); }

 private:
  T4Storage& storage_;
  int file_;
};

void T4Storage::unmount() {
  if (drive_ == kNoDrive) return;
  sdcard_unmount(drive_);
  sdcard_uninit(drive_);
  drive_ = kNoDrive;
}

bool T4Storage::tryMount(StorageProblem& problem) {
  unmount();
  drive_ = sdcard_init(pins::kCardSelect, &spi_, slow_ ? kSlow : kFast);
  if (drive_ == kNoDrive) return problem = StorageProblem::kFailed, false;
  if (sdcard_mount(drive_, kRoot, kMostFiles, false)) return true;  // false: never format it
  const sdcard_type_t type = sdcard_type(drive_);
  problem = type == CARD_NONE || type == CARD_UNKNOWN ? StorageProblem::kNoCard : StorageProblem::kFailed;
  unmount();
  return false;
}

bool T4Storage::mount() {
  if (!started_) {
    started_ = true;
    spi_.begin(pins::kCardClock, pins::kCardDataIn, pins::kCardDataOut, pins::kCardSelect);
  }
  StorageProblem problem = StorageProblem::kNoCard;
  bool good = tryMount(problem);
  if (!good && problem == StorageProblem::kFailed && !slow_) {
    slow_ = true;
    good = tryMount(problem);
  }
  if (!good) problem_ = problem;
  Serial.printf("SD card: %s\n", good ? slow_ ? "ready, at the slow speed" : "ready" : problem == StorageProblem::kNoCard ? "none found" : "there, but not readable as FAT32");
  return good;
}

bool T4Storage::fail(const char* what, bool full) {
  const int error = errno;
  if (full) {
    problem_ = StorageProblem::kFull;
  } else if (drive_ == kNoDrive || (disk_status(drive_) & STA_NOINIT)) {  // this asks the card itself
    problem_ = StorageProblem::kNoCard;
  } else {
    problem_ = StorageProblem::kFailed;
    slow_ = true;  // from the next mount() on. Long wires or a poor card may only manage that
  }
  Serial.printf("SD card: %s failed, error %d, problem %d\n", what, error, int(problem_));
  return false;
}

std::unique_ptr<core::File> T4Storage::open(const char* path, Mode mode) {
  const int flags = mode == Mode::kRead ? O_RDONLY : mode == Mode::kAppend ? O_WRONLY | O_CREAT | O_APPEND : O_WRONLY | O_CREAT | O_TRUNC;
  int file = drive_ == kNoDrive ? -1 : ::open(full(path).c_str(), flags, 0644);
  if (file >= 0) return std::unique_ptr<core::File>(new Handle(*this, file));
  // The driver says "denied" when there's no room for one more name.
  fail("open", drive_ != kNoDrive && mode != Mode::kRead && errno == EACCES);
  return nullptr;
}

Found T4Storage::find(const char* path, uint32_t* size) {
  struct stat info;
  // Without a card there are no files either, but that says nothing about the card's.
  if (drive_ == kNoDrive) return fail("find"), Found::kUnknown;
  if (stat(full(path).c_str(), &info) == 0) {
    if (size) *size = uint32_t(info.st_size);
    return Found::kYes;
  }
  if (errno == ENOENT) return Found::kNo;
  return fail("find"), Found::kUnknown;
}

bool T4Storage::remove(const char* path) { return (drive_ != kNoDrive && unlink(full(path).c_str()) == 0) || fail("remove"); }

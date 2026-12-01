// Network calls are never used for slicing; stub them out so no GUI library is needed.
#include "slic3r/Utils/Http.hpp"
#include <stdexcept>
namespace Slic3r {
struct Http::priv {};
Http::Http(const std::string&) {}
Http::~Http() {}
Http Http::get(std::string url) { return Http(url); }
Http& Http::timeout_max(long) { return *this; }
Http& Http::on_complete(CompleteFn) { return *this; }
Http& Http::on_error(ErrorFn) { return *this; }
void Http::perform_sync() {}
}
#define NANOSVG_IMPLEMENTATION
#include "nanosvg/nanosvg.h"

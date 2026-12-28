#ifndef SRC_MOBILE_VERSION_H_
#define SRC_MOBILE_VERSION_H_

#include "node_version.h"

// The version of node-js-mobile-reborn, reported as process.versions.mobile.
// Node's own version stays in process.version. tools/release/bump-version.py writes
// these lines; do not edit them by hand.
#define NODE_MOBILE_MAJOR_VERSION 1
#define NODE_MOBILE_MINOR_VERSION 0
#define NODE_MOBILE_PATCH_VERSION 0

#define NODE_MOBILE_VERSION_STRING                                             \
  NODE_STRINGIFY(NODE_MOBILE_MAJOR_VERSION)                                    \
  "." NODE_STRINGIFY(NODE_MOBILE_MINOR_VERSION) "." NODE_STRINGIFY(            \
      NODE_MOBILE_PATCH_VERSION)

#endif  // SRC_MOBILE_VERSION_H_

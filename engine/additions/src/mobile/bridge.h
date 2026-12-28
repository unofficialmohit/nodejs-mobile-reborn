#ifndef SRC_MOBILE_BRIDGE_H_
#define SRC_MOBILE_BRIDGE_H_

// C API between a host app and the Node.js runtime running inside it.
//
// The Android (JNI) and iOS (Swift) wrappers are both built on these functions.
// The JavaScript side is the module `node-js-mobile-reborn`, which the bridge
// installs before the app's own script runs.

#include <stdbool.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

// Called on the Node.js thread for every message JavaScript sends. The strings
// are UTF-8 and only valid during the call. `message` may contain NUL bytes, so
// use `length`.
typedef void (*node_mobile_listener)(const char* channel,
                                     const char* message,
                                     size_t length,
                                     void* context);

// Runs Node.js on the calling thread and returns its exit code once it stops.
// The thread needs a stack of at least 2 MB.
//
// `arguments` is what would follow `node` on a command line, so the first entry
// is normally the script path. `support_dir` is the absolute path of an existing
// writable directory, where the bridge keeps its JavaScript module.
//
// Node.js can only be started once per process. A second call returns -1, as
// does a failure to write to `support_dir`.
int node_mobile_start(int count,
                      const char* const* arguments,
                      const char* support_dir);

// Sets the function that receives messages from JavaScript. NULL removes it.
void node_mobile_set_listener(node_mobile_listener listener, void* context);

// Sends a message to JavaScript. Callable from any thread. Messages sent before
// the runtime is ready are kept and delivered in order. Returns false once
// Node.js has stopped.
bool node_mobile_send(const char* channel, const char* message, size_t length);

// Stops Node.js as if the script had called process.exit(), after the messages
// sent before. Callable from any thread, and returns at once: node_mobile_start()
// returns when Node.js has stopped. JavaScript that never returns to the event
// loop is not interrupted. Returns false if Node.js is not running.
bool node_mobile_stop(void);

#ifdef __cplusplus
}
#endif

#endif  // SRC_MOBILE_BRIDGE_H_

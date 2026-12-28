// Connects NodeRuntime.java to the C bridge. Text crosses JNI as UTF-8 byte
// arrays, because JNI's own string functions use a modified UTF-8 that turns
// emoji and NUL characters into something JavaScript does not understand.

#include <android/log.h>
#include <jni.h>
#include <unistd.h>

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <string>
#include <thread>
#include <vector>

#include "mobile/bridge.h"

// From c-ares, the DNS library inside libnode.so.
extern "C" {
int ares_library_init(int flags);
void ares_library_init_jvm(JavaVM* jvm);
int ares_library_init_android(jobject connectivity_manager);
}

namespace {

jclass runtime_class;
jmethodID receive_method;

std::string ToString(JNIEnv* env, jbyteArray bytes) {
  std::string out(env->GetArrayLength(bytes), '\0');
  env->GetByteArrayRegion(
      bytes, 0, out.size(), reinterpret_cast<jbyte*>(out.data()));
  return out;
}

jbyteArray ToBytes(JNIEnv* env, const char* data, size_t length) {
  jbyteArray out = env->NewByteArray(length);
  if (out != nullptr)
    env->SetByteArrayRegion(
        out, 0, length, reinterpret_cast<const jbyte*>(data));
  return out;
}

// Runs on the Node.js thread, the one nativeStart() was called on, so the
// JNIEnv passed as context is the right one.
void OnMessage(const char* channel,
               const char* message,
               size_t length,
               void* context) {
  JNIEnv* env = static_cast<JNIEnv*>(context);
  jbyteArray name = ToBytes(env, channel, std::strlen(channel));
  jbyteArray text = ToBytes(env, message, length);
  if (name != nullptr && text != nullptr)
    env->CallStaticVoidMethod(runtime_class, receive_method, name, text);
  if (env->ExceptionCheck()) {
    env->ExceptionDescribe();
    env->ExceptionClear();
  }
  // This thread never returns to Java, so nothing else frees these.
  if (name != nullptr) env->DeleteLocalRef(name);
  if (text != nullptr) env->DeleteLocalRef(text);
}

// Android tells only Java which DNS servers the phone uses. c-ares can ask, once
// it has the JVM and the ConnectivityManager; without them, dns.resolve() would
// send its questions to a server on the phone that does not exist.
void GiveDnsServers(JNIEnv* env, jobject connectivity_manager) {
  JavaVM* jvm;
  if (connectivity_manager == nullptr || env->GetJavaVM(&jvm) != JNI_OK) return;
  // c-ares counts its users and forgets both when the last one is gone, which
  // could be a worker that ends. This one stays.
  ares_library_init(0);
  ares_library_init_jvm(jvm);
  if (ares_library_init_android(connectivity_manager) != 0)
    __android_log_write(ANDROID_LOG_WARN, "node", "no access to DNS servers");
}

// Android discards stdout and stderr, so console.log() would be lost.
void SendOutputToLogcat() {
  int ends[2];
  if (pipe(ends) != 0) return;
  std::setvbuf(stdout, nullptr, _IOLBF, 0);
  std::setvbuf(stderr, nullptr, _IONBF, 0);
  dup2(ends[1], STDOUT_FILENO);
  dup2(ends[1], STDERR_FILENO);
  close(ends[1]);
  std::thread([input = ends[0]] {
    constexpr size_t kLongestLine = 4000;  // logcat cuts off longer entries
    std::string line;
    char buffer[4096];
    ssize_t count;
    while ((count = read(input, buffer, sizeof(buffer))) > 0) {
      for (ssize_t i = 0; i < count; i++) {
        if (buffer[i] != '\n') line += buffer[i];
        if (buffer[i] == '\n' || line.size() == kLongestLine) {
          __android_log_write(ANDROID_LOG_INFO, "node", line.c_str());
          line.clear();
        }
      }
    }
    close(input);
  }).detach();
}

}  // namespace

extern "C" JNIEXPORT jint JNICALL
Java_nodejs_mobile_reborn_NodeRuntime_nativeStart(JNIEnv* env,
                                                  jclass type,
                                                  jobjectArray arguments,
                                                  jbyteArray directory,
                                                  jobject connectivity) {
  runtime_class = static_cast<jclass>(env->NewGlobalRef(type));
  receive_method = env->GetStaticMethodID(type, "receive", "([B[B)V");
  if (receive_method == nullptr) return -1;  // the Java exception is pending

  std::vector<std::string> strings;
  for (jsize i = 0; i < env->GetArrayLength(arguments); i++) {
    auto item = static_cast<jbyteArray>(env->GetObjectArrayElement(arguments, i));
    strings.push_back(ToString(env, item));
    env->DeleteLocalRef(item);
  }
  std::vector<const char*> pointers;
  for (const std::string& string : strings) pointers.push_back(string.c_str());

  // An Android process starts in "/", where it cannot create files.
  const std::string files = ToString(env, directory);
  if (chdir(files.c_str()) != 0) return -1;

  SendOutputToLogcat();
  GiveDnsServers(env, connectivity);
  node_mobile_set_listener(OnMessage, env);
  const int code = node_mobile_start(
      static_cast<int>(pointers.size()), pointers.data(), files.c_str());
  node_mobile_set_listener(nullptr, nullptr);
  return code;
}

extern "C" JNIEXPORT jboolean JNICALL
Java_nodejs_mobile_reborn_NodeRuntime_nativeSend(JNIEnv* env,
                                                 jclass,
                                                 jbyteArray channel,
                                                 jbyteArray message) {
  const std::string text = ToString(env, message);
  return node_mobile_send(
      ToString(env, channel).c_str(), text.data(), text.size());
}

extern "C" JNIEXPORT jboolean JNICALL
Java_nodejs_mobile_reborn_NodeRuntime_nativeStop(JNIEnv*, jclass) {
  return node_mobile_stop();
}

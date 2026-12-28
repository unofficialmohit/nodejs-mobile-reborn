# Native code calls NodeRuntime.receive() by name.
-keep class nodejs.mobile.reborn.NodeRuntime {
    native <methods>;
    static void receive(byte[], byte[]);
}

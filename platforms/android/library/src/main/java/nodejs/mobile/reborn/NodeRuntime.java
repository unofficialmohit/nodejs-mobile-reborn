package nodejs.mobile.reborn;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.os.Handler;
import android.os.Looper;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.util.Log;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/**
 * Runs Node.js inside the app, on a thread of its own.
 *
 * <p>Put your JavaScript in {@code src/main/assets/nodejs-project}, then:
 *
 * <pre>{@code
 * NodeRuntime.on("greeting", message -> textView.setText(message));
 * NodeRuntime.start(context, "main.js");
 * NodeRuntime.send("name", "Android");
 * }</pre>
 *
 * <p>The script talks to the app through {@code require('node-js-mobile-reborn')}, which has the
 * same {@code on}, {@code off} and {@code send}.
 */
public final class NodeRuntime {
    /** Receives messages that JavaScript sends on one channel. */
    public interface MessageListener {
        void onMessage(String message);
    }

    /** Told when Node.js has stopped. */
    public interface ExitListener {
        /** @param code the exit code, or -1 if Node.js could not be started */
        void onExit(int code);
    }

    private static final String TAG = "NodeRuntime";
    private static final String PROJECT = "nodejs-project";
    private static final long STACK_SIZE = 4 * 1024 * 1024; // V8 expects about 1 MB to itself

    private static final Handler mainThread = new Handler(Looper.getMainLooper());
    private static final Map<String, List<MessageListener>> listeners = new ConcurrentHashMap<>();
    private static final List<ExitListener> exitListeners = new CopyOnWriteArrayList<>();
    private static boolean started;

    static {
        System.loadLibrary("node-js-mobile-reborn");
    }

    private NodeRuntime() {}

    /**
     * Starts Node.js and returns at once. A process can do this only once, even after the script
     * has ended.
     *
     * <p>The script's working directory and home directory are {@link Context#getFilesDir()}. Keep
     * data there: the copy of the project itself is replaced whenever the app is updated.
     *
     * @param script the script to run, relative to {@code assets/nodejs-project}. An absolute path
     *     is used as it is.
     * @param arguments what the script finds in {@code process.argv} from index 2
     * @throws IllegalStateException if Node.js was started before
     */
    public static void start(Context context, String script, String... arguments) {
        synchronized (NodeRuntime.class) {
            if (started) throw new IllegalStateException("Node.js can only start once per process");
            started = true;
        }
        Context app = context.getApplicationContext(); // an Activity would never be freed
        new Thread(null, () -> run(app, script, arguments), "node", STACK_SIZE).start();
    }

    /**
     * Calls the listener on the main thread for every message JavaScript sends on the channel. Add
     * listeners before {@link #start}: a message nobody listens for is dropped.
     */
    public static void on(String channel, MessageListener listener) {
        listeners.computeIfAbsent(channel, key -> new CopyOnWriteArrayList<>()).add(listener);
    }

    /** Removes a listener added with {@link #on}. */
    public static void off(String channel, MessageListener listener) {
        List<MessageListener> list = listeners.get(channel);
        if (list != null) list.remove(listener);
    }

    /** Calls the listener on the main thread once Node.js has stopped. */
    public static void onExit(ExitListener listener) {
        exitListeners.add(listener);
    }

    /**
     * Sends a message to JavaScript, from any thread. Messages sent early wait until the script
     * listens to the channel.
     *
     * @return false if Node.js has stopped
     */
    public static boolean send(String channel, String message) {
        return nativeSend(utf8(channel), utf8(message));
    }

    /**
     * Stops Node.js as if the script had called {@code process.exit()}, after the messages sent
     * before. Returns at once; {@link #onExit} tells when it has stopped. A script that never
     * returns to the event loop is not interrupted.
     *
     * @return false if Node.js is not running
     */
    public static boolean stop() {
        return nativeStop();
    }

    private static void run(Context context, String script, String[] arguments) {
        int code = -1;
        try {
            File files = context.getFilesDir();
            boolean absolute = new File(script).isAbsolute();
            List<byte[]> command = new ArrayList<>();
            command.add(utf8(absolute ? script : new File(installProject(context), script).getPath()));
            for (String argument : arguments) command.add(utf8(argument));

            // Unset on Android, where os.homedir() and os.tmpdir() would name directories an app
            // cannot write to.
            Os.setenv("HOME", files.getPath(), true);
            Os.setenv("TMPDIR", context.getCacheDir().getPath(), true);
            code = nativeStart(command.toArray(new byte[0][]), utf8(files.getPath()),
                    context.getSystemService(Context.CONNECTIVITY_SERVICE));
        } catch (IOException | ErrnoException | PackageManager.NameNotFoundException e) {
            Log.e(TAG, "Could not start Node.js", e);
        }
        int result = code;
        mainThread.post(() -> {
            for (ExitListener listener : exitListeners) listener.onExit(result);
        });
    }

    /** Called by native code on the Node.js thread. */
    static void receive(byte[] channel, byte[] message) {
        String name = new String(channel, StandardCharsets.UTF_8);
        String text = new String(message, StandardCharsets.UTF_8);
        mainThread.post(() -> {
            for (MessageListener listener :
                    listeners.getOrDefault(name, Collections.emptyList())) {
                listener.onMessage(text);
            }
        });
    }

    /**
     * Copies the project out of the APK, where Node.js cannot read it, unless that was already done
     * for this install of the app.
     */
    private static File installProject(Context context)
            throws IOException, PackageManager.NameNotFoundException {
        File project = new File(context.getFilesDir(), PROJECT);
        SharedPreferences copied = context.getSharedPreferences("node-js-mobile-reborn", 0);
        long updated =
                context.getPackageManager().getPackageInfo(context.getPackageName(), 0).lastUpdateTime;
        if (project.isDirectory() && copied.getLong(PROJECT, 0) == updated) return project;

        // The mark goes first and comes back last, so a copy cut short is done again.
        copied.edit().remove(PROJECT).commit();
        delete(project);
        ApplicationInfo app = context.getApplicationInfo();
        List<String> apks = new ArrayList<>();
        apks.add(app.sourceDir);
        if (app.splitSourceDirs != null) Collections.addAll(apks, app.splitSourceDirs);
        for (String apk : apks) extract(apk, context.getFilesDir());
        if (!project.isDirectory()) throw new IOException("The app has no assets/" + PROJECT);
        copied.edit().putLong(PROJECT, updated).commit();
        return project;
    }

    /** Reading the APK directly is far quicker than AssetManager for a large node_modules. */
    private static void extract(String apk, File target) throws IOException {
        String prefix = "assets/";
        byte[] buffer = new byte[64 * 1024];
        try (ZipFile zip = new ZipFile(apk)) {
            for (ZipEntry entry : Collections.list(zip.entries())) {
                if (!entry.getName().startsWith(prefix + PROJECT + "/") || entry.isDirectory()) {
                    continue;
                }
                File file = new File(target, entry.getName().substring(prefix.length()));
                File parent = file.getParentFile();
                if (!parent.isDirectory() && !parent.mkdirs()) {
                    throw new IOException("Could not create " + parent);
                }
                try (InputStream in = zip.getInputStream(entry);
                        OutputStream out = new FileOutputStream(file)) {
                    int count;
                    while ((count = in.read(buffer)) > 0) out.write(buffer, 0, count);
                }
            }
        }
    }

    private static void delete(File file) throws IOException {
        File[] children = file.listFiles();
        // Do not follow a link out of the project and delete what it points to.
        if (children != null && !isLink(file)) {
            for (File child : children) delete(child);
        }
        if (!file.delete() && file.exists()) throw new IOException("Could not delete " + file);
    }

    private static boolean isLink(File file) {
        try {
            return OsConstants.S_ISLNK(Os.lstat(file.getPath()).st_mode);
        } catch (ErrnoException e) {
            return false;
        }
    }

    private static byte[] utf8(String text) {
        return text.getBytes(StandardCharsets.UTF_8);
    }

    private static native int nativeStart(
            byte[][] arguments, byte[] directory, Object connectivityManager);

    private static native boolean nativeSend(byte[] channel, byte[] message);

    private static native boolean nativeStop();
}

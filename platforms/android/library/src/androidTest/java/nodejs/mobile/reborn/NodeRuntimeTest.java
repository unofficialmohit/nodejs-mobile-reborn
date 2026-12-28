package nodejs.mobile.reborn;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertThrows;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.os.Looper;
import android.util.Log;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;
import java.util.ArrayList;
import java.util.List;
import java.util.TimeZone;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;
import org.junit.Test;
import org.junit.runner.RunWith;

/** One test, because a process can only start Node.js once. */
@RunWith(AndroidJUnit4.class)
public class NodeRuntimeTest {
    private static final BlockingQueue<String> events = new LinkedBlockingQueue<>();

    private static String next(String during) throws InterruptedException {
        String event = events.poll(120, TimeUnit.SECONDS);
        assertTrue("Node.js did not answer in time. Waiting for: " + during, event != null);
        return event;
    }

    /** Runs nodejs-project/tests. tests/report.py reads their results from the log. */
    private static void runJavaScriptTests() throws Exception {
        List<String> failures = new ArrayList<>();
        String test = "the first test";
        NodeRuntime.send("run", "");
        while (true) {
            String event = next(test);
            assertFalse("Node.js stopped during: " + test, event.startsWith("exit "));
            JSONObject step = new JSONObject(event);
            test = step.optString("area") + ": " + step.optString("name");
            if (step.getString("step").equals("fail")) {
                failures.add(test + "\n" + step.getString("error"));
            } else if (step.getString("step").equals("end")) {
                break;
            }
        }
        assertEquals("", String.join("\n\n", failures));
    }

    @Test
    public void runsNodeInsideTheApp() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        String node = InstrumentationRegistry.getArguments().getString("nodeVersion");
        String library = InstrumentationRegistry.getArguments().getString("libraryVersion");

        NodeRuntime.on("test", message -> {
            assertEquals(Looper.getMainLooper(), Looper.myLooper());
            Log.i("node-test", message);
            NodeRuntime.send("noted", "");
            events.add(message);
        });
        NodeRuntime.on("echo", events::add);
        NodeRuntime.onExit(code -> events.add("exit " + code));

        // Sent before the script exists, so it has to wait for its listener.
        String text = "héllo 😀 \0 after NUL";
        assertFalse(NodeRuntime.stop());
        assertTrue(NodeRuntime.send("echo", text));
        NodeRuntime.start(context, "main.js", node, library, TimeZone.getDefault().getID());
        assertEquals(text, next("the first message"));
        assertThrows(
                IllegalStateException.class, () -> NodeRuntime.start(context, "main.js"));

        // Once is enough. The second run is about the other way to end.
        String ending = InstrumentationRegistry.getArguments().getString("ending", "stop");
        if (ending.equals("stop")) runJavaScriptTests();

        // Stopping, and an error in the script, end Node.js and leave the app running.
        NodeRuntime.send("end", ending);
        if (ending.equals("stop")) assertTrue(NodeRuntime.stop());
        assertEquals(ending.equals("stop") ? "exit 42" : "exit 1", next("the end"));
        assertFalse(NodeRuntime.send("echo", "too late"));
        assertFalse(NodeRuntime.stop());
    }
}

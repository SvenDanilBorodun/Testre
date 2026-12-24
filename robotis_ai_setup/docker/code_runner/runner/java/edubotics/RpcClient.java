package edubotics;

import java.io.FileNotFoundException;
import java.io.IOException;
import java.io.RandomAccessFile;
import java.net.StandardProtocolFamily;
import java.net.UnixDomainSocketAddress;
import java.nio.ByteBuffer;
import java.nio.channels.ByteChannel;
import java.nio.channels.SocketChannel;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Der eine Client: Rahmen, Schlüssel, Aufruf-Bremse, Antwort-Auswertung.
 *
 * GENERATED FILE — do not edit by hand. Rendered from the table in
 * physical_ai_server/workflow/robot_api.py; test_robot_api_generated.py
 * refuses a drift and documents how to regenerate.
 */
public final class RpcClient {

    static final double MAX_CALLS_PER_S = 200.0;
    static final int BURST = 50;
    static final double PERCEPTION_MAX_PER_S = 20.0;
    static final int PERCEPTION_BURST = 5;
    static final int MAX_FRAME_BYTES = 65536;

    static final String SOCKET_ENV = "CODE_RPC_SOCKET";
    static final String TOKEN_ENV = "CODE_RUN_TOKEN";
    // On Windows the address in CODE_RPC_SOCKET is the run's named pipe.
    static final String PIPE_PREFIX = "\\\\.\\pipe\\";
    static final double PIPE_WAIT_S = 2.0;

    static final String NO_CONNECTION_DE =
        "Keine Verbindung zum Roboter — das Programm muss über Roboter Studio gestartet werden.";
    static final String CONNECTION_LOST_DE = "Die Verbindung zum Roboter ist abgebrochen.";
    static final String FRAME_TOO_BIG_DE = "Der Aufruf ist zu groß für den Roboter.";
    static final String BAD_REPLY_DE = "Der Roboter hat unverständlich geantwortet.";
    static final String NOT_A_GREIFZIEL_DE = "Hier wird ein Greifziel erwartet — das Ergebnis von find, wenn es etwas gefunden hat.";
    static final String NOT_SENDABLE_DE = "Ein Wert in diesem Aufruf kann nicht an den Roboter geschickt werden — erlaubt sind Zahlen, Texte, Wahrheitswerte und Listen davon.";

    /** Der Roboter hat einen Aufruf abgelehnt; getMessage() ist die deutsche Meldung. */
    public static final class RobotError extends RuntimeException {
        private static final long serialVersionUID = 1L;

        RobotError(String message) {
            super(message);
        }
    }

    /** A token bucket that SLEEPS until a token is available (never drops). */
    private static final class Bucket {
        private final double rate;
        private final double burst;
        private double tokens;
        private long lastNanos;

        Bucket(double rate, int burst) {
            this.rate = rate;
            this.burst = burst;
            this.tokens = burst;
            this.lastNanos = System.nanoTime();
        }

        synchronized void take() {
            while (true) {
                long now = System.nanoTime();
                tokens = Math.min(burst, tokens + (now - lastNanos) / 1e9 * rate);
                lastNanos = now;
                if (tokens >= 1.0) {
                    tokens -= 1.0;
                    return;
                }
                long waitMillis = (long) Math.ceil((1.0 - tokens) / rate * 1000.0);
                try {
                    Thread.sleep(Math.max(1L, waitMillis));
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                    return;
                }
            }
        }
    }

    private static final Object LOCK = new Object();
    private static final Bucket CALLS = new Bucket(MAX_CALLS_PER_S, BURST);
    private static final Bucket PERCEPTION = new Bucket(PERCEPTION_MAX_PER_S, PERCEPTION_BURST);
    private static ByteChannel channel;
    private static String socketPath;
    private static String token;
    private static long nextId;

    private RpcClient() {
    }

    /** Where to connect and how to greet; the launcher sets it, else the two environment variables. */
    static void configure(String path, String runToken) {
        synchronized (LOCK) {
            socketPath = path;
            token = runToken;
        }
    }

    private static void ensureConnected() {
        if (channel != null) {
            return;
        }
        if (socketPath == null || token == null) {
            socketPath = System.getenv(SOCKET_ENV);
            token = System.getenv(TOKEN_ENV);
        }
        if (socketPath == null || token == null) {
            throw new RobotError(NO_CONNECTION_DE);
        }
        try {
            channel = open(socketPath);
        } catch (IOException | UnsupportedOperationException e) {
            throw new RobotError(NO_CONNECTION_DE);
        }
        call("__hello", new Object[] {token}, "call");
    }

    private static ByteChannel open(String address) throws IOException {
        if (!address.startsWith(PIPE_PREFIX)) {
            SocketChannel ch = SocketChannel.open(StandardProtocolFamily.UNIX);
            ch.connect(UnixDomainSocketAddress.of(address));
            return ch;
        }
        long start = System.nanoTime();
        while (true) {
            try {
                return new RandomAccessFile(address, "rw").getChannel();
            } catch (FileNotFoundException e) {
                // The one exception for every reason, a pipe whose instances
                // are all taken for a moment among them.
                if ((System.nanoTime() - start) / 1e9 >= PIPE_WAIT_S) {
                    // For the log: the student reads no stderr.
                    System.err.println("the robot's pipe does not open: " + e.getMessage());
                    throw e;
                }
            }
            try {
                Thread.sleep(10);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new IOException(e);
            }
        }
    }

    private static void rateFloor(String kind) {
        CALLS.take();
        if ("perception".equals(kind)) {
            PERCEPTION.take();
        }
    }

    static Object call(String method, Object[] args, String kind) {
        Map<String, Object> reply;
        synchronized (LOCK) {
            ensureConnected();
            rateFloor(kind);
            nextId++;
            Map<String, Object> request = new LinkedHashMap<>();
            request.put("id", nextId);
            request.put("m", method);
            request.put("a", Arrays.asList(args));
            byte[] frame = encodeFrame(request);
            try {
                writeFully(ByteBuffer.wrap(frame));
                reply = EduJson.asObject(readFrame());
            } catch (IOException e) {
                close();
                throw new RobotError(CONNECTION_LOST_DE);
            } catch (RobotError e) {
                // A reply that cannot be read ends that connection: the next
                // call connects again with the run's token instead of writing
                // into a dead socket.
                close();
                throw e;
            }
        }
        if (Boolean.TRUE.equals(reply.get("ok"))) {
            return reply.get("r");
        }
        Object e = reply.get("e");
        throw new RobotError(e == null ? BAD_REPLY_DE : String.valueOf(e));
    }

    /**
     * u32 big-endian length + the JSON object as UTF-8 (umlauts raw, compact).
     * An argument EduJson cannot write is the German NOT_SENDABLE_DE, before
     * any byte is sent.
     */
    static byte[] encodeFrame(Object obj) {
        String text;
        try {
            text = EduJson.encode(obj);
        } catch (IllegalArgumentException e) {
            throw new RobotError(NOT_SENDABLE_DE);
        }
        byte[] body = text.getBytes(StandardCharsets.UTF_8);
        if (body.length > MAX_FRAME_BYTES) {
            throw new RobotError(FRAME_TOO_BIG_DE);
        }
        ByteBuffer out = ByteBuffer.allocate(4 + body.length);
        out.putInt(body.length);
        out.put(body);
        return out.array();
    }

    private static void writeFully(ByteBuffer buf) throws IOException {
        while (buf.hasRemaining()) {
            channel.write(buf);
        }
    }

    private static ByteBuffer readExact(int n) throws IOException {
        ByteBuffer buf = ByteBuffer.allocate(n);
        while (buf.hasRemaining()) {
            if (channel.read(buf) < 0) {
                throw new IOException("closed");
            }
        }
        buf.flip();
        return buf;
    }

    private static Object readFrame() throws IOException {
        int length = readExact(4).getInt();
        if (length < 0 || length > MAX_FRAME_BYTES) {
            throw new RobotError(BAD_REPLY_DE);
        }
        ByteBuffer body = readExact(length);
        String text = StandardCharsets.UTF_8.decode(body).toString();
        Object reply;
        try {
            reply = EduJson.decode(text);
        } catch (IllegalArgumentException e) {
            throw new RobotError(BAD_REPLY_DE);
        }
        if (!(reply instanceof Map)) {
            throw new RobotError(BAD_REPLY_DE);
        }
        return reply;
    }

    static void close() {
        ByteChannel ch;
        synchronized (LOCK) {
            ch = channel;
            channel = null;
        }
        if (ch != null) {
            try {
                ch.close();
            } catch (IOException e) {
                // nothing left to do with a socket that will not close
            }
        }
    }

    static boolean asBoolean(Object r) {
        return Boolean.TRUE.equals(r);
    }

    static long asLong(Object r) {
        if (r instanceof Number) {
            return ((Number) r).longValue();
        }
        throw new RobotError(BAD_REPLY_DE);
    }

    static int asInt(Object r) {
        return (int) asLong(r);
    }

    /** The wire handle of a Greifziel; a null one (find found nothing) is refused here, in German. */
    static long handleOf(Robot.Greifziel ziel) {
        if (ziel == null) {
            throw new RobotError(NOT_A_GREIFZIEL_DE);
        }
        return ziel.handle();
    }

    static String asString(Object r) {
        if (r instanceof String) {
            return (String) r;
        }
        throw new RobotError(BAD_REPLY_DE);
    }

    // ── zeige(): bounded, JSON-safe renderings of a shown value ─────────────

    static final int SHOWN_MAX_ITEMS = 50;
    static final int SHOWN_MAX_DEPTH = 3;
    static final int SHOWN_MAX_CHARS = 1000;
    // A value's texts and nodes share ONE character budget (the Python stub's
    // _SHOWN_BUDGET_CHARS; every node costs at least 4): fifty long texts or
    // a nested array must not become a frame the robot cannot take — or one
    // over MAX_FRAME_BYTES, refused in the student's own program.
    static final int SHOWN_BUDGET_CHARS = 4000;
    static final String SHOWN_CUT = "…";
    // What a value whose own code failed shows (the Python stub's '<?>').
    static final String SHOWN_UNREADABLE = "<?>";
    // JavaScript reads a JSON number as a double: past ±2^53 it silently
    // rounds. Like the Python stub, a whole number beyond that is SENT as a
    // double, so what the student sees is that double — the number's size,
    // not its exact last digits (review round 5, nd3).
    static final long SHOWN_BIG_INT = 1L << 53;
    // More bits than this: more than SHOWN_MAX_CHARS decimal digits, shown
    // as SHOWN_TOO_BIG without building its text (nd2).
    static final int SHOWN_BIG_BITS = 3322;
    static final String SHOWN_TOO_BIG = "sehr große Zahl";

    static Object shownDouble(double v) {
        if (Double.isNaN(v) || Double.isInfinite(v)) {
            return String.valueOf(v);
        }
        return v;
    }

    static Object shownLong(long v) {
        if (v >= -SHOWN_BIG_INT && v <= SHOWN_BIG_INT) {
            return v;
        }
        return (double) v;
    }

    static Object shownObject(Object o) {
        return shownValue(o, 0, new int[] {SHOWN_BUDGET_CHARS});
    }

    // Robot.log: a String passes whole up to textMax characters (the robot
    // writes at most that many); any other value is rendered like zeige's.
    static Object shownObject(Object o, int textMax) {
        if (o instanceof String) {
            String s = (String) o;
            return s.length() > textMax ? s.substring(0, textMax) : s;
        }
        return shownObject(o);
    }

    // One node of a shown value, charged to the shared budget like the
    // Python stub's _shown_part. NEVER throws into the student's program:
    // a toString() or an iterator of the student's that fails — with any
    // exception, a ConcurrentModificationException included (review round
    // 4, nc1), or with any Error, an AssertionError included (round 5, nd2)
    // — shows "<?>", like the Python stub. Only the JVM's own failures
    // (VirtualMachineError: out of memory, an internal error) go on, except
    // a StackOverflowError, which a self-referencing structure's toString()
    // ends in.
    static Object shownValue(Object o, int depth, int[] budget) {
        try {
            return shownNode(o, depth, budget);
        } catch (StackOverflowError e) {
            return SHOWN_UNREADABLE;
        } catch (VirtualMachineError e) {
            throw e;
        } catch (Throwable e) {
            return SHOWN_UNREADABLE;
        }
    }

    // EVERY array type (int[], long[], String[], char[], Object[], an array
    // of arrays …) and every Iterable is a JSON list — at most
    // SHOWN_MAX_ITEMS items and SHOWN_MAX_DEPTH levels, cut with "…" — never
    // the JVM's "[J@1b6d3586" (review round 3, nb6). A Map is a JSON object
    // of at most SHOWN_MAX_ITEMS entries (key: its text, at most 100
    // characters, like the Python stub's str(k)[:100]), cut with a "…" key —
    // never its toString(), which built the whole text of a map of millions
    // of entries first (review round 5, nd2); a CharSequence is cut BEFORE
    // it is turned into text. A Path is its text, not the Iterable of its
    // name parts; a whole number past ±2^53 a double; a BigInteger or
    // BigDecimal too big for a double its own text, never "Infinity"
    // (review round 4, nc1/nc2) — and past SHOWN_BIG_BITS, SHOWN_TOO_BIG,
    // decided on its bit length before any conversion (nd2).
    static Object shownNode(Object o, int depth, int[] budget) {
        if (budget[0] <= 0) {
            return SHOWN_CUT;
        }
        budget[0] -= 4;
        if (o == null || o instanceof Boolean || o instanceof Integer
                || o instanceof Short || o instanceof Byte) {
            return o;
        }
        if (o instanceof Long) {
            return shownLong((Long) o);
        }
        if (o instanceof String) {
            return shownText((String) o, budget);
        }
        if (o instanceof Character) {
            return String.valueOf(o);
        }
        if (o instanceof java.math.BigInteger) {
            java.math.BigInteger big = (java.math.BigInteger) o;
            if (big.bitLength() < 63) {
                return shownLong(big.longValue());
            }
            if (big.bitLength() > SHOWN_BIG_BITS) {
                return shownText(SHOWN_TOO_BIG, budget);
            }
            double d = big.doubleValue();
            return Double.isInfinite(d) ? shownText(big.toString(), budget) : d;
        }
        if (o instanceof java.math.BigDecimal) {
            java.math.BigDecimal dec = (java.math.BigDecimal) o;
            if (dec.unscaledValue().bitLength() > SHOWN_BIG_BITS) {
                return shownText(SHOWN_TOO_BIG, budget);
            }
            double d = dec.doubleValue();
            return Double.isInfinite(d) ? shownText(dec.toString(), budget) : d;
        }
        if (o instanceof Number) {
            return shownDouble(((Number) o).doubleValue());
        }
        if (o instanceof java.nio.file.Path) {
            return shownText(o.toString(), budget);
        }
        if (o instanceof CharSequence) {
            CharSequence cs = (CharSequence) o;
            int n = Math.max(0, Math.min(cs.length(), Math.min(SHOWN_MAX_CHARS, budget[0])));
            return shownText(cs.subSequence(0, n).toString(), budget);
        }
        if (o instanceof Map) {
            if (depth >= SHOWN_MAX_DEPTH) {
                return SHOWN_CUT;
            }
            Map<String, Object> out = new LinkedHashMap<>();
            boolean cut = false;
            for (Map.Entry<?, ?> entry : ((Map<?, ?>) o).entrySet()) {
                if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {
                    cut = true;
                    break;
                }
                String key = String.valueOf(entry.getKey());
                key = key.substring(0, Math.min(key.length(), 100));
                budget[0] -= key.length();
                out.put(key, shownValue(entry.getValue(), depth + 1, budget));
            }
            if (cut) {
                out.put(SHOWN_CUT, null);
            }
            return out;
        }
        boolean array = o.getClass().isArray();
        if (array || o instanceof Iterable) {
            if (depth >= SHOWN_MAX_DEPTH) {
                return SHOWN_CUT;
            }
            List<Object> out = new java.util.ArrayList<>();
            if (array) {
                int n = java.lang.reflect.Array.getLength(o);
                for (int i = 0; i < n; i++) {
                    if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {
                        out.add(SHOWN_CUT);
                        break;
                    }
                    out.add(shownValue(java.lang.reflect.Array.get(o, i), depth + 1, budget));
                }
            } else {
                for (Object item : (Iterable<?>) o) {
                    if (out.size() >= SHOWN_MAX_ITEMS || budget[0] <= 0) {
                        out.add(SHOWN_CUT);
                        break;
                    }
                    out.add(shownValue(item, depth + 1, budget));
                }
            }
            return out;
        }
        return shownText(String.valueOf(o), budget);
    }

    static String shownText(String s, int[] budget) {
        int n = Math.max(0, Math.min(s.length(), Math.min(SHOWN_MAX_CHARS, budget[0])));
        budget[0] -= n;
        return s.substring(0, n);
    }

    static double[] asPoint(Object r) {
        if (r == null) {
            return null;
        }
        List<Object> items = EduJson.asArray(r);
        if (items.size() != 3) {
            throw new RobotError(BAD_REPLY_DE);
        }
        double[] out = new double[3];
        for (int i = 0; i < 3; i++) {
            Object v = items.get(i);
            if (!(v instanceof Number)) {
                throw new RobotError(BAD_REPLY_DE);
            }
            out[i] = ((Number) v).doubleValue();
        }
        return out;
    }
}
